"""知识点闪卡回归：生成幂等/图中校验/批量上限/内容快照/新卡次日到期/评分流水。不用本机业务数据。

卡片走 review_items.target_type='card'（016 扩展），SM-2 调度/到期/删除零改动——
本文件同时覆盖评分流水（review_grade_log，017）的同事务落库。
"""
from datetime import timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.models.course import Course
from app.models.question import Question
from contextlib import contextmanager
from app.services.consolidation_service import ReviewService, _utcnow


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (ReviewItem, ReviewGradeLog, KgGraph, DocumentChunkRow, Question):
        table.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        scalar=AsyncMock(side_effect=session.scalar),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
        flush=AsyncMock(side_effect=session.flush),
        refresh=AsyncMock(side_effect=session.refresh),
        begin_nested=_fake_begin_nested(session),
    )


def _fake_begin_nested(session: Session):
    """保存点的测试近似：成功路径只 flush；竞态回退路径不在此覆盖（防御分支，唯一约束兜底）"""

    class _CM:
        async def __aenter__(self):
            return None

        async def __aexit__(self, exc_type, exc, tb):
            return False

    def _factory():
        return _CM()

    return _factory


GRAPH_NODES = {
    "循环队列": "循环队列是利用取模运算实现首尾相接的队列结构。",
    "线索二叉树": "线索二叉树利用空指针存储前驱后继信息。",
    "空描述节点": "",
}


class ReviewCardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = ReviewService()

    async def asyncTearDown(self):
        self.session.close()

    def _patch_graph(self, nodes=None, fail=False):
        if fail:
            return patch("app.services.course_scope.load_scope",
                         AsyncMock(side_effect=RuntimeError("graph_unavailable")))
        data = nodes if nodes is not None else GRAPH_NODES
        @contextmanager
        def both():
            with patch.object(ReviewService, "_fetch_graph_nodes", AsyncMock(return_value=data)), patch(
                "app.services.course_scope.load_scope", AsyncMock(return_value=(
                    SimpleNamespace(course_id=1, kg_id=7), {}, {n: {"name": n, "uid": n} for n in data}))), patch(
                "app.services.mastery_service.MasteryService._get_graph_name", AsyncMock(return_value="基准图")):
                yield
        return both()

    async def test_generate_card_success_and_snapshot(self):
        with self._patch_graph():
            result = await self.svc.generate_cards(1, self.db, ["循环队列"])
        self.assertEqual(result["created"], ["循环队列"])
        self.assertEqual(result["skipped"], [])
        row = self.session.query(ReviewItem).one()
        self.assertEqual(row.target_type, "card")
        self.assertIsNone(row.question_id)
        self.assertEqual(row.kg_node_name, "循环队列")
        self.assertEqual(row.card_meta["description"], GRAPH_NODES["循环队列"])
        # 新卡次日进入队列（SM-2 新卡纪律）
        self.assertAlmostEqual((row.due_date - _utcnow()).total_seconds(),
                               timedelta(days=1).total_seconds(), delta=5)

    async def test_generate_card_due_tomorrow_not_in_due_list(self):
        with self._patch_graph():
            await self.svc.generate_cards(1, self.db, ["循环队列"])
        due = await self.svc.due_items(1, self.db)
        self.assertEqual(due["items"], [])  # 明天到期，今天清单为空
        forecast = await self.svc.forecast(1, self.db, days=2)
        self.assertEqual(forecast[1]["count"], 1)  # 明天前瞻可见

    async def test_generate_card_idempotent_skip_exists(self):
        with self._patch_graph():
            first = await self.svc.generate_cards(1, self.db, ["循环队列"])
            second = await self.svc.generate_cards(1, self.db, ["循环队列", "线索二叉树"])
        self.assertEqual(first["created"], ["循环队列"])
        self.assertEqual(second["created"], ["线索二叉树"])
        self.assertEqual(second["skipped"], [{"kg_node_name": "循环队列", "reason": "exists"}])
        self.assertEqual(len(self.session.query(ReviewItem).all()), 2)

    async def test_generate_card_not_in_graph_and_empty_description(self):
        with self._patch_graph():
            result = await self.svc.generate_cards(1, self.db, ["图外节点", "空描述节点"])
        self.assertEqual(result["created"], [])
        reasons = {s["kg_node_name"]: s["reason"] for s in result["skipped"]}
        self.assertEqual(reasons["图外节点"], "ambiguous_or_missing_node")
        self.assertEqual(reasons["空描述节点"], "not_in_graph")  # 空描述无卡可组，同口径跳过

    async def test_generate_card_batch_limit(self):
        names = [f"节点{i}" for i in range(12)]
        graph = {n: f"{n} 的描述" for n in names}
        with self._patch_graph(graph):
            result = await self.svc.generate_cards(1, self.db, names)
        self.assertEqual(len(result["created"]), 10)
        self.assertEqual(result["omitted"], 2)

    async def test_generate_card_empty_names_rejected(self):
        with self.assertRaises(ValueError):
            await self.svc.generate_cards(1, self.db, ["  ", ""])

    async def test_generate_card_graph_unavailable_raises(self):
        with self._patch_graph(fail=True):
            with self.assertRaises(RuntimeError):
                await self.svc.generate_cards(1, self.db, ["循环队列"])
        self.assertEqual(len(self.session.query(ReviewItem).all()), 0)

    async def test_generate_card_chapter_source_from_chunks(self):
        self.session.add(KgGraph(id=7, graph_name="基准图", original_filename="教材.md"))
        self.session.add(DocumentChunkRow(
            id=1, kg_graph_id=7, chunk_text="……",
            chunk_metadata={"entities": ["循环队列"], "chapter_path": "教材 第3章 栈和队列",
                            "source": "数据结构教材.md"}))
        self.session.add(DocumentChunkRow(
            id=2, kg_graph_id=7, chunk_text="……",
            chunk_metadata={"entities": ["别的节点"], "chapter_path": "无关"}))
        self.session.commit()
        with self._patch_graph():
            result = await self.svc.generate_cards(1, self.db, ["循环队列"], graph_name="基准图")
        self.assertEqual(result["created"], ["循环队列"])
        row = self.session.query(ReviewItem).one()
        self.assertEqual(row.card_meta["chapter_path"], "教材 第3章 栈和队列")
        self.assertEqual(row.card_meta["source"], "数据结构教材.md")

    async def test_grade_writes_review_grade_log(self):
        self.session.add(Question(
            question_id=1, question_description="评分流水题", question_answer="A",
            question_type="single", question_difficulty=1, course_id=10, is_public=True))
        self.session.add(ReviewItem(
            stu_id=1, target_type="question", question_id=1, kg_node_name="链表"))
        self.session.add(ReviewItem(
            stu_id=1, target_type="card", question_id=None, kg_node_name="循环队列",
            card_meta={"description": "d", "course_id": 10}))
        self.session.commit()
        svc = ReviewService()
        await svc.grade(1, 1, SimpleNamespace(rating="good"), self.db)
        await svc.grade(1, 2, SimpleNamespace(rating="forget"), self.db)
        logs = self.session.query(ReviewGradeLog).all()
        self.assertEqual(len(logs), 2)
        self.assertEqual({(log.target_type, log.grade) for log in logs},
                         {("question", "good"), ("card", "forget")})
        # 题目型回查 questions.course_id，卡片型取 card_meta.course_id。
        self.assertEqual({log.course_id for log in logs}, {10})

    async def test_due_items_output_includes_card_meta(self):
        now = _utcnow()
        self.session.add(ReviewItem(
            stu_id=1, target_type="card", question_id=None, kg_node_name="循环队列",
            card_meta={"description": "描述", "chapter_path": "第3章"},
            due_date=now - timedelta(hours=1)))
        self.session.commit()
        result = await self.svc.due_items(1, self.db)
        card = result["items"][0]
        self.assertEqual(card["target_type"], "card")
        self.assertEqual(card["card_meta"]["description"], "描述")
        self.assertIsNone(card["question_stem"])

    async def test_remove_card_reuses_existing_semantics(self):
        self.session.add(ReviewItem(
            stu_id=1, target_type="card", question_id=None, kg_node_name="循环队列"))
        self.session.commit()
        ok = await self.svc.remove(1, self.session.query(ReviewItem).one().id, self.db)
        self.assertTrue(ok)
        self.assertEqual(len(self.session.query(ReviewItem).all()), 0)


if __name__ == "__main__":
    unittest.main()
