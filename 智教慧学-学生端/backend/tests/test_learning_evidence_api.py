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
        with patch("app.api.learning_evidence.public_graph_links",
                   AsyncMock(return_value=({}, "unavailable"))):
            response = self.client.get("/api/learning/micro-topics")
        self.assertEqual(response.status_code, 200)
        ids = {item["id"] for item in response.json()["topics"]}
        self.assertIn("bfs.discovery", ids)
        self.assertIn("kmp.next", ids)
        self.assertEqual(response.json()["graph_link_status"], "unavailable")

    def test_micro_topics_attach_read_only_graph_links(self):
        links = {"bfs.discovery": [{
            "node_uid": "u-bfs", "node_name": "广度优先搜索", "section_code": "6.3",
            "section_uid": "section.6.3", "role": "primary", "review_status": "confirmed", "status": "ok",
        }]}
        with patch("app.api.learning_evidence.public_graph_links", AsyncMock(return_value=(links, "ok"))):
            response = self.client.get("/api/learning/micro-topics")
        self.assertEqual(response.status_code, 200)
        topic = next(item for item in response.json()["topics"] if item["id"] == "bfs.discovery")
        self.assertEqual(topic["graph_links"][0]["node_uid"], "u-bfs")
        self.assertEqual(response.json()["graph_link_status"], "ok")

    def test_learning_memory_is_read_only(self):
        with patch("app.services.learning_memory.LearningMemoryService.build",
                   AsyncMock(return_value={
                "course_id": 1, "conversation_count": 0, "lifecycle_nodes": [], "lifecycle_available": True,
                "session": {"turn_count": 2, "capabilities": {}, "recent_goals": [], "failed_turns": 0,
                            "plan_nodes": [], "execution_nodes": [], "note": ""},
                "profile": {"weak_concepts": [], "teaching_notes": [], "source": "", "read_only": True},
                "boundary": "",
            })):
            response = self.client.get("/api/learning/learning-memory?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["session"]["turn_count"], 2)

    def test_memory_anchors_lists_checkpoint_keys(self):
        response = self.client.get("/api/learning/memory-anchors")
        self.assertEqual(response.status_code, 200)
        keys = {item["detail_key"] for item in response.json()["items"]}
        self.assertIn("quick_partition.full_trace", keys)
        self.assertIn("bfs.queue_state", keys)
        self.assertEqual(response.json()["version"], "2026-12-01.v2")

    def test_memory_nodes_filters_are_forwarded(self):
        service = AsyncMock()
        service.list_nodes = AsyncMock(return_value=[])
        with patch("app.services.learning_memory_lifecycle.LearningMemoryLifecycleService",
                   return_value=service):
            response = self.client.get(
                "/api/learning/memory-nodes?course_id=1&section_uid=u-8.3"
                "&method=quick_partition&detail_key=quick_partition.full_trace"
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        kwargs = service.list_nodes.await_args.kwargs
        self.assertEqual(kwargs["section_uid"], "u-8.3")
        self.assertEqual(kwargs["method"], "quick_partition")
        self.assertEqual(kwargs["detail_key"], "quick_partition.full_trace")

    def test_memory_coverage_is_forwarded(self):
        service = AsyncMock()
        service.coverage = AsyncMock(return_value={
            "course_id": 1, "registry_version": "test", "registered": 11, "covered": 2, "ratio": 0.1818,
            "active_nodes": 3, "by_method": [], "items": [], "boundary": "",
        })
        with patch("app.services.learning_memory_lifecycle.LearningMemoryLifecycleService",
                   return_value=service):
            response = self.client.get("/api/learning/memory-coverage?course_id=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["covered"], 2)
        service.coverage.assert_awaited_once()

    def test_memory_node_create_rejects_unknown_section(self):
        from types import SimpleNamespace

        service = AsyncMock()
        service.create = AsyncMock(return_value={"id": "mem-1"})
        with patch("app.services.learning_workspace_sections.course_index",
                   AsyncMock(return_value=SimpleNamespace(sections={"6.3": {"uid": "u-8.3"}}))), \
             patch("app.services.learning_memory_lifecycle.LearningMemoryLifecycleService",
                   return_value=service):
            response = self.client.post("/api/learning/memory-nodes", json={
                "course_id": 1, "node_type": "fact", "claim": "测试",
                "section_uid": "u-other", "method": "quick_partition",
                "detail_key": "quick_partition.full_trace",
            })
        self.assertEqual(response.status_code, 422)
        service.create.assert_not_awaited()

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
