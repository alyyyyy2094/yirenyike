"""P7/A701 学情证据快照接口。"""
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_evidence import EvidenceCounts, EvidenceFact, EvidenceSnapshot
from app.schemas.learning_weakness import WeaknessProfile, WeaknessSummary


class EvidenceSnapshotApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 60, "user_type": "student"}
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_snapshot_returns_facts_and_hypotheses(self):
        snapshot = EvidenceSnapshot(
            course_id=1,
            captured_at=datetime(2026, 11, 22, 12, 0),
            evidence_version="ev-1",
            personalization_enabled=True,
            facts=[EvidenceFact(kind="verified_method", ref="section:s1:method:heap_sort",
                                label="8.4 · 堆排序", method="heap_sort", count=2)],
            counts=EvidenceCounts(verified_methods=1),
        )
        with patch("app.api.learning_evidence.LearningEvidenceSnapshotService.build",
                   AsyncMock(return_value=snapshot)):
            response = self.client.get("/api/learning/evidence/snapshot?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["counts"]["verified_methods"], 1)
        self.assertEqual(response.json()["facts"][0]["kind"], "verified_method")
        self.assertIn("facts", response.json()["note"])

    def test_micro_topics_lists_pilot_entries(self):
        response = self.client.get("/api/learning/micro-topics")
        self.assertEqual(response.status_code, 200)
        ids = {item["id"] for item in response.json()["topics"]}
        self.assertIn("bfs.discovery", ids)
        self.assertIn("kmp.next", ids)

    def test_learning_memory_is_read_only(self):
        with patch("app.services.learning_memory.LearningMemoryService.build",
                   AsyncMock(return_value={"course_id": 1, "session": {"turn_count": 2}})):
            response = self.client.get("/api/learning/learning-memory?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["session"]["turn_count"], 2)

    def test_weakness_profile_is_read_only(self):
        profile = WeaknessProfile(
            course_id=1,
            captured_at=datetime(2026, 11, 26, 12, 0),
            evidence_version="ev-1",
            summary=WeaknessSummary(active=1),
        )
        with patch("app.api.learning_evidence.LearningWeaknessProfileService.build",
                   AsyncMock(return_value=profile)):
            response = self.client.get("/api/learning/weakness-profile?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["active"], 1)
        self.assertIn("只读", response.json()["note"])


if __name__ == "__main__":
    unittest.main()
