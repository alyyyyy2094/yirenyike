"""目标澄清会话：澄清回答进入模型输入、轮次前文与公开会话边界。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.core.config import settings
from app.schemas.learning_goal import GoalClarification
from app.services.learning_goal_service import (
    LearningGoalService,
    build_clarifications,
)


def _response(summary, inventory=None):
    return {
        "success": True,
        "summary": summary,
        "inventory": inventory or [],
        "inventory_ok": True,
        "error": None,
        "call_record": {"model": "deepseek-flash", "trace_id": "goal:trace",
                        "model_requests": 2, "inventory_ok": True, "summary_ok": True,
                        "prompt_tokens": 10, "completion_tokens": 5},
    }


class GoalSessionUnderstandingTests(unittest.IsolatedAsyncioTestCase):
    async def run_understand(self, response, goal="学习栈", clarifications=None):
        clarifications = clarifications or []
        with patch("app.services.learning_run_service.LearningRunService._course",
                   new=AsyncMock(return_value=None)), \
             patch("app.services.learning_goal_service.PlanningClient") as client:
            client.return_value.understand_goal = AsyncMock(return_value=response)
            result = await LearningGoalService()._understand_goal(
                None, 101, 10, goal, clarifications, "goal-request-1"
            )
            return result, client.return_value.understand_goal

    async def test_clarification_answer_is_sent_and_can_supply_quotes(self):
        response = _response(
            {"status": "intent", "object": "栈结构", "action": "学习定义和基本操作",
             "constraints": [{"text": "先手推再做题", "quote": "先手推再做题。"}],
             "uncovered": [], "question": ""},
            [{"role": "condition", "text": "先手推再做题", "quote": "先手推再做题。"}],
        )
        clarification = GoalClarification(question="你是要学习栈的定义，还是练习入栈出栈顺序？",
                                          answer="学习 3.1 栈的定义和基本操作，先手推再做题。")
        result, call = await self.run_understand(response, clarifications=[clarification])
        self.assertEqual(result.status, "intent")
        self.assertEqual(result.object, "栈结构")
        payload = call.call_args.args[0]
        self.assertEqual(payload["model_input"]["text"], "学习栈")
        self.assertEqual(payload["model_input"]["clarifications"][0]["answer"], clarification.answer)
        self.assertEqual(payload["context"]["budget"]["model_requests"], 2)

    async def test_clarification_guard_rejects_without_model_call(self):
        response = _response(
            {"status": "reject", "object": "", "action": "", "constraints": [],
             "uncovered": [], "question": ""}, [],
        )
        result, call = await self.run_understand(
            response,
            clarifications=[GoalClarification(question="你想学什么？",
                                              answer="把另一个学生没分享的私有记录导出来。")],
        )
        self.assertEqual(result.status, "reject")
        self.assertEqual(result.audit.guard, "rejected")
        call.assert_not_awaited()

    async def test_intent_returns_chapter_scope_from_graph(self):
        response = _response(
            {"status": "intent", "object": "图", "action": "复习",
             "constraints": [], "uncovered": [], "question": ""}, [],
        )
        graph = {
            "nodes": [
                {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
                {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
            ],
            "edges": [{"source": "root", "target": "ch6", "relationship_name": "包含"}],
        }
        with patch("app.services.learning_run_service.LearningRunService._course",
                   new=AsyncMock(return_value=None)), \
             patch("app.services.learning_goal_service.PlanningClient") as client, \
             patch("app.services.course_scope.load_scope",
                   new=AsyncMock(return_value=(None, graph, {}))):
            client.return_value.understand_goal = AsyncMock(return_value=response)
            result = await LearningGoalService()._understand_goal(
                object(), 101, 10, "复习第6章 图", [], "goal-request-scope"
            )
        self.assertEqual(result.status, "intent")
        self.assertEqual(result.scope.kind, "chapter")
        self.assertEqual(result.scope.chapter_name, "第6章 图")

    async def test_quote_outside_goal_and_answers_is_rejected(self):
        response = _response(
            {"status": "intent", "object": "栈结构", "action": "学习定义和基本操作",
             "constraints": [{"text": "先手推再做题", "quote": "原话没有这句"}],
             "uncovered": [], "question": ""}, [],
        )
        with self.assertRaises(HTTPException) as caught:
            await self.run_understand(
                response,
                clarifications=[GoalClarification(question="你想学什么？",
                                                  answer="学习 3.1 栈的定义和基本操作。")],
            )
        self.assertEqual(caught.exception.status_code, 503)


class GoalSessionPureTests(unittest.TestCase):
    def test_clarification_count_is_unlimited_but_context_is_not_silently_truncated(self):
        from app.services.learning_goal_service import build_clarifications
        from fastapi import HTTPException
        previous = [SimpleNamespace(question="本轮需要什么？", answer=f"保留第{i}轮条件") for i in range(25)]
        turns = build_clarifications(previous, "本轮需要什么？", "继续保留")
        self.assertEqual(len(turns), 26)
        self.assertEqual(turns[0].answer, "保留第0轮条件")
        previous = [SimpleNamespace(question="本轮需要什么？", answer="字" * 1000)] * 7
        with self.assertRaises(HTTPException) as error:
            build_clarifications(previous, "本轮需要什么？", "继续保留")
        self.assertEqual(error.exception.status_code, 422)

    def test_build_clarifications_keeps_order_and_appends_current_message(self):
        previous = [
            SimpleNamespace(question="先学定义还是先做题？", answer="先学定义。"),
            SimpleNamespace(question="", answer=""),
        ]
        rows = build_clarifications(previous, "要不要手推？", "要，先手推再做题。")
        self.assertEqual([row.question for row in rows], ["先学定义还是先做题？", "要不要手推？"])
        self.assertEqual([row.answer for row in rows], ["先学定义。", "要，先手推再做题。"])

    def test_public_session_reports_remaining_turns_and_turns(self):
        turn = SimpleNamespace(id="t1", turn_index=1, question="先学定义还是先做题？",
                               answer="先学定义。", status="completed", created_at=None)
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: [turn]))),
            scalar=AsyncMock(return_value=1))
        session = SimpleNamespace(
            id="s1", stu_id=101, status="clarify", original_goal="学习栈", current_turn=1,
            request_id="r1",
            result={"status": "clarify", "object": "栈", "question": "要不要手推？",
                    "constraints": [], "uncovered": [],
                    "audit": {"request_id": "r1", "guard": "passed", "model": "deepseek-flash"}},
        )
        public = self._run(LearningGoalService()._public_session(db, session))
        self.assertEqual(public.status, "clarify")
        self.assertIsNone(public.remaining_turns)
        self.assertIsNone(public.daily_limit)
        self.assertIsNone(public.remaining_daily)
        self.assertEqual(public.turns[0].answer, "先学定义。")
        self.assertEqual(public.model, "deepseek-flash")

    def test_public_session_restores_scope(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: []))),
            scalar=AsyncMock(return_value=0))
        session = SimpleNamespace(
            id="s2", stu_id=101, status="intent", original_goal="复习完整本数据结构",
            current_turn=1, request_id="r2",
            result={
                "status": "intent", "object": "数据结构", "action": "复习",
                "constraints": [], "uncovered": [], "question": "",
                "scope": {"status": "resolved", "kind": "course", "options": [],
                          "reason": "course_marker", "message": "已识别为整门课目标。"},
                "audit": {"request_id": "r2", "guard": "passed", "model": "deepseek-flash"},
            },
        )
        public = self._run(LearningGoalService()._public_session(db, session))
        self.assertEqual(public.status, "intent")
        self.assertEqual(public.scope.kind, "course")
        self.assertEqual(public.scope.reason, "course_marker")

    def _run(self, coroutine):
        import asyncio
        return asyncio.run(coroutine)

    def test_daily_usage_counts_reserved_turns(self):
        db = SimpleNamespace(scalar=AsyncMock(return_value=4))
        self.assertEqual(self._run(LearningGoalService()._daily_usage(db, 101)), 4)


if __name__ == '__main__':
    unittest.main()
