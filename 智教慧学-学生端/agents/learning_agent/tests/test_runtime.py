"""通过 SDK 的 ASGI 入口验证样例调用及客户端身份不能自选。"""
import unittest

from starlette.testclient import TestClient

from agent import app


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_ping_and_normal_invocation(self):
        with self.client as client:
            self.assertEqual(client.get("/ping").status_code, 200)
            response = client.post("/invocations", json={"sample_id": "normal"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["proposal"]["status"], "proposed")

    def test_client_cannot_supply_trusted_identity_or_context(self):
        for payload in (
            {"sample_id": "normal", "student_id": "fixture:student-b"},
            {"sample_id": "normal", "trusted_context": {"student_id": "fixture:student-b"}},
            {"sample_id": "normal", "candidates": []},
            {"sample_id": "normal", "role": "diagnosis"},
        ):
            with self.subTest(payload=payload), self.client as client:
                result = client.post("/invocations", json=payload).json()
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "INVALID_LOCAL_INPUT")

    def test_sample_name_is_not_a_file_path(self):
        with self.client as client:
            result = client.post("/invocations", json={"sample_id": "../../.env"}).json()
        self.assertEqual(result["error"]["code"], "UNKNOWN_SAMPLE")

    def test_rejection_and_resource_gap_remain_explicit_in_body(self):
        with self.client as client:
            rejected = client.post("/invocations", json={"sample_id": "cross_account"})
            gap = client.post("/invocations", json={"sample_id": "resource_shortage"})
        self.assertEqual(rejected.status_code, 200)
        self.assertFalse(rejected.json()["success"])
        self.assertEqual(rejected.json()["error"]["code"], "SCOPE_DENIED")
        self.assertEqual(gap.json()["proposal"]["status"], "needs_resources")
        self.assertEqual(gap.json()["proposal"]["activities"], [])


if __name__ == "__main__":
    unittest.main()
