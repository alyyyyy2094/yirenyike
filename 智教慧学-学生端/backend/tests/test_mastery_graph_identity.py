"""实际SQL隔离回归：个人层级聚合必须核对当前课程图和节点锚点。"""
import unittest
from copy import deepcopy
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
from app.api.kg_gateway import _flatten_hierarchy_mastery


GRAPH = {'nodes': [{'id': 'c', 'name': '数据结构', 'type': 'Chapter'},
                   {'id': 's', 'name': '栈', 'uid': 'current-stack', 'type': 'Concept'}],
         'edges': [{'source': 'c', 'target': 's', 'relationship_name': '包含'}]}


class HierarchyIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def test_unassigned_and_nonchapter_contains_keep_mastery_and_unique_course_weight(self):
        self.session.add(Mastery(stu_id=7, course_id=9, kg_id=1, kg_node_name='连通分量',
                                 kg_node_uid='component', kg_degree=5, answered_count=1))
        self.session.commit()
        for layout in ('no_parent', 'knowledge_parent', 'chapter_cycle', 'chapter_attached'):
            with self.subTest(layout=layout):
                graph = deepcopy(GRAPH)
                graph['nodes'].append({'id': 'o', 'name': '连通分量', 'type': 'Concept', 'uid': 'component'})
                if layout == 'knowledge_parent':
                    graph['edges'].append({'source': 's', 'target': 'o', 'relationship_name': '包含'})
                elif layout == 'chapter_cycle':
                    graph['nodes'].extend([{'id': x, 'name': x, 'type': 'Chapter'} for x in ('a', 'b')])
                    graph['edges'].extend({'source': a, 'target': b, 'relationship_name': '包含'}
                                          for a, b in (('a', 'b'), ('b', 'a'), ('a', 'o')))
                elif layout == 'chapter_attached':
                    graph['edges'].append({'source': 'c', 'target': 'o', 'relationship_name': '包含'})
                result = await MasteryService().get_mastery_hierarchy(7, 9, self.db, graph_data=graph)
                self.assertEqual(_flatten_hierarchy_mastery(result).get('连通分量'), 1)
                self.assertEqual((result['course_degree'], result['course_process']), (2.5, .5))
                self.assertEqual(len(result['unassigned_knowledge_points']), 0 if layout == 'chapter_attached' else 1)
                self.assertEqual(len(result['chapters']), 1)  # 不伪造章节或改图包含边

    async def test_unassigned_identity_and_zero_score_keep_existing_guards(self):
        graph = deepcopy(GRAPH)
        graph['nodes'].append({'id': 'o', 'name': '连通分量', 'type': 'Concept', 'uid': 'component'})
        for fields, expected in (({'kg_id': 2}, None), ({'kg_node_uid': 'old'}, None),
                                 ({'answered_count': 0}, None), ({'stu_id': 8}, None),
                                 ({'kg_node_uid': None}, 1), ({'kg_degree': 0}, 0)):
            with self.subTest(fields=fields):
                self.session.query(Mastery).delete()
                self.session.add(Mastery(**{**dict(stu_id=7, course_id=9, kg_id=1,
                    kg_node_name='连通分量', kg_node_uid='component', kg_degree=5, answered_count=1), **fields}))
                self.session.commit()
                result = await MasteryService().get_mastery_hierarchy(7, 9, self.db, graph_data=graph)
                self.assertEqual(_flatten_hierarchy_mastery(result).get('连通分量'), expected)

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
