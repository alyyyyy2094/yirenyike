"""快速/深度对话画像注入与契约差异化回归：mock LLM 客户端，不发起真实调用。"""
from unittest.mock import MagicMock, patch
import unittest

from app.api.chat import (
    DEEP_SYSTEM_PROMPT,
    QUICK_MAX_TOKENS,
    QUICK_SYSTEM_PROMPT,
    deep_chat_stream,
    quick_chat_stream,
)
from app.schemas.chat import DeepChatRequest, QuickChatRequest

WEAK_PROFILE = {"g": {"栈": {"mastery": 0, "answered_count": 2}}}


def _fake_llm(captured):
    llm = MagicMock()

    async def stream(messages, **kwargs):
        captured.append((messages, kwargs))
        yield {"content": "ok"}

    llm.stream = stream
    return llm


async def _drain(response) -> str:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
    return "".join(chunks)


class ChatProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_quick_profile_and_direct_answer_contract(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(
                QuickChatRequest(message="什么是栈", reader_profile=WEAK_PROFILE))
        body = await _drain(response)
        messages, kwargs = captured[0]
        self.assertIn("读者画像", messages[0]["content"])
        self.assertIn("薄弱知识点", messages[0]["content"])
        self.assertEqual(messages[-1]["content"], "什么是栈")
        # 直答契约：基础 prompt + 输出硬上限（"快"的物理保证）
        self.assertTrue(messages[0]["content"].startswith(QUICK_SYSTEM_PROMPT))
        self.assertIn("直答契约", messages[0]["content"])
        self.assertEqual(kwargs.get("max_tokens"), QUICK_MAX_TOKENS)
        self.assertTrue(body.endswith("data: [DONE]\n\n"))

    async def test_empty_profile_keeps_base_prompt(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(QuickChatRequest(message="什么是栈"))
        await _drain(response)
        messages, _ = captured[0]
        self.assertEqual(messages[0]["content"], QUICK_SYSTEM_PROMPT)

    async def test_deep_lecture_contract_without_token_cap(self):
        captured = []
        req = DeepChatRequest(question="红黑树性质证明")
        self.assertEqual(req.reader_profile, {})
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(req)
        await _drain(response)
        messages, kwargs = captured[0]
        self.assertEqual(messages[0]["content"], DEEP_SYSTEM_PROMPT)
        # 讲义契约：固定骨架；不设输出上限（deep 与 quick 的可感知差异之一）
        self.assertIn("定义", DEEP_SYSTEM_PROMPT)
        self.assertIn("小结", DEEP_SYSTEM_PROMPT)
        self.assertNotIn("直答契约", DEEP_SYSTEM_PROMPT)
        self.assertIsNone(kwargs.get("max_tokens"))

        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(
                DeepChatRequest(question="红黑树性质证明", reader_profile=WEAK_PROFILE))
        await _drain(response)
        messages, _ = captured[-1]
        self.assertIn("读者画像", messages[0]["content"])
        self.assertIn("薄弱知识点", messages[0]["content"])
