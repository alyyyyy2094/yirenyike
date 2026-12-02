"""迁移 058 契约：旧讨论表归档、变式签名迁移和降级恢复。

执行级升降级在隔离 PostgreSQL 跑；这里守住脚本契约和单 head。
"""
from __future__ import annotations

import unittest
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic/versions/058_archive_legacy_discussion.py"


class Migration058ContractTests(unittest.TestCase):
    def test_single_head_and_revision_chain(self):
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        script = ScriptDirectory.from_config(config)
        self.assertEqual(len(script.get_heads()), 1)
        revision = script.get_revision("058")
        self.assertEqual(revision.down_revision, "057")

    def test_archive_copies_variants_and_downgrade_restores_table(self):
        source = MIGRATION.read_text(encoding="utf-8")
        self.assertIn('op.rename_table("learning_discussion_turns", "learning_discussion_turns_archive")', source)
        self.assertIn('op.rename_table("learning_discussion_turns_archive", "learning_discussion_turns")', source)
        self.assertIn("learning_preview_exposures", source)
        self.assertIn("variant_id", source)
        self.assertIn("preview-legacy-", source)


if __name__ == "__main__":
    unittest.main()
