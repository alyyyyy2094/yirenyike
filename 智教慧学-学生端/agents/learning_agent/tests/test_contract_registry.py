"""Agent 合同注册表：Schema 可导出、关键字段和路由声明一致。"""
import re
import unittest
from pathlib import Path

from learning_agent.agent_contracts import (
    AGENT_ROUTES,
    RouteCapabilityInput,
    TeachingStepInput,
    WorkspaceStepInput,
)

_SERVICE = Path(__file__).resolve().parents[1] / "learning_agent" / "service.py"


class ContractRegistryTests(unittest.TestCase):
    def test_contract_schemas_exported(self):
        self.assertIn("student_id", TeachingStepInput.model_fields)
        self.assertIn("personalization_context", TeachingStepInput.model_fields)
        self.assertIn("teaching_policy", TeachingStepInput.model_fields)
        self.assertIn("context_budget", TeachingStepInput.model_fields)
        self.assertIn("knowledge_pack", TeachingStepInput.model_fields)
        self.assertIn("knowledge_pack", RouteCapabilityInput.model_fields)
        self.assertIn("messages", WorkspaceStepInput.model_fields)
        self.assertIn("message", RouteCapabilityInput.model_fields)

    def test_contract_routes_declared(self):
        paths = {path for _, path in AGENT_ROUTES}
        self.assertIn("/workspace/step", paths)
        self.assertIn("/teaching/step", paths)
        self.assertIn("/route-capability", paths)

    def test_registry_matches_service_routes(self):
        source = _SERVICE.read_text(encoding="utf-8")
        actual = {
            (method.upper(), path)
            for method, path in re.findall(r"@app\.(get|post)\(['\"]([^'\"]+)['\"]", source)
        }
        self.assertEqual(actual, set(AGENT_ROUTES))


if __name__ == "__main__":
    unittest.main()
