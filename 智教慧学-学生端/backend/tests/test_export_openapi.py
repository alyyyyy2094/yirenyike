"""OpenAPI 生成器的纯类型映射；不启动应用、不连接数据库。"""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "export_openapi.py"
SPEC = importlib.util.spec_from_file_location("export_openapi", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
AUDIT_SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "audit_response_models.py"
AUDIT_SPEC = importlib.util.spec_from_file_location("audit_response_models", AUDIT_SCRIPT)
AUDIT_MODULE = importlib.util.module_from_spec(AUDIT_SPEC)
AUDIT_SPEC.loader.exec_module(AUDIT_MODULE)


class TypeScriptMappingTests(unittest.TestCase):
    def test_schema_placeholders_include_required_ai_service_url(self):
        # CI 没有 .env；缺少该占位会让 app.main 在生成 OpenAPI 前就导入失败。
        self.assertEqual(MODULE._PLACEHOLDERS["AI_SERVICE_URL"], "http://127.0.0.1:8001")
        self.assertEqual(AUDIT_MODULE._PLACEHOLDERS["AI_SERVICE_URL"], "http://127.0.0.1:8001")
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
