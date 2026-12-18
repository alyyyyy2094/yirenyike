"""先修缺口 IO 服务：AI 闭包调用、掌握度 join 与空态。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.prerequisite_gap_service import PrerequisiteGapRequest, PrerequisiteGapService


def _course():
    return SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)


def _closure():
    return {
        "schema_version": "prerequisite-closure.v1",
        "status": "ok",
        "message": "",
        "current": {"node_id": "bfs", "node_uid": "uid-bfs", "node_name": "广度优先搜索"},
        "closure": [
            {
                "node_id": "fifo", "node_uid": "uid-fifo", "node_name": "队列：先进先出",
                "depth": 1, "relation": "依赖", "layer": "fact", "review_status": "reviewed",
                "description": "", "evidence_text": "BFS 用队列保存待访问节点，队首出队决定访问顺序。",
                "evidence_chunk_id": "", "relation_kind": "hard", "path_soft": False,
            },
            {
                "node_id": "linear", "node_uid": "uid-linear", "node_name": "线性表",
                "depth": 2, "relation": "依赖", "layer": "fact", "review_status": "reviewed",
                "description": "", "evidence_text": "先理解线性表，再学队列。",
                "evidence_chunk_id": "", "relation_kind": "hard", "path_soft": False,
            },
        ],
    }


class FakeDb:
    async def get(self, model, ident):
        return SimpleNamespace(
            id=ident, graph_name="data_structures", status="completed",
            node_count=3, edge_count=2, chunk_count=1, quality_report={}, updated_at=None,
        )


class PrerequisiteGapServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_builds_from_ai_closure_and_mastery(self):
        request = PrerequisiteGapRequest(course_id=1, node_uid="uid-bfs", focus="fifo")
        with patch("app.services.prerequisite_gap_service.LearningRunService._course",
                   new=AsyncMock(return_value=_course())), \
             patch("app.services.prerequisite_gap_service.fetch_prerequisite_closure",
                   new=AsyncMock(return_value=_closure())) as fetch, \
             patch.object(PrerequisiteGapService, "_mastery_rows",
                          new=AsyncMock(return_value=[{
                              "node_uid": "uid-fifo", "node_name": "队列：先进先出",
                              "degree": 1.2, "answered": 2, "last_answered_at": None,
                          }])):
            result = await PrerequisiteGapService().build(FakeDb(), 1, request)
        fetch.assert_awaited_once_with(
            "data_structures", node_uid="uid-bfs", max_depth=2, student_id=1,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["course_id"], 1)
        self.assertEqual(result["graph"]["name"], "data_structures")
        fifo = next(gap for gap in result["gaps"] if gap["node_uid"] == "uid-fifo")
        self.assertEqual(fifo["mastery"]["status"], "weak")
        self.assertEqual(fifo["depth"], 1)

    async def test_ai_failure_is_graph_unavailable(self):
        request = PrerequisiteGapRequest(course_id=1, node_uid="uid-bfs")
        with patch("app.services.prerequisite_gap_service.LearningRunService._course",
                   new=AsyncMock(return_value=_course())), \
             patch("app.services.prerequisite_gap_service.fetch_prerequisite_closure",
                   new=AsyncMock(side_effect=RuntimeError("ai down"))):
            result = await PrerequisiteGapService().build(FakeDb(), 1, request)
        self.assertEqual(result["status"], "graph_unavailable")
        self.assertEqual(result["gaps"], [])
        self.assertFalse(result["writes_mastery"])

    async def test_unbound_course_is_graph_unavailable(self):
        request = PrerequisiteGapRequest(course_id=1, node_uid="uid-bfs")
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=None)
        with patch("app.services.prerequisite_gap_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)):
            result = await PrerequisiteGapService().build(FakeDb(), 1, request)
        self.assertEqual(result["status"], "graph_unavailable")


if __name__ == "__main__":
    unittest.main()
