"""先修缺口 IO 服务：图加载、掌握度 join 与空态。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.prerequisite_gap_service import PrerequisiteGapRequest, PrerequisiteGapService


def _course():
    return SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)


def _graph():
    nodes = [
        {"id": "bfs", "uid": "uid-bfs", "name": "广度优先搜索", "type": "Algorithm"},
        {"id": "fifo", "uid": "uid-fifo", "name": "队列：先进先出", "type": "Concept"},
        {"id": "linear", "uid": "uid-linear", "name": "线性表", "type": "DataStructure"},
    ]
    edges = [
        {"source": "fifo", "target": "bfs", "relationship_name": "依赖",
         "layer": "fact", "review_status": "reviewed", "confidence": "high",
         "evidence_text": "BFS 用队列保存待访问节点，队首出队决定访问顺序。"},
        {"source": "linear", "target": "fifo", "relationship_name": "依赖",
         "layer": "fact", "review_status": "reviewed", "confidence": "high",
         "evidence_text": "先理解线性表，再学队列。"},
    ]
    return {"nodes": nodes, "edges": edges}


class FakeDb:
    async def get(self, model, ident):
        return SimpleNamespace(
            id=ident, graph_name="data_structures", status="completed",
            node_count=3, edge_count=2, chunk_count=1, quality_report={}, updated_at=None,
        )


class PrerequisiteGapServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_builds_from_graph_and_mastery(self):
        request = PrerequisiteGapRequest(course_id=1, node_uid="uid-bfs", focus="fifo")
        with patch("app.services.prerequisite_gap_service.LearningRunService._course",
                   new=AsyncMock(return_value=_course())), \
             patch("app.services.prerequisite_gap_service.load_scope",
                   new=AsyncMock(return_value=(_course(), _graph(), {}))), \
             patch.object(PrerequisiteGapService, "_mastery_rows",
                          new=AsyncMock(return_value=[{
                              "node_uid": "uid-fifo", "node_name": "队列：先进先出",
                              "degree": 1.2, "answered": 2, "last_answered_at": None,
                          }])):
            result = await PrerequisiteGapService().build(FakeDb(), 1, request)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["course_id"], 1)
        self.assertEqual(result["graph"]["name"], "data_structures")
        fifo = next(gap for gap in result["gaps"] if gap["node_uid"] == "uid-fifo")
        self.assertEqual(fifo["mastery"]["status"], "weak")
        self.assertEqual(fifo["depth"], 1)

    async def test_graph_unavailable_is_explicit(self):
        request = PrerequisiteGapRequest(course_id=1, node_uid="uid-bfs")
        with patch("app.services.prerequisite_gap_service.LearningRunService._course",
                   new=AsyncMock(return_value=_course())), \
             patch("app.services.prerequisite_gap_service.load_scope",
                   new=AsyncMock(side_effect=RuntimeError("graph_unavailable"))):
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
