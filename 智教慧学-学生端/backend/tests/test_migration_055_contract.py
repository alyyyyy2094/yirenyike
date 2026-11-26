"""迁移 055 契约：学习反思表可降级且不破坏单 head。

执行级升降级仍应在隔离 PostgreSQL 跑；这里守住最容易漏的脚本契约：
revision 链、升级创建的表/索引与降级删除一一对应。
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "alembic/versions/055_learning_reflections.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_055", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


class Migration055ContractTests(unittest.TestCase):
    def test_single_head_and_revision_chain(self):
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        script = ScriptDirectory.from_config(config)
        heads = script.get_heads()
        self.assertEqual(len(heads), 1)
        self.assertGreaterEqual(int(heads[0]), 55)
        revision = script.get_revision("055")
        self.assertEqual(revision.down_revision, "054")

    def test_upgrade_and_downgrade_are_symmetric(self):
        module = _load_migration()
        self.assertEqual(module.revision, "055")
        self.assertEqual(module.down_revision, "054")
        source = MIGRATION.read_text(encoding="utf-8")
        self.assertIn('op.create_table(\n        "learning_reflections"', source)
        self.assertIn('op.drop_table("learning_reflections")', source)
        for index in (
            "ix_learning_reflections_owner",
            "ix_learning_reflections_run",
        ):
            self.assertIn(f'op.create_index("{index}"', source)
            self.assertIn(f'op.drop_index("{index}"', source)


if __name__ == "__main__":
    unittest.main()
