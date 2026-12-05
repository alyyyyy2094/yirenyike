"""掌握度读取的 UID 优先回归：改名对齐、重建拒绝、旧空 UID 名字回退。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery as Mastery
from app.services.mastery_service import MasteryService


def graph(node_name="栈", uid="current-stack"):
    return {
        "nodes": [
            {"id": "c", "name": "第1章 栈", "type": "Chapter"},
            {"id": "s", "name": node_name, "uid": uid, "type": "KnowledgePoint"},
        ],
        "edges": [{"source": "c", "target": "s", "relationship_name": "包含"}],
    }


class MasteryUidReadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (KgGraph, Course, Mastery):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(KgGraph(id=1, graph_name="current", original_filename="原创"))
        self.session.add(Course(course_id=9, course_name="数据结构", kg_id=1))
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add_mastery(self, name, uid, **fields):
        values = dict(stu_id=7, course_id=9, kg_id=1, kg_node_name=name,
                      kg_node_uid=uid, kg_degree=4, answered_count=2)
        values.update(fields)
        self.session.add(Mastery(**values))
        self.session.commit()

    async def point(self, data):
        hierarchy = await MasteryService().get_mastery_hierarchy(
            7, 9, self.db, graph_data=data,
        )
        return hierarchy["chapters"][0]["knowledge_points"][0]

    async def test_renamed_row_maps_to_current_graph_name(self):
        self.add_mastery("旧栈", "current-stack")
        point = await self.point(graph())
        self.assertEqual((point["name"], point["answered_count"], point["degree"]), ("栈", 2, 4))

    async def test_rebuilt_same_name_with_new_uid_is_excluded(self):
        self.add_mastery("栈", "old-stack")
        point = await self.point(graph())
        self.assertEqual((point["answered_count"], point["degree"]), (0, 0))

    async def test_old_empty_uid_still_reads_by_unique_name(self):
        self.add_mastery("栈", None)
        point = await self.point(graph())
        self.assertEqual((point["answered_count"], point["degree"]), (2, 4))

    async def test_duplicate_rows_for_same_uid_are_merged(self):
        self.add_mastery("旧栈", "current-stack", answered_count=2, kg_degree=4)
        self.add_mastery("栈", "current-stack", answered_count=2, kg_degree=2)
        point = await self.point(graph())
        self.assertEqual((point["answered_count"], point["degree"]), (4, 3))


if __name__ == "__main__":
    unittest.main()
