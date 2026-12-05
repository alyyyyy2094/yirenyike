"""迁移 060 契约：做题记录 UID 列、UID 索引与单 head。"""
from __future__ import annotations

import unittest
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic/versions/060_add_exercise_kg_node_uid.py"


class Migration060ContractTests(unittest.TestCase):
    def test_single_head_and_revision_chain(self):
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        script = ScriptDirectory.from_config(config)
        self.assertEqual(len(script.get_heads()), 1)
        revision = script.get_revision("060")
        self.assertEqual(revision.down_revision, "059")

    def test_exercise_uid_and_indexes_are_added_and_dropped(self):
        source = MIGRATION.read_text(encoding="utf-8")
        self.assertIn('"exercise_records"', source)
        self.assertIn('"kg_node_uid"', source)
        self.assertIn("ix_exercise_records_kg_node_uid", source)
        self.assertIn("ix_student_knowledge_mastery_kg_node_uid", source)
        self.assertIn("ix_stuck_points_kg_node_uid", source)
        self.assertIn("ix_mistake_patterns_kg_node_uid", source)
        self.assertIn("ix_exam_questions_kg_node_uid", source)
        self.assertIn('op.drop_column("exercise_records", "kg_node_uid")', source)


if __name__ == "__main__":
    unittest.main()
