"""P7/A702 路线修订建议接口。"""
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_course_status import StudyPlanRevisionChange, StudyPlanRevisionProposal


class PlanRevisionApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 60, "user_type": "student"}
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_revision_proposal_is_read_only(self):
        proposal = StudyPlanRevisionProposal(
            status="resolved", message="ok", course_id=1, plan_id=1, plan_version=1,
            requires_confirmation=True,
            changes=[StudyPlanRevisionChange(
                kind="remove_verified", section_uid="s1", section_name="1.1 已验证",
                reason="已独立验证", evidence_refs=["section:s1"],
            )],
            summary="可移除已验证 1 步",
        )
        with patch("app.api.study_plan.LearningPlanRevisionService.propose",
                   AsyncMock(return_value=proposal)):
            response = self.client.get("/api/learning/study-plans/revision-proposal?course_id=1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["requires_confirmation"])
        self.assertEqual(body["changes"][0]["kind"], "remove_verified")
        self.assertIn("只提议", body["note"])


if __name__ == "__main__":
    unittest.main()
