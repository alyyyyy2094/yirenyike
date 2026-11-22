"""P6/A602-A604 只读演示与评价接口。"""
import unittest

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app


class LearningMethodsApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 1, "user_type": "student"}
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_method_catalog_and_detail(self):
        catalog = self.client.get("/api/learning/methods")
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(len(catalog.json()["methods"]), 26)
        detail = self.client.get("/api/learning/methods/avl_rotate")
        self.assertEqual(detail.status_code, 200)
        body = detail.json()
        self.assertEqual(body["method"], "avl_rotate")
        self.assertEqual(body["diagram"]["kind"], "rotation")
        self.assertTrue(body["steps"])
        self.assertEqual(body["rule_id"], "section.7.3.avl_rotate.v1")
        self.assertEqual(self.client.get("/api/learning/methods/not_a_method").status_code, 404)

    def test_evaluation_catalog_and_precheck(self):
        catalog = self.client.get("/api/learning/evaluation-methods")
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(len(catalog.json()["methods"]), 5)
        self.assertTrue(any(item["mode"] == "proof_rubric" for item in catalog.json()["methods"]))
        checked = self.client.post("/api/learning/evaluation-methods/proof_rubric/check", json={
            "response": "每次合并最小两棵，得到前缀码并使 WPL 最小；结构不唯一。",
            "rubric_id": "rubric.huffman_optimality.v1",
        })
        self.assertEqual(checked.status_code, 200)
        self.assertTrue(checked.json()["requires_manual_review"])
        self.assertEqual(checked.json()["status"], "pass")


if __name__ == "__main__":
    unittest.main()
