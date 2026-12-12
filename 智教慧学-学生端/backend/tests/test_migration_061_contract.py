"""用真实的 SQLite DDL 验证升级、历史空值、索引与回退。"""
from pathlib import Path
from unittest import TestCase

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect


class SiteMigrationTests(TestCase):
    def test_execution_site_upgrade_and_downgrade(self):
        root = Path(__file__).resolve().parents[1]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "alembic"))
        scripts = ScriptDirectory.from_config(config)
        migration = scripts.get_revision("061")
        self.assertEqual(migration.down_revision, "060")
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as db, Operations.context(MigrationContext.configure(db)):
            tables = ("learning_turns", "learning_agent_decisions")
            for table in tables:
                db.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)")
                db.exec_driver_sql(f"INSERT INTO {table} VALUES (1)")
            migration.module.upgrade()
            for table in tables:
                row = db.exec_driver_sql(f"SELECT id, execution_site FROM {table}").one()
                self.assertEqual(tuple(row), (1, None))
            self.assertIn("ix_decision_source_turn", {
                index["name"] for index in inspect(db).get_indexes(tables[1])
            })
            migration.module.downgrade()
            for table in tables:
                self.assertEqual(tuple(db.exec_driver_sql(f"SELECT * FROM {table}").one()), (1,))
