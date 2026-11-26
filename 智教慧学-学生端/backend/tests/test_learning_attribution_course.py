"""长期归因课程级口径：课程解析、迁移 056 与旧流水边界。"""
import importlib.util
import io
import unittest
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.services.consolidation_service import course_id_from_card_meta


def _migration_module():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/056_course_scoped_attribution.py"
    spec = importlib.util.spec_from_file_location("course_scoped_attribution", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


class CourseResolutionTests(unittest.TestCase):
    def test_card_meta_course_id_prefers_top_level_and_falls_back_to_identity(self):
        self.assertEqual(course_id_from_card_meta({"course_id": "10"}), 10)
        self.assertEqual(course_id_from_card_meta({"identity": {"course_id": 11}}), 11)
        self.assertEqual(course_id_from_card_meta({"course_id": 12, "identity": {"course_id": 11}}), 12)

    def test_missing_or_invalid_course_id_is_not_guessed(self):
        self.assertIsNone(course_id_from_card_meta(None))
        self.assertIsNone(course_id_from_card_meta({}))
        self.assertIsNone(course_id_from_card_meta({"course_id": "not-a-number"}))
        self.assertIsNone(course_id_from_card_meta({"course_id": None, "identity": {}}))
        self.assertIsNone(course_id_from_card_meta(["not", "a", "dict"]))


class AttributionMigrationTests(unittest.TestCase):
    def test_056_upgrade_on_sqlite_keeps_legacy_rows_null(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            with engine.begin() as conn:
                conn.execute(text(
                    "CREATE TABLE review_grade_log ("
                    "id INTEGER PRIMARY KEY, stu_id BIGINT NOT NULL, review_item_id BIGINT NOT NULL, "
                    "target_type VARCHAR(16) NOT NULL, grade VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL)"
                ))
                conn.execute(text(
                    "CREATE TABLE learning_strategy_attempts ("
                    "id INTEGER PRIMARY KEY, stu_id BIGINT NOT NULL, course_id BIGINT NOT NULL, "
                    "strategy VARCHAR(40) NOT NULL)"
                ))
                conn.execute(text(
                    "INSERT INTO review_grade_log (id, stu_id, review_item_id, target_type, grade, created_at) "
                    "VALUES (1, 101, 1, 'node', 'good', CURRENT_TIMESTAMP)"
                ))
                conn.execute(text(
                    "INSERT INTO learning_strategy_attempts (id, stu_id, course_id, strategy) "
                    "VALUES (1, 101, 10, 'contrast')"
                ))
                migration = _migration_module()
                with Operations.context(MigrationContext.configure(conn)):
                    migration.upgrade()
                review_columns = {c["name"]: c for c in inspect(conn).get_columns("review_grade_log")}
                self.assertTrue(review_columns["course_id"]["nullable"])
                strategy_columns = {c["name"]: c for c in inspect(conn).get_columns("learning_strategy_attempts")}
                self.assertTrue(strategy_columns["run_id"]["nullable"])
                self.assertIsNone(conn.execute(text(
                    "SELECT course_id FROM review_grade_log WHERE id=1")).scalar())
                self.assertIsNone(conn.execute(text(
                    "SELECT run_id FROM learning_strategy_attempts WHERE id=1")).scalar())
                self.assertIn("ix_review_grade_log_course_id", {
                    index["name"] for index in inspect(conn).get_indexes("review_grade_log")
                })
                self.assertIn("ix_learning_strategy_attempts_run_id", {
                    index["name"] for index in inspect(conn).get_indexes("learning_strategy_attempts")
                })

                with Operations.context(MigrationContext.configure(conn)):
                    migration.downgrade()
                self.assertNotIn("course_id", {
                    c["name"] for c in inspect(conn).get_columns("review_grade_log")
                })
                self.assertNotIn("run_id", {
                    c["name"] for c in inspect(conn).get_columns("learning_strategy_attempts")
                })
        finally:
            engine.dispose()

    def test_056_postgres_upgrade_renders_course_backfill(self):
        output = io.StringIO()
        context = MigrationContext.configure(dialect_name="postgresql", opts={
            "as_sql": True, "output_buffer": output,
        })
        with Operations.context(context):
            _migration_module().upgrade()
        sql = output.getvalue()
        self.assertIn("ALTER TABLE review_grade_log ADD COLUMN course_id BIGINT", sql)
        self.assertIn("ALTER TABLE learning_strategy_attempts ADD COLUMN run_id VARCHAR(64)", sql)
        self.assertIn("UPDATE review_grade_log AS log", sql)
        self.assertIn("ri.card_meta->>'course_id'", sql)
        self.assertIn("LEFT JOIN questions AS q", sql)


if __name__ == "__main__":
    unittest.main()
