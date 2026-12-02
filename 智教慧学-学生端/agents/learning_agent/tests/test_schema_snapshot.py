"""导出 Schema 与仓库快照必须一致，防止模型契约漂移。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from learning_agent.cli import export_schemas

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "schemas"


class SchemaSnapshotTests(unittest.TestCase):
    def test_all_schemas_match_export(self):
        with TemporaryDirectory() as directory:
            generated = Path(directory)
            export_schemas(generated)
            names = sorted(path.name for path in generated.iterdir())
            self.assertEqual(len(names), 63)
            self.assertEqual(names, sorted(path.name for path in SNAPSHOT.iterdir()))
            for name in names:
                self.assertEqual(
                    (generated / name).read_text(encoding="utf-8"),
                    (SNAPSHOT / name).read_text(encoding="utf-8"),
                    name,
                )


if __name__ == "__main__":
    unittest.main()
