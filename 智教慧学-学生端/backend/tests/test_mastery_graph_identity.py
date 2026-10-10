"""实际SQL隔离回归：个人层级聚合必须核对当前课程图和节点锚点。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401 环境占位配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery as Mastery
from app.services.mastery_service import MasteryService


GRAPH = {'nodes': [{'id': 'c', 'name': '数据结构', 'type': 'Chapter'},
                   {'id': 's', 'name': '栈', 'uid': 'current-stack', 'type': 'Concept'}],
         'edges': [{'source': 'c', 'target': 's', 'relationship_name': '包含'}]}


class HierarchyIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (KgGraph, Course, Mastery):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(KgGraph(id=1, graph_name='current', original_filename='原创'))
        self.session.add(Course(course_id=9, course_name='数据结构', kg_id=1))
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def degree(self, **fields):
        values = dict(stu_id=7, course_id=9, kg_node_name='栈', kg_id=1,
                      kg_node_uid='current-stack', kg_degree=4, answered_count=2)
        values.update(fields)
        self.session.add(Mastery(**values))
        self.session.commit()
        hierarchy = await MasteryService().get_mastery_hierarchy(7, 9, self.db, graph_data=GRAPH)
        return hierarchy['chapters'][0]['knowledge_points'][0]

    async def test_old_graph_excluded(self):
        self.assertEqual((await self.degree(kg_id=2))['answered_count'], 0)

    async def test_uid_mismatch_excluded(self):
        self.assertEqual((await self.degree(kg_node_uid='other-stack'))['answered_count'], 0)

    async def test_zero_answers_excluded(self):
        self.assertEqual((await self.degree(answered_count=0))['degree'], 0)

    async def test_missing_uid_compatible(self):
        self.assertEqual((await self.degree(kg_node_uid=None))['degree'], 4)

    async def test_other_student_excluded(self):
        self.assertEqual((await self.degree(stu_id=8))['answered_count'], 0)

    async def test_valid_zero_degree_is_learned(self):
        point = await self.degree(kg_degree=0)
        self.assertEqual((point['degree'], point['answered_count']), (0, 2))


class GraphAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_coloring_requires_auth_before_upstream(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with patch('app.api.kg_gateway._proxy', new=AsyncMock(return_value={'nodes': [], 'edges': []})) as proxy:
                for headers in ({}, {'Authorization': 'Bearer invalid'}):
                    response = await client.get('/api/kg/graph/data?with_mastery=true', headers=headers)
                    self.assertIn(response.status_code, (401, 403))
                proxy.assert_not_awaited()
                response = await client.get('/api/kg/graph/data')
                self.assertIn(response.status_code, (401, 403))
