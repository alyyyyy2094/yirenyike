"""快速/深度对话画像注入回归：mock LLM 客户端，不发起真实调用。"""
from unittest.mock import MagicMock, patch
import unittest

from app.api.chat import (
    DEEP_SYSTEM_PROMPT,
    QUICK_SYSTEM_PROMPT,
    deep_chat_stream,
    quick_chat_stream,
)
from app.schemas.chat import DeepChatRequest, QuickChatRequest

WEAK_PROFILE = {"g": {"栈": {"mastery": 0, "answered_count": 2}}}


def _fake_llm(captured):
    llm = MagicMock()

    async def stream(messages, **kwargs):
        captured.append(messages)
        yield {"content": "ok"}

    llm.stream = stream
    return llm


async def _drain(response) -> str:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
    return "".join(chunks)


class ChatProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_quick_profile_injected(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(
                QuickChatRequest(message="什么是栈", reader_profile=WEAK_PROFILE))
        body = await _drain(response)
        self.assertIn("读者画像", captured[0][0]["content"])
        self.assertIn("薄弱知识点", captured[0][0]["content"])
        self.assertEqual(captured[0][-1]["content"], "什么是栈")
        self.assertTrue(body.endswith("data: [DONE]\n\n"))

    async def test_empty_profile_keeps_base_prompt(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(QuickChatRequest(message="什么是栈"))
        await _drain(response)
        self.assertEqual(captured[0][0]["content"], QUICK_SYSTEM_PROMPT)

    async def test_deep_profile_injected_and_schema_default(self):
        captured = []
        req = DeepChatRequest(question="红黑树性质证明")
        self.assertEqual(req.reader_profile, {})
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(req)
        await _drain(response)
        self.assertEqual(captured[0][0]["content"], DEEP_SYSTEM_PROMPT)

        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(
                DeepChatRequest(question="红黑树性质证明", reader_profile=WEAK_PROFILE))
        await _drain(response)
        self.assertIn("读者画像", captured[-1][0]["content"])
        self.assertIn("薄弱知识点", captured[-1][0]["content"])
