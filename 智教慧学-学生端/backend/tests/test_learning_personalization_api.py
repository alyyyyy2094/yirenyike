"""学生卡与学习主线只读接口。"""
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_personalization import LearnerStateSnapshot, LearningSpine


class LearningPersonalizationApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 60, "user_type": "student"}
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_learner_state_is_read_only(self):
        snapshot = LearnerStateSnapshot(
            course_id=1, course_name="数据结构",
            captured_at=datetime(2026, 11, 26, 12, 0),
            evidence_version="ev-1", personalization_enabled=True,
            review_due_total=2,
        )
        with patch("app.api.learning_personalization.LearningLearnerStateService.build",
                   AsyncMock(return_value=snapshot)):
            response = self.client.get("/api/learning/learner-state?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["review_due_total"], 2)
        self.assertIn("只读", response.json()["note"])

    def test_learning_spine_is_read_only(self):
        spine = LearningSpine(
            course_id=1, course_name="数据结构",
            captured_at=datetime(2026, 11, 26, 12, 0),
            evidence_version="ev-1",
            why=["当前目标：掌握 BFS"],
        )
        with patch("app.api.learning_personalization.LearningSpineService.build",
                   AsyncMock(return_value=spine)):
            response = self.client.get("/api/learning/learning-spine?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["why"], ["当前目标：掌握 BFS"])
        self.assertIn("只读", response.json()["note"])


if __name__ == "__main__":
    unittest.main()
