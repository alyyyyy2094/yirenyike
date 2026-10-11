"""结构操作题 AI 生成回归：类型过滤/形态过滤/失败降级/调用形态。不调真实模型。

硬校验（可走通、遍历序一致）在 backend 校验器（test_operation_machine），ai 只做
LLM 提示 + JSON 容错 + 轻量形态过滤——这里验证的是 ai 侧这一段的行为。
"""
import asyncio
import unittest
from unittest import mock
from unittest.mock import AsyncMock, MagicMock

from app.question_gen.operation_generator import generate_operation_questions

LIST_RESPONSE = """{"drafts": [
  {"title": "在第 2 位插入并按位删除", "structure_type": "linked_list",
   "initial_state": {"type": "linked_list", "slots": ["A", "B", "C"]},
   "expected_ops": [{"op": "insert_at", "pos": 2, "value": "X"}, {"op": "delete_at", "pos": 4}],
   "values_pool": ["X", "Y"], "hint": "插入后位号后移", "difficulty": 2, "kg_node_name": "单链表"},
  {"title": "类型不匹配的草稿", "structure_type": "stack",
   "initial_state": {"type": "stack", "slots": [null], "top": -1}, "expected_ops": []},
  {"title": "", "structure_type": "linked_list",
   "initial_state": {"type": "linked_list", "slots": ["A"]}, "expected_ops": []}
]}"""

TREE_RESPONSE = """{"drafts": [
  {"title": "二叉树的中序遍历", "structure_type": "tree_traversal",
   "initial_state": {"type": "tree_traversal", "traversal": "inorder",
     "tree": {"value": "B", "left": {"value": "A", "left": null, "right": null},
              "right": {"value": "C", "left": null, "right": null}}},
   "expected_ops": [{"op": "pick", "value": "A"}, {"op": "pick", "value": "B"}, {"op": "pick", "value": "C"}],
   "values_pool": null, "hint": "左根右", "difficulty": 2, "kg_node_name": "二叉树的遍历"}
]}"""


def _llm_returning(content: str) -> MagicMock:
    llm = MagicMock()
    resp = MagicMock()
    resp.content = content
    llm.chat = AsyncMock(return_value=resp)
    return llm


class OperationGenTests(unittest.IsolatedAsyncioTestCase):
    async def test_linked_list_drafts_filtered(self):
        llm = _llm_returning(LIST_RESPONSE)
        with mock.patch("app.question_gen.operation_generator.LLMClient", return_value=llm):
            drafts = await generate_operation_questions("linked_list", 3)
        # 类型不匹配与空题面的草稿被形态过滤掉，只留 1 条
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["structure_type"], "linked_list")
        # 调用形态：KG flash 档透传 + JSON response_format
        kwargs = llm.chat.call_args.kwargs
        self.assertEqual(kwargs.get("response_format"), {"type": "json_object"})
        self.assertIsNotNone(kwargs.get("profile"))

    async def test_tree_drafts_pass_through(self):
        llm = _llm_returning(TREE_RESPONSE)
        with mock.patch("app.question_gen.operation_generator.LLMClient", return_value=llm):
            drafts = await generate_operation_questions("tree_traversal", 1)
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["initial_state"]["traversal"], "inorder")

    async def test_unknown_structure_returns_empty(self):
        self.assertEqual(await generate_operation_questions("stack", 3), [])

    async def test_llm_failure_degrades_empty(self):
        llm = MagicMock()
        llm.chat = AsyncMock(side_effect=RuntimeError("超时"))
        with mock.patch("app.question_gen.operation_generator.LLMClient", return_value=llm):
            drafts = await generate_operation_questions("linked_list", 3)
        self.assertEqual(drafts, [])

    async def test_malformed_json_degrades_empty(self):
        llm = _llm_returning("这不是 JSON")
        with mock.patch("app.question_gen.operation_generator.LLMClient", return_value=llm):
            drafts = await generate_operation_questions("linked_list", 3)
        self.assertEqual(drafts, [])


if __name__ == "__main__":
    unittest.main()
