"""视频笔记消费深化回归：一键合并转交既有 merge 管线 / 从笔记出题转发 / 草稿确认入库二次净化。

合并转交断言关键：markdown 落盘临时 .md 后以 JSON {file_path, graph_name, kg_graph_id, source_name}
转发 ai（backend→ai 一跳永远不是 multipart）；确认制在 ai/前端承载，本网关只发起。
"""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import video_gateway
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.question import Question
from app.models.video_note import VideoNote
from app.services.practice_service import PracticeService


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (VideoNote, KgGraph, Course, Question):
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
        refresh=AsyncMock(side_effect=session.refresh),
    )


def _seed_note(session: Session, **overrides):
    note = VideoNote(id=1, stu_id=7, task_id="task-1", status="completed",
                     title="循环队列精讲", markdown="# 循环队列\n牺牲一格法队空判定 front==rear。")
    for k, v in overrides.items():
        setattr(note, k, v)
    session.add(note)
    if session.query(KgGraph).filter_by(id=6).first() is None:
        session.add(KgGraph(id=6, graph_name="kg_base", original_filename="教材.md", status="completed"))
    session.commit()
    return note


class MergeNoteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        task_registration = patch('app.services.account_access.remember_task', AsyncMock())
        task_registration.start()
        self.addCleanup(task_registration.stop)
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)

    async def asyncTearDown(self):
        self.session.close()

    async def test_merge_forwards_markdown_as_tempfile_json(self):
        _seed_note(self.session)
        captured = {}

        async def fake_ai_post(path, payload, timeout=30.0):
            captured["path"], captured["payload"] = path, payload
            return {"task_id": "task-9", "status": "pending"}

        with patch.object(video_gateway, "_ai_post", side_effect=fake_ai_post):
            result = await video_gateway.merge_note_to_graph(
                1, video_gateway.MergeNoteRequest(), {"id": 7}, self.db)
        self.assertEqual(captured["path"], "/kg/merge/upload")
        payload = captured["payload"]
        self.assertEqual(payload["graph_name"], "kg_base")
        self.assertEqual(payload["kg_graph_id"], 6)
        self.assertTrue(payload["source_name"].startswith("视频笔记-"))
        self.assertTrue(payload["source_name"].endswith(".md"))
        # markdown 真实落盘（ai worker 按服务器路径读取）
        self.assertTrue(os.path.exists(payload["file_path"]))
        with open(payload["file_path"], encoding="utf-8") as f:
            self.assertIn("front==rear", f.read())
        os.remove(payload["file_path"])
        self.assertEqual(result["task_id"], "task-9")
        self.assertEqual(result["target_graph_name"], "kg_base")

    async def test_merge_default_targets_first_completed_graph(self):
        self.session.add(KgGraph(id=2, graph_name="old", original_filename="a.md", status="completed"))
        _seed_note(self.session)
        captured = {}

        async def fake_ai_post(path, payload, timeout=30.0):
            captured["payload"] = payload
            return {"task_id": "t", "status": "pending"}

        with patch.object(video_gateway, "_ai_post", side_effect=fake_ai_post):
            result = await video_gateway.merge_note_to_graph(
                1, video_gateway.MergeNoteRequest(), {"id": 7}, self.db)
        self.assertEqual(result["kg_graph_id"], 2)  # id 升序第一张 completed

    async def test_merge_rejects_wrong_owner_and_incomplete(self):
        _seed_note(self.session)
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.merge_note_to_graph(
                1, video_gateway.MergeNoteRequest(), {"id": 8}, self.db)
        self.assertEqual(ctx.exception.status_code, 404)  # 越权同 404（归属校验）
        # 未完成态
        _seed_note(self.session, id=2, task_id="task-2", status="processing", stu_id=7)
        with self.assertRaises(HTTPException) as ctx3:
            await video_gateway.merge_note_to_graph(
                2, video_gateway.MergeNoteRequest(), {"id": 7}, self.db)
        self.assertEqual(ctx3.exception.status_code, 400)

    async def test_merge_explicit_graph_not_found(self):
        _seed_note(self.session)
        with self.assertRaises(HTTPException) as ctx:
            await video_gateway.merge_note_to_graph(
                1, video_gateway.MergeNoteRequest(target_graph_id=999), {"id": 7}, self.db)
        self.assertEqual(ctx.exception.status_code, 404)


class GenerateFromNoteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        _seed_note(self.session)

    async def asyncTearDown(self):
        self.session.close()

    async def test_generate_forwards_content_and_count(self):
        captured = {}

        async def fake_ai_post(path, payload, timeout=30.0):
            captured.update(path=path, payload=payload, timeout=timeout)
            return {"questions": [{"question_type": "Q_A", "question_description": "题",
                                   "question_answer": "要点", "question_difficulty": 3}]}

        with patch.object(video_gateway, "_ai_post", side_effect=fake_ai_post):
            result = await video_gateway.generate_questions_from_note(
                1, video_gateway.GenerateFromNoteRequest(count=3), {"id": 7}, self.db)
        self.assertEqual(captured["path"], "/questions/generate")
        self.assertEqual(captured["payload"]["count"], 3)
        self.assertIn("front==rear", captured["payload"]["content"])
        self.assertGreaterEqual(captured["timeout"], 120)  # LLM 生成不适用默认 30s
        self.assertEqual(len(result["questions"]), 1)

    async def test_generate_ai_failure_propagates_502(self):
        async def boom(path, payload, timeout=30.0):
            raise HTTPException(status_code=502, detail="ai down")

        with patch.object(video_gateway, "_ai_post", side_effect=boom):
            with self.assertRaises(HTTPException) as ctx:
                await video_gateway.generate_questions_from_note(
                    1, video_gateway.GenerateFromNoteRequest(), {"id": 7}, self.db)
        self.assertEqual(ctx.exception.status_code, 502)


class IngestQuestionsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=6))
        self.session.add(KgGraph(id=6, graph_name="ingest_graph", original_filename="test.md", status="completed"))
        self.scope_patch = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
            AsyncMock(return_value={"nodes": [{"name": "循环队列", "uid": "queue"}]}))
        self.scope_patch.start()
        self.addCleanup(self.scope_patch.stop)
        self.session.commit()
        self.svc = PracticeService()

    async def asyncTearDown(self):
        self.session.close()

    @staticmethod
    def _item(**kw):
        base = dict(question_description="队空条件", question_answer="A",
                    question_type="single_choice",
                    question_options=["A. front==rear", "B. front==rear+1"],
                    question_explanation="牺牲一格", kg_node_name="循环队列",
                    question_difficulty=2)
        base.update(kw)
        return SimpleNamespace(**base)

    async def test_ingest_normalizes_and_attaches_course(self):
        items = [
            self._item(),
            self._item(question_type="fill_blank", question_options=None,
                       question_answer="front,rear", question_description="队空条件是____"),
            self._item(question_type="未知题型"),                      # 白名单外跳过
            self._item(question_type="true_false", question_options=None,
                       question_answer="对"),                          # 判断答案非法跳过
            self._item(question_type="multiple_choice", question_answer="C"),  # 选项答案不匹配跳过
        ]
        result = await self.svc.ingest_questions(self.db, items, course_id=None)
        self.assertEqual(result["ingested"], 2)
        self.assertEqual(len(result["skipped"]), 3)
        self.assertEqual(result["course_id"], 1)  # 缺省首课程
        rows = self.session.query(Question).all()
        by_type = {r.question_type for r in rows}
        self.assertEqual(by_type, {"single_choice", "Fill_blanks"})  # fill_blank 归一对齐判分白名单
        for r in rows:
            self.assertEqual(r.course_id, 1)
            self.assertEqual(r.kg_id, 6)  # kg_id 随课程继承

    async def test_ingest_explicit_course_and_missing_course(self):
        result = await self.svc.ingest_questions(self.db, [self._item()], course_id=1)
        self.assertEqual(result["ingested"], 1)
        with self.assertRaises(ValueError):
            await self.svc.ingest_questions(self.db, [self._item()], course_id=99)

    async def test_ingest_preserves_fill_rules_but_rejects_dict_choice(self):
        rules={'accepted_answers':[['头节点']],'case_sensitive':False,
               'keyword_answers':[['头结点']], 'match_modes':['keyword']}
        result=await self.svc.ingest_questions(self.db,[self._item(question_type='Fill_blanks',
            question_answer='头结点',question_options=rules),self._item(question_options={'A':'答案','B':'错误'})],course_id=1)
        self.assertEqual(result['ingested'],1)
        self.assertEqual(self.session.query(Question).one().question_options,rules)
        self.assertEqual(result['skipped'][0]['reason'],'invalid_choice_options')
        # 无课程库
        engine2 = make_engine()
        session2 = Session(engine2)
        try:
            with self.assertRaises(ValueError):
                await PracticeService().ingest_questions(make_db(session2), [self._item()], course_id=None)
        finally:
            session2.close()


if __name__ == "__main__":
    unittest.main()
