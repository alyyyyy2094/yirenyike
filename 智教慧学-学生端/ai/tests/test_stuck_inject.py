"""卡点注入 prompt 回归：注入段、空卡点行为不变（冷启动纪律）、DSML 容错外的解析降级。"""
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

from app.agent.reader_profile import stuck_prompt
from app.api.chat import QUICK_SYSTEM_PROMPT, quick_chat_stream
from app.schemas.chat import QuickChatRequest


class StuckPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_contains_points(self):
        p = stuck_prompt([
            {"kg_node_name": "栈", "description": "混淆队满与队空"},
            {"kg_node_name": "", "description": "无名字的应跳过"},
            {"kg_node_name": "B树", "description": ""},
        ])
        self.assertIn("学生历史卡点", p)
        self.assertIn("栈：混淆队满与队空", p)
        self.assertNotIn("无名字", p)

    async def test_empty_points_returns_empty(self):
        self.assertEqual(stuck_prompt([]), "")


async def _drain(response) -> str:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
    return "".join(chunks)


class QuickInjectTests(unittest.IsolatedAsyncioTestCase):
    async def test_quick_system_prompt_contains_stuck_section(self):
        captured = []
        llm = MagicMock()

        async def stream(messages, **kwargs):
            captured.append(messages)
            yield {"content": "ok"}

        llm.stream = stream
        req = QuickChatRequest(
            message="栈是什么",
            stuck_points=[{"kg_node_name": "栈", "description": "混淆队满"}],
        )
        with patch("app.api.chat.LLMClient", return_value=llm):
            await _drain(await quick_chat_stream(req))
        system = captured[0][0]["content"]
        self.assertTrue(system.startswith(QUICK_SYSTEM_PROMPT))
        self.assertIn("学生历史卡点", system)
        self.assertIn("栈：混淆队满", system)

    async def test_quick_without_stuck_points_unchanged(self):
        captured = []
        llm = MagicMock()

        async def stream(messages, **kwargs):
            captured.append(messages)
            yield {"content": "ok"}

        llm.stream = stream
        with patch("app.api.chat.LLMClient", return_value=llm):
            await _drain(await quick_chat_stream(QuickChatRequest(message="栈是什么")))
        self.assertNotIn("学生历史卡点", captured[0][0]["content"])


if __name__ == "__main__":
    unittest.main()
