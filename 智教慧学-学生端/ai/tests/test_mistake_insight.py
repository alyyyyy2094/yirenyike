"""错题共性误区归纳回归：mock LLM 客户端，不发起真实调用。

覆盖：prompt 组装（明细与知识点清单注入）、JSON 多层容错、
去重与过滤守卫（node_name 重复/缺 mistake 丢弃）、条数上限与字段截断、
空明细与异常安静降级为空列表。
"""
from unittest.mock import AsyncMock, MagicMock
import unittest

from app.agent.mistake_insight_agent import (
    MAX_INSIGHT_NODES,
    MISTAKE_INSIGHT_SYSTEM_PROMPT,
    MISTAKE_MAX_CHARS,
    SUGGESTION_MAX_CHARS,
    MistakeInsightAgent,
)

DETAIL = {
    "node_name": "循环队列",
    "question_type": "single_choice",
    "question_description": "循环队列队满条件是（ ）",
    "stu_answer": "front == rear",
    "question_answer": "(rear+1) % M == front",
}


def _agent_returning(content: str) -> tuple[MistakeInsightAgent, MagicMock]:
    llm = MagicMock()
    resp = MagicMock()
    resp.content = content
    llm.chat = AsyncMock(return_value=resp)
    return MistakeInsightAgent(llm_client=llm), llm


class PromptBuildTests(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_contains_details_and_node_list(self):
        agent, llm = _agent_returning('{"insights": []}')
        await agent.analyze([DETAIL])
        messages = llm.chat.call_args[0][0]
        user_prompt = messages[1]["content"]
        self.assertTrue(messages[0]["content"].startswith(MISTAKE_INSIGHT_SYSTEM_PROMPT))
        self.assertIn("知识点：循环队列", user_prompt)
        self.assertIn(f"学生答案：{DETAIL['stu_answer']}", user_prompt)
        self.assertIn(f"标准答案：{DETAIL['question_answer']}", user_prompt)
        self.assertIn("涉及的知识点：循环队列", user_prompt)

    async def test_blank_node_shown_as_unlinked(self):
        agent, llm = _agent_returning('{"insights": []}')
        await agent.analyze([{**DETAIL, "node_name": ""}])
        user_prompt = llm.chat.call_args[0][0][1]["content"]
        self.assertIn("知识点：未关联知识点", user_prompt)

    async def test_empty_details_skips_llm(self):
        agent, llm = _agent_returning('{"insights": []}')
        self.assertEqual(await agent.analyze([]), [])
        llm.chat.assert_not_called()


class ParseTests(unittest.IsolatedAsyncioTestCase):
    async def test_plain_json(self):
        agent, _ = _agent_returning(
            '{"insights": [{"node_name": "循环队列", "mistake": "混淆队满与队空判断", "suggestion": "手画环形数组"}]}'
        )
        points = await agent.analyze([DETAIL])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["mistake"], "混淆队满与队空判断")
        self.assertEqual(points[0]["suggestion"], "手画环形数组")

    async def test_markdown_and_surrounding_text(self):
        for content in (
            '```json\n{"insights": [{"node_name": "栈", "mistake": "m", "suggestion": "s"}]}\n```',
            '结果：{"insights": [{"node_name": "栈", "mistake": "m", "suggestion": "s"}]} 以上。',
        ):
            agent, _ = _agent_returning(content)
            self.assertEqual(len(await agent.analyze([DETAIL])), 1)

    async def test_garbage_and_non_dict_root_return_empty(self):
        for content in ("这不是 JSON", '{"other": 1}'):
            agent, _ = _agent_returning(content)
            self.assertEqual(await agent.analyze([DETAIL]), [])

    async def test_missing_mistake_or_node_filtered(self):
        agent, _ = _agent_returning(
            '{"insights": [{"node_name": "栈"}, {"mistake": "无节点名"},'
            ' {"node_name": "队列", "mistake": "有效", "suggestion": "s"}]}'
        )
        points = await agent.analyze([DETAIL])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["node_name"], "队列")

    async def test_duplicate_node_deduped(self):
        agent, _ = _agent_returning(
            '{"insights": ['
            '{"node_name": "栈", "mistake": "第一条", "suggestion": "s1"},'
            '{"node_name": "栈", "mistake": "第二条", "suggestion": "s2"}]}'
        )
        points = await agent.analyze([DETAIL])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["mistake"], "第一条")


class GuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_max_nodes_cap(self):
        items = ",".join(
            f'{{"node_name": "节点{i}", "mistake": "m", "suggestion": "s"}}' for i in range(MAX_INSIGHT_NODES + 5)
        )
        agent, _ = _agent_returning(f'{{"insights": [{items}]}}')
        self.assertEqual(len(await agent.analyze([DETAIL])), MAX_INSIGHT_NODES)

    async def test_field_truncation(self):
        agent, _ = _agent_returning(
            '{"insights": [{"node_name": "栈", "mistake": "' + "误" * 400 + '", "suggestion": "' + "补" * 300 + '"}]}'
        )
        points = await agent.analyze([DETAIL])
        self.assertEqual(len(points[0]["mistake"]), MISTAKE_MAX_CHARS)
        self.assertEqual(len(points[0]["suggestion"]), SUGGESTION_MAX_CHARS)

    async def test_llm_exception_returns_empty(self):
        llm = MagicMock()
        llm.chat = AsyncMock(side_effect=RuntimeError("connection reset"))
        agent = MistakeInsightAgent(llm_client=llm)
        self.assertEqual(await agent.analyze([DETAIL]), [])


if __name__ == "__main__":
    unittest.main()
