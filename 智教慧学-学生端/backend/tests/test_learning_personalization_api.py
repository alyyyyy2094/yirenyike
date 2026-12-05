"""学生卡与学习主线只读接口。"""
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_personalization import (
    LearnerStateSnapshot,
    LearningSpine,
    ReflectionFeedback,
    ReflectionOut,
    WeaknessContestOut,
)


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


class WeaknessContestApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 60, "user_type": "student"}
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)
        self.item = WeaknessContestOut(
            id=1, course_id=1, weakness_id="weakness:section:s1",
            claim="测试弱点", reason="我已经会了", status="open",
            created_at=datetime(2026, 11, 26, 12, 0),
        )

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_create_contest(self):
        with patch("app.api.learning_personalization.LearningWeaknessContestService.create",
                   AsyncMock(return_value=self.item)):
            response = self.client.post("/api/learning/weakness-contests", json={
                "course_id": 1, "weakness_id": "weakness:section:s1", "reason": "我已经会了",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "open")
        self.assertIn("核验", response.json()["next_probe"])

    def test_list_contests(self):
        with patch("app.api.learning_personalization.LearningWeaknessContestService.list",
                   AsyncMock(return_value={"course_id": 1, "items": [self.item], "total": 1})):
            response = self.client.get("/api/learning/weakness-contests?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)


class ReflectionApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 60, "user_type": "student"}
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)
        self.item = ReflectionOut(
            id=1, course_id=1, phase="after", response="原来我错在出队标记。",
            feedback=ReflectionFeedback(score=2, suggestion="补一句下一步。", next_prompt="下次先写目标。"),
            created_at=datetime(2026, 11, 26, 12, 0),
        )

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_create_reflection(self):
        with patch("app.api.learning_personalization.LearningReflectionService.create",
                   AsyncMock(return_value=self.item)):
            response = self.client.post("/api/learning/reflections", json={
                "course_id": 1, "phase": "after", "response": "原来我错在出队标记。",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["feedback"]["score"], 2)

    def test_long_term_attribution(self):
        report = {"course_id": 1, "window_days": 30, "sample_size": 0, "by_strategy": [], "note": "无样本"}
        with patch("app.api.learning_personalization.LearningStrategyAttemptService.long_term_report",
                   AsyncMock(return_value=report)):
            response = self.client.get("/api/learning/strategy-attribution/long-term?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sample_size"], 0)
