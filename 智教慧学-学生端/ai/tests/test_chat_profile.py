"""快速/深度对话画像注入与契约差异化回归：mock LLM 客户端与 RAG 检索，不发起真实调用。"""
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

from app.api.chat import (
    DEEP_SYSTEM_PROMPT,
    QUICK_ANSWER_GUARD,
    QUICK_MAX_TOKENS,
    QUICK_SYSTEM_PROMPT,
    deep_chat_stream,
    quick_chat_stream,
)
from app.engines.rag.pipeline import ChunkResult
from app.schemas.chat import DeepChatRequest, QuickChatRequest

WEAK_PROFILE = {"g": {"栈": {"mastery": 0, "answered_count": 2}}}

HASH_CHUNK = ChunkResult(
    chunk_id=1,
    text="冲突处理方法：开放定址法、链地址法、再哈希法与公共溢出区。",
    metadata={},
    chapter_path="第7章 查找 > 7.4 哈希表",
)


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


class DeepTextbookContextTests(unittest.IsolatedAsyncioTestCase):
    """deep 检索增强：注入出处、无结果与检索失败均安静降级"""

    async def test_retrieved_chunks_injected_with_chapter_citation_rule(self):
        captured = []
        pipeline = MagicMock()
        pipeline.retrieve = AsyncMock(return_value=[HASH_CHUNK])
        with patch("app.api.chat.RagPipeline", return_value=pipeline), \
             patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(DeepChatRequest(question="哈希冲突怎么解决"))
        await _drain(response)
        (messages, _), = captured
        system = messages[0]["content"]
        self.assertTrue(system.startswith(DEEP_SYSTEM_PROMPT))
        self.assertIn("教材参考", system)
        self.assertIn("7.4 哈希表", system)
        self.assertIn(HASH_CHUNK.text, system)
        self.assertIn("标注出处", system)
        self.assertNotIn("薄弱知识点", system)
        # 无画像请求：reader_profile 仍透传（空 dict），检索加权在管道内因子恒 1
        pipeline.retrieve.assert_awaited_once_with(
            "哈希冲突怎么解决", top_k=3, source_names=None, reader_profile={})

    async def test_pinned_source_switches_to_material_scope(self):
        """指定资料问答：检索按资料名过滤，注入段与引用规则切换为「资料」口径"""
        captured = []
        pipeline = MagicMock()
        pinned_chunk = ChunkResult(
            chunk_id=2,
            text="装填因子 α = 元素数 / 表长，越大冲突越频繁。",
            metadata={"source": "我的笔记.md"},
            chapter_path="我的笔记.md > 散列表",
            source="我的笔记.md",
        )
        pipeline.retrieve = AsyncMock(return_value=[pinned_chunk])
        with patch("app.api.chat.RagPipeline", return_value=pipeline), \
             patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(DeepChatRequest(
                question="什么是装填因子", source_names=["我的笔记.md"]))
        await _drain(response)
        (messages, _), = captured
        system = messages[0]["content"]
        pipeline.retrieve.assert_awaited_once_with(
            "什么是装填因子", top_k=3, source_names=["我的笔记.md"], reader_profile={})
        self.assertIn("指定资料参考", system)
        self.assertIn("仅基于以下资料回答：我的笔记.md", system)
        self.assertIn(pinned_chunk.text, system)
        self.assertIn("以（资料 章节路径）标注出处", system)
        self.assertIn("该资料未涉及", system)
        self.assertNotIn("## 教材参考", system)

    async def test_empty_retrieval_keeps_plain_lecture_prompt(self):
        captured = []
        pipeline = MagicMock()
        pipeline.retrieve = AsyncMock(return_value=[])
        with patch("app.api.chat.RagPipeline", return_value=pipeline), \
             patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(DeepChatRequest(question="什么是栈"))
        await _drain(response)
        (messages, _), = captured
        self.assertEqual(messages[0]["content"], DEEP_SYSTEM_PROMPT)

    async def test_retrieval_failure_degrades_quietly(self):
        captured = []
        pipeline = MagicMock()
        pipeline.retrieve = AsyncMock(side_effect=RuntimeError("检索组件不可用"))
        with patch("app.api.chat.RagPipeline", return_value=pipeline), \
             patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await deep_chat_stream(DeepChatRequest(question="什么是栈"))
        body = await _drain(response)
        (messages, _), = captured
        self.assertEqual(messages[0]["content"], DEEP_SYSTEM_PROMPT)
        self.assertTrue(body.endswith("data: [DONE]\n\n"))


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

    async def test_answer_guard_appends_no_spoiler_constraint(self):
        """未提交本题（answer_guard=True）：在直答契约后追加"不剧透"约束。"""
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(QuickChatRequest(message="没思路", answer_guard=True))
        await _drain(response)
        messages, _ = captured[0]
        system = messages[0]["content"]
        self.assertTrue(system.startswith(QUICK_SYSTEM_PROMPT))
        self.assertIn(QUICK_ANSWER_GUARD, system)
        self.assertIn("不剧透", system)

    async def test_answer_guard_off_by_default(self):
        """通用对话页默认无约束：system prompt 与基线完全一致。"""
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)):
            response = await quick_chat_stream(QuickChatRequest(message="没思路"))
        await _drain(response)
        messages, _ = captured[0]
        self.assertEqual(messages[0]["content"], QUICK_SYSTEM_PROMPT)
        self.assertFalse(QuickChatRequest(message="x").answer_guard)

    async def test_deep_lecture_contract_without_token_cap(self):
        captured = []
        req = DeepChatRequest(question="红黑树性质证明")
        self.assertEqual(req.reader_profile, {})
        # 本测试只验证画像与讲义契约；教材检索 mock 为空，隔离真实 DB/BGE 依赖
        pipeline = MagicMock()
        pipeline.retrieve = AsyncMock(return_value=[])
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=pipeline):
            response = await deep_chat_stream(req)
        await _drain(response)
        messages, kwargs = captured[0]
        self.assertEqual(messages[0]["content"], DEEP_SYSTEM_PROMPT)
        # 讲义契约：固定骨架；不设输出上限（deep 与 quick 的可感知差异之一）
        self.assertIn("定义", DEEP_SYSTEM_PROMPT)
        self.assertIn("小结", DEEP_SYSTEM_PROMPT)
        self.assertNotIn("直答契约", DEEP_SYSTEM_PROMPT)
        self.assertIsNone(kwargs.get("max_tokens"))

        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=pipeline):
            response = await deep_chat_stream(
                DeepChatRequest(question="红黑树性质证明", reader_profile=WEAK_PROFILE))
        await _drain(response)
        messages, _ = captured[-1]
        self.assertIn("读者画像", messages[0]["content"])
        self.assertIn("薄弱知识点", messages[0]["content"])
