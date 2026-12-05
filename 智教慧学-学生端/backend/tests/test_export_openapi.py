"""OpenAPI 生成器的纯类型映射；不启动应用、不连接数据库。"""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "export_openapi.py"
SPEC = importlib.util.spec_from_file_location("export_openapi", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class TypeScriptMappingTests(unittest.TestCase):
    def test_object_without_properties_uses_additional_properties(self):
        self.assertEqual(
            MODULE._ts_type({"type": "object", "additionalProperties": {"type": "integer"}}),
            "Record<string, number>",
        )
        self.assertEqual(
            MODULE._ts_type({"type": "object", "additionalProperties": {
                "anyOf": [{"type": "integer"}, {"type": "null"}],
            }}),
            "Record<string, number | null>",
        )

    def test_object_without_schema_falls_back_to_unknown(self):
        self.assertEqual(MODULE._ts_type({"type": "object"}), "Record<string, unknown>")


if __name__ == "__main__":
    unittest.main()
