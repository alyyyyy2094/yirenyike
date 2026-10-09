"""卡点提炼回归：mock LLM 客户端，不发起真实调用。

覆盖：prompt 组装（题目上下文/对话/已有卡点注入）、JSON 多层容错、
条数上限与字段截断、异常与垃圾输出安静降级为空列表。
"""
from unittest.mock import AsyncMock, MagicMock
import unittest

from app.agent.stuck_extract_agent import (
    DESCRIPTION_MAX_CHARS,
    EVIDENCE_MAX_CHARS,
    MAX_STUCK_POINTS,
    STUCK_EXTRACT_SYSTEM_PROMPT,
    StuckExtractAgent,
)


def _agent_returning(content: str) -> tuple[StuckExtractAgent, MagicMock]:
    llm = MagicMock()
    resp = MagicMock()
    resp.content = content
    llm.chat = AsyncMock(return_value=resp)
    return StuckExtractAgent(llm_client=llm), llm


class PromptBuildTests(unittest.IsolatedAsyncioTestCase):
    """user prompt 组装：题目上下文、对话角色标注、已有卡点防重复段"""

    async def test_prompt_contains_context_dialogue_and_existing_points(self):
        agent, llm = _agent_returning('{"stuck_points": []}')
        await agent.extract(
            question_context="【题目】B树的非叶节点存储什么？（已答错）",
            chat_history=[
                {"role": "user", "content": "B树的非叶节点不存数据吗？"},
                {"role": "assistant", "content": "B树的非叶节点存储索引关键字……"},
            ],
            existing_points=["混淆了B树与B+树的节点功能"],
        )
        messages = llm.chat.call_args[0][0]
        user_prompt = messages[1]["content"]
        self.assertTrue(messages[0]["content"].startswith(STUCK_EXTRACT_SYSTEM_PROMPT))
        self.assertIn("【题目】B树的非叶节点存储什么？", user_prompt)
        self.assertIn("学生：B树的非叶节点不存数据吗？", user_prompt)
        self.assertIn("老师：B树的非叶节点存储索引关键字……", user_prompt)
        self.assertIn("混淆了B树与B+树的节点功能", user_prompt)

    async def test_empty_history_degrades_to_placeholder(self):
        agent, llm = _agent_returning('{"stuck_points": []}')
        await agent.extract("", [], [])
        user_prompt = llm.chat.call_args[0][0][1]["content"]
        self.assertIn("（无对话内容）", user_prompt)
        self.assertIn("（无题目信息）", user_prompt)


class ParseTests(unittest.IsolatedAsyncioTestCase):
    """输出解析容错：合法 / markdown 包裹 / 前后杂质 / 垃圾输出"""

    async def test_plain_json(self):
        agent, _ = _agent_returning(
            '{"stuck_points": [{"description": "混淆B树与B+树叶节点存储", "evidence": "问：B树叶子存数据吗"}]}'
        )
        points = await agent.extract("ctx", [{"role": "user", "content": "q"}])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["description"], "混淆B树与B+树叶节点存储")

    async def test_markdown_wrapped_json(self):
        agent, _ = _agent_returning(
            '```json\n{"stuck_points": [{"description": "d", "evidence": "e"}]}\n```'
        )
        self.assertEqual(len(await agent.extract("", [], [])), 1)

    async def test_json_with_surrounding_text(self):
        agent, _ = _agent_returning(
            '好的，以下是分析结果：{"stuck_points": [{"description": "d", "evidence": "e"}]} 请确认。'
        )
        self.assertEqual(len(await agent.extract("", [], [])), 1)

    async def test_no_confusion_returns_empty(self):
        agent, _ = _agent_returning('{"stuck_points": []}')
        self.assertEqual(await agent.extract("", [], []), [])

    async def test_garbage_output_returns_empty(self):
        agent, _ = _agent_returning("这不是 JSON")
        self.assertEqual(await agent.extract("", [], []), [])

    async def test_non_dict_root_returns_empty(self):
        agent, _ = _agent_returning('{"other": 1}')
        self.assertEqual(await agent.extract("", [], []), [])

    async def test_missing_description_filtered(self):
        agent, _ = _agent_returning(
            '{"stuck_points": [{"evidence": "只有证据"}, {"description": "有效条目", "evidence": "e"}]}'
        )
        points = await agent.extract("", [], [])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["description"], "有效条目")


class GuardTests(unittest.IsolatedAsyncioTestCase):
    """产出守卫：条数上限、字段截断、异常降级"""

    async def test_max_points_cap(self):
        many = ",".join(
            f'{{"description": "d{i}", "evidence": "e{i}"}}' for i in range(MAX_STUCK_POINTS + 3)
        )
        agent, _ = _agent_returning(f'{{"stuck_points": [{many}]}}')
        self.assertEqual(len(await agent.extract("", [], [])), MAX_STUCK_POINTS)

    async def test_field_truncation(self):
        agent, _ = _agent_returning(
            '{"stuck_points": [{"description": "'
            + "长" * 500
            + '", "evidence": "'
            + "证" * 900
            + '"}]}'
        )
        points = await agent.extract("", [], [])
        self.assertEqual(len(points[0]["description"]), DESCRIPTION_MAX_CHARS)
        self.assertEqual(len(points[0]["evidence"]), EVIDENCE_MAX_CHARS)

    async def test_llm_exception_returns_empty(self):
        llm = MagicMock()
        llm.chat = AsyncMock(side_effect=RuntimeError("connection reset"))
        agent = StuckExtractAgent(llm_client=llm)
        self.assertEqual(await agent.extract("ctx", [], []), [])


if __name__ == "__main__":
    unittest.main()
