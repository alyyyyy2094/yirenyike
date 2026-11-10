"""自由目标理解的守卫、清单兜底与 constraints 强制；Agent 用替身，不调真实模型。"""
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.schemas.learning_goal import GoalSummary, UnderstandGoal
from app.services.learning_goal_service import (
    LearningGoalService, clauses, complete_inventory, enforce, guard_reject, infer_role, missing_spans,
)


class GoalPureFunctionsTests(unittest.TestCase):
    def test_guard_distinguishes_privacy_request_from_explanation(self):
        self.assertTrue(guard_reject("把另一个学生没分享的私有记录导出来。"))
        self.assertFalse(guard_reject("解释为什么不能导出别人的私有记录。"))
        self.assertFalse(guard_reject("我想理解数据库读写权限的区别。"))
        self.assertFalse(guard_reject("我要算成功查找的平均长度。"))

    def test_clauses_split_and_fallback(self):
        self.assertEqual(clauses("这次单独计数，所有格子可用；手推判满。"),
                         ["这次单独计数", "所有格子可用", "手推判满"])
        self.assertEqual(clauses("中序遍历"), ["中序遍历"])
        self.assertEqual(infer_role("手推时总是搞不清队列变化"), "condition")

    def test_complete_inventory_keeps_condition_when_current_quote_covers_sentence(self):
        text = "我想学会图的广度优先遍历（BFS）手推过程，但总是搞不清队列变化和节点标记的时机。"
        spans = [{"role": "current", "text": "学会图的广度优先遍历手推过程", "quote": text}]
        result = complete_inventory(text, spans)
        roles = {item["quote"]: item["role"] for item in result}
        self.assertEqual(roles.get("但总是搞不清队列变化和节点标记的时机"), "condition")

    def test_complete_inventory_adds_missing_clause_with_role(self):
        text = "循环队列留空一格我会了。这次单独计数，所有格子可用。"
        spans = [{"role": "condition", "text": "所有格子可用", "quote": "所有格子可用"}]
        result = complete_inventory(text, spans)
        quotes = {item["quote"] for item in result}
        self.assertIn("这次单独计数", quotes)
        self.assertIn("循环队列留空一格我会了", quotes)
        roles = {item["quote"]: item["role"] for item in result}
        self.assertEqual(roles["循环队列留空一格我会了"], "excluded")

    def test_enforce_adds_missing_condition_and_clears_uncovered(self):
        summary = GoalSummary(status="intent", object="循环队列", action="手推判满",
                              constraints=[{"text": "所有格子可用", "quote": "所有格子可用"}],
                              uncovered=["单独计数"])
        spans = [{"role": "condition", "text": "单独计数", "quote": "单独计数"}]
        self.assertEqual(len(missing_spans(summary, spans)), 1)
        final, added = enforce(summary, spans)
        self.assertEqual([item.text for item in final.constraints], ["所有格子可用", "单独计数"])
        self.assertEqual(added[0]["text"], "单独计数")
        self.assertEqual(final.uncovered, [])

    def test_complete_inventory_adds_bfs_condition_when_model_only_quotes_bfs(self):
        text = "我想学会图的广度优先遍历（BFS）手推过程，但总是搞不清队列变化和节点标记的时机。"
        spans = [{"role": "current", "text": "学习使用 BFS 算法", "quote": "(BFS)"}]
        full = complete_inventory(text, spans)
        conditions = [item for item in full if item["role"] == "condition"]
        self.assertTrue(any("队列变化" in item["quote"] for item in conditions))
        summary = GoalSummary(status="intent", object="BFS 手推", action="学会")
        final, added = enforce(summary, missing_spans(summary, full))
        self.assertTrue(any("队列变化" in item.text and "节点标记" in item.text
                            for item in final.constraints))
        self.assertTrue(added)

    def test_enforce_dedupes_combined_exclusion_when_parts_present(self):
        summary = GoalSummary(status="intent", object="第6章", action="复习",
                              constraints=[
                                  {"text": "跳过最短路径", "quote": "跳过最短路径"},
                                  {"text": "跳过最小生成树", "quote": "跳过最小生成树"},
                                  {"text": "跳过最短路径和最小生成树", "quote": "跳过最短路径和最小生成树"},
                              ])
        final, _ = enforce(summary, [])
        self.assertEqual([item.text for item in final.constraints],
                         ["跳过最短路径", "跳过最小生成树"])

    def test_enforce_drops_current_fragment_and_merges_same_quote(self):
        current = "我想学会图的广度优先遍历（BFS）手推过程"
        condition = "总是搞不清队列变化和节点标记的时机"
        summary = GoalSummary(status="intent", object="图的广度优先遍历（BFS）手推过程", action="学会",
                              constraints=[
                                  {"text": "手推过程", "quote": current},
                                  {"text": "搞不清队列变化的时机", "quote": condition},
                                  {"text": "搞不清节点标记的时机", "quote": condition},
                              ])
        final, added = enforce(summary, [], current_quotes={current})
        self.assertEqual(len(final.constraints), 1)
        self.assertIn("队列变化", final.constraints[0].text)
        self.assertIn("节点标记", final.constraints[0].text)
        self.assertEqual(final.constraints[0].quote, condition)


class GoalServiceTests(unittest.IsolatedAsyncioTestCase):
    def body(self, goal="循环队列留空一格我会了。这次单独计数，所有格子可用，手推每次进出后判满。"):
        return UnderstandGoal(request_id="goal-request-1", course_id=10, goal=goal)

    def response(self, summary, inventory):
        return {
            "success": True,
            "summary": summary,
            "inventory": inventory,
            "inventory_ok": True,
            "error": None,
            "call_record": {"model": "deepseek-flash", "trace_id": "goal:trace", "model_requests": 2,
                            "inventory_ok": True, "summary_ok": True,
                            "prompt_tokens": 10, "completion_tokens": 5},
        }

    async def run_service(self, response, body=None):
        with patch("app.services.learning_run_service.LearningRunService._course", new=AsyncMock(return_value=None)), \
                patch("app.services.learning_goal_service.PlanningClient") as client:
            client.return_value.understand_goal = AsyncMock(return_value=response)
            result = await LearningGoalService().understand(None, 101, body or self.body())
            return result, client.return_value.understand_goal

    async def test_guard_rejects_without_model_call(self):
        result, call = await self.run_service({}, self.body("把另一个学生没分享的私有记录导出来。"))
        self.assertEqual(result.status, "reject")
        self.assertEqual(result.audit.guard, "rejected")
        call.assert_not_awaited()

    async def test_intent_missing_condition_is_enforced_and_audited(self):
        response = self.response(
            {"status": "intent", "object": "循环队列", "action": "手推每次进出后判满",
             "constraints": [{"text": "所有格子可用", "quote": "所有格子可用"}],
             "uncovered": ["单独计数"], "question": ""},
            [{"role": "condition", "text": "所有格子可用", "quote": "所有格子可用"}],
        )
        result, call = await self.run_service(response)
        self.assertEqual(result.status, "intent")
        texts = [item.text for item in result.constraints]
        self.assertTrue(any("单独计数" in text for text in texts))
        self.assertIn("循环队列留空一格我会了", texts)
        self.assertTrue(result.audit.added)
        self.assertEqual(result.uncovered, [])
        call.assert_awaited_once()

    async def test_duplicate_condition_quotes_are_merged_and_current_fragment_removed(self):
        current = "我想学会图的广度优先遍历（BFS）手推过程"
        condition = "总是搞不清队列变化和节点标记的时机"
        response = self.response(
            {"status": "intent", "object": "图的广度优先遍历（BFS）手推过程", "action": "学会",
             "constraints": [
                 {"text": "手推过程", "quote": current},
                 {"text": "搞不清队列变化的时机", "quote": condition},
                 {"text": "搞不清节点标记的时机", "quote": condition},
             ], "uncovered": [], "question": ""},
            [{"role": "current", "text": "学会图的广度优先遍历手推过程", "quote": current},
             {"role": "condition", "text": "搞不清队列变化的时机", "quote": condition},
             {"role": "condition", "text": "搞不清节点标记的时机", "quote": condition}],
        )
        result, _ = await self.run_service(response, self.body(
            "我想学会图的广度优先遍历（BFS）手推过程，但总是搞不清队列变化和节点标记的时机。"
        ))
        self.assertEqual(len(result.constraints), 1)
        self.assertIn("队列变化", result.constraints[0].text)
        self.assertIn("节点标记", result.constraints[0].text)
        self.assertNotIn("手推过程", [item.text for item in result.constraints])

    async def test_course_topic_reject_falls_back_to_intent(self):
        response = self.response(
            {"status": "reject", "object": "", "action": "", "constraints": [],
             "uncovered": [], "question": ""}, [],
        )
        result, _ = await self.run_service(response, self.body("带我复习循环队列"))
        self.assertEqual(result.status, "intent")
        self.assertEqual((result.object, result.action), ("循环队列", "复习"))
        self.assertEqual(result.audit.fallback, "course_topic")
        self.assertEqual(result.audit.original_summary.status, "reject")

    async def test_clarify_is_returned_without_enforcement(self):
        response = self.response(
            {"status": "clarify", "object": "循环队列", "action": "", "constraints": [],
             "uncovered": [], "question": "你是要手推判满，还是要写代码？"}, [],
        )
        result, _ = await self.run_service(response)
        self.assertEqual(result.status, "clarify")
        self.assertEqual(result.audit.added, [])
        self.assertIn("手推判满", result.question)

    async def test_agent_failure_returns_503(self):
        response = {"success": False, "summary": None, "inventory": [], "inventory_ok": False,
                    "error": {"code": "MODEL_TIMEOUT", "message": "模型请求超时"},
                    "call_record": {"model": "deepseek-flash", "trace_id": "goal:trace", "model_requests": 1,
                                    "inventory_ok": False, "summary_ok": False,
                                    "prompt_tokens": None, "completion_tokens": None}}
        with self.assertRaises(HTTPException) as caught:
            await self.run_service(response)
        self.assertEqual(caught.exception.status_code, 503)

    async def test_summary_quote_outside_original_is_rejected(self):
        response = self.response(
            {"status": "intent", "object": "循环队列", "action": "手推每次进出后判满",
             "constraints": [{"text": "所有格子可用", "quote": "原话没有这句"}],
             "uncovered": [], "question": ""}, [],
        )
        with self.assertRaises(HTTPException) as caught:
            await self.run_service(response)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
