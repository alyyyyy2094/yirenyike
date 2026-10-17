"""图谱节点多状态角标：本人学习状态按节点名计数与合入（内存 SQLite + ASGI 鉴权）。

覆盖：卡点仅未解决 / 共性仅 active / 复习仅到期；同名跨图不混算；他人与学生隔离；
空名不上图；合入只挂 >0 字段；私有染色/角标必须登录。
"""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401 环境占位配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.models.consolidation import ReviewItem
from app.models.kg_graph import KgGraph
from app.models.mistake_pattern import MistakePattern
from app.models.question import Question
from app.models.stuck_point import StuckPoint
from app.api.kg_gateway import (
    _apply_state_counts,
    _grouped_name_counts,
    _personal_state_counts,
    _personal_state_details,
)


def _naive_utc(**delta) -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(**delta)


class PersonalStateCountTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (KgGraph, StuckPoint, MistakePattern, ReviewItem):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(KgGraph(id=1, graph_name='g1', original_filename='原创'))
        self.session.add(KgGraph(id=2, graph_name='g2', original_filename='其它'))
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def _stuck(self, name='栈', status='open', kg_id=1, stu_id=7, description='卡'):
        self.session.add(StuckPoint(stu_id=stu_id, kg_id=kg_id, kg_node_name=name,
                                    description=description, status=status,
                                    resolved_at=_naive_utc() if status == 'resolved' else None))

    def _mistake(self, name='栈', status='active', kg_id=1, stu_id=7, description='共性'):
        self.session.add(MistakePattern(stu_id=stu_id, kg_id=kg_id, kg_node_name=name,
                                        description=description, status=status,
                                        resolved_at=_naive_utc() if status == 'resolved' else None))

    def _review(self, name='栈', due=None, stu_id=7, target_type='node'):
        self.session.add(ReviewItem(stu_id=stu_id, target_type=target_type, kg_node_name=name,
                                    due_date=due if due is not None else _naive_utc(days=-1)))

    async def counts(self, kg_id=1, stu_id=7):
        return await _personal_state_counts(stu_id, kg_id, self.db)

    async def test_only_open_stuck_active_mistake_due_review(self):
        self._stuck('栈')                       # open → 计
        self._stuck('栈', status='resolved')    # 已解决 → 不计
        self._stuck('队列')                     # 另一节点
        self._mistake('栈')                     # active → 计
        self._mistake('队列', status='resolved')  # 已解决 → 不计
        self._review('栈', due=_naive_utc(days=-1))  # 到期 → 计
        self._review('队列', due=_naive_utc(days=3))  # 未到期 → 不计
        self.session.commit()

        result = await self.counts()
        self.assertEqual(result['stuck_open'], {'栈': 1, '队列': 1})
        self.assertEqual(result['mistake_active'], {'栈': 1})
        self.assertEqual(result['review_due'], {'栈': 1})

    async def test_other_graph_excluded_missing_graph_included(self):
        self._stuck('栈', kg_id=2)      # 别的图 → 不计
        self._stuck('队列', kg_id=None)  # 旧数据未标图 → 计入本图
        self._mistake('栈', kg_id=2)
        self._review('栈')  # 复习项无图列，按名字统计
        self.session.commit()

        result = await self.counts(kg_id=1)
        self.assertEqual(result['stuck_open'], {'队列': 1})
        self.assertEqual(result['mistake_active'], {})
        self.assertEqual(result['review_due'], {'栈': 1})

    async def test_other_student_excluded(self):
        self._stuck('栈', stu_id=8)
        self._mistake('栈', stu_id=8)
        self._review('栈', stu_id=8)
        self.session.commit()

        result = await self.counts(stu_id=7)
        self.assertEqual(result, {'stuck_open': {}, 'mistake_active': {}, 'review_due': {}})

    async def test_null_node_name_ignored(self):
        self._stuck(None)
        self._review(None)
        self.session.commit()

        result = await self.counts()
        self.assertEqual(result['stuck_open'], {})
        self.assertEqual(result['review_due'], {})

    async def test_shared_node_counts_aggregate(self):
        for _ in range(3):
            self._stuck('栈')
        self._stuck()  # 第 4 条
        self.session.commit()

        self.assertEqual((await self.counts())['stuck_open'], {'栈': 4})


class ApplyStateCountsTests(unittest.TestCase):
    def test_only_positive_fields_are_attached(self):
        nodes = [{'name': '栈'}, {'name': '队列'}, {'name': ''}]
        _apply_state_counts(nodes, {
            'stuck_open': {'栈': 2, '未在图': 9},
            'mistake_active': {'栈': 0, '队列': 1},
            'review_due': {'队列': 3},
        })
        self.assertEqual(nodes[0], {'name': '栈', 'stuck_open': 2})
        self.assertEqual(nodes[1], {'name': '队列', 'mistake_active': 1, 'review_due': 3})
        self.assertEqual(nodes[2], {'name': ''})

    def test_grouped_name_counts_drops_empty(self):
        self.assertEqual(_grouped_name_counts([('栈', 2), (None, 5), ('', 7), ('队列', 1)]),
                         {'栈': 2, '队列': 1})


class GraphStateAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def test_state_badges_require_auth_before_upstream(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with patch('app.api.kg_gateway._proxy',
                       new=AsyncMock(return_value={'nodes': [], 'edges': []})) as proxy:
                for headers in ({}, {'Authorization': 'Bearer invalid'}):
                    response = await client.get(
                        '/api/kg/graph/data?with_states=true', headers=headers)
                    self.assertIn(response.status_code, (401, 403))
                proxy.assert_not_awaited()

    async def test_node_state_details_require_auth(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with patch('app.api.kg_gateway._personal_state_details', new=AsyncMock()) as details:
                for headers in ({}, {'Authorization': 'Bearer invalid'}):
                    response = await client.get(
                        '/api/kg/graph/node-states?graph_name=g1&node_name=栈', headers=headers)
                    self.assertIn(response.status_code, (401, 403))
                details.assert_not_awaited()


class PersonalStateDetailsTests(unittest.IsolatedAsyncioTestCase):
    """节点状态明细：三类条目内容 + 题干联表 + 图/学生隔离 + 到期天数。"""

    async def asyncSetUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        for model in (KgGraph, StuckPoint, MistakePattern, ReviewItem, Question):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(KgGraph(id=1, graph_name='g1', original_filename='原创'))
        self.session.add(KgGraph(id=2, graph_name='g2', original_filename='其它'))
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_details_only_current_items_with_content(self):
        self.session.add(StuckPoint(stu_id=7, kg_id=1, kg_node_name='快速排序',
                                    description='分区边界搞混', evidence='学生原话', source='chat', status='open'))
        self.session.add(StuckPoint(stu_id=7, kg_id=1, kg_node_name='快速排序',
                                    description='已解决', status='resolved', resolved_at=_naive_utc()))
        self.session.add(MistakePattern(stu_id=7, kg_id=1, kg_node_name='快速排序',
                                        description='基准选取总是取错', suggestion='练三数取中',
                                        question_type='single_choice', status='active'))
        self.session.add(Question(question_id=101, question_description='快速排序最坏时间复杂度？',
                                  question_answer='A', question_type='single_choice',
                                  question_difficulty=3, course_id=1, kg_node_name='快速排序'))
        self.session.add(ReviewItem(stu_id=7, target_type='question', question_id=101,
                                    kg_node_name='快速排序', due_date=_naive_utc(days=-2)))
        self.session.add(ReviewItem(stu_id=7, target_type='card', kg_node_name='快速排序',
                                    due_date=_naive_utc(days=-1), card_meta={'description': '快排要点'}))
        # 非本节点 / 别的图 / 别人的条目都不应出现
        self.session.add(StuckPoint(stu_id=7, kg_id=1, kg_node_name='冒泡排序', description='跨节点'))
        self.session.add(StuckPoint(stu_id=7, kg_id=2, kg_node_name='快速排序', description='跨图'))
        self.session.add(MistakePattern(stu_id=8, kg_id=1, kg_node_name='快速排序', description='别人'))
        self.session.commit()

        result = await _personal_state_details(7, 1, '快速排序', self.db)
        self.assertEqual(result['node_name'], '快速排序')
        self.assertEqual([s['description'] for s in result['stuck_points']], ['分区边界搞混'])
        self.assertEqual(result['stuck_points'][0]['evidence'], '学生原话')
        self.assertEqual([m['description'] for m in result['mistake_patterns']], ['基准选取总是取错'])
        self.assertEqual(result['mistake_patterns'][0]['suggestion'], '练三数取中')
        self.assertEqual(result['mistake_patterns'][0]['question_type'], 'single_choice')
        # 复习：题干联表命中；概念卡带 card_meta；到期天数按 now 计算
        by_type = {r['target_type']: r for r in result['review_items']}
        self.assertEqual(by_type['question']['question_stem'], '快速排序最坏时间复杂度？')
        self.assertGreaterEqual(by_type['question']['overdue_days'], 2)
        self.assertIsNone(by_type['card']['question_stem'])
        self.assertEqual(by_type['card']['card_meta'], {'description': '快排要点'})

    async def test_details_empty_for_unknown_node(self):
        result = await _personal_state_details(7, 1, '不存在的知识点', self.db)
        self.assertEqual(result['stuck_points'], [])
        self.assertEqual(result['mistake_patterns'], [])
        self.assertEqual(result['review_items'], [])

    async def test_details_missing_graph_includes_unscoped(self):
        self.session.add(StuckPoint(stu_id=7, kg_id=None, kg_node_name='栈', description='旧数据'))
        self.session.commit()
        result = await _personal_state_details(7, None, '栈', self.db)
        self.assertEqual([s['description'] for s in result['stuck_points']], ['旧数据'])

