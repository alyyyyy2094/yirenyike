"""引导式问答回归：策略判定 / 级别任务组装 / 答案物理隔离 / 讲解态联动 / 两级失败语义 / meta 事件。

mock LLM 客户端与 RAG 检索，不发起真实调用（真实模型试测由 ai/scripts/archive/test_guided_real_model.py 承担）。
"""
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.agent.guided_playbooks import (
    GUIDED_LECTURE_SUFFIX,
    GUIDED_LEVEL_MAX_TOKENS,
    GUIDED_SYSTEM_PROMPT,
    classify_strategy,
    build_guided_task_message,
)
from app.api.chat import guided_chat_stream
from app.engines.rag.pipeline import ChunkResult
from app.schemas.chat import GuidedChatRequest


def _fake_llm(captured=None, exc: Exception | None = None):
    llm = MagicMock()

    async def stream(messages, **kwargs):
        if captured is not None:
            captured.append((messages, kwargs))
        if exc is not None:
            raise exc
        yield {"content": "提示内容"}
        yield {"content": "……"}

    llm.stream = stream
    return llm


async def _drain(response) -> str:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
    return "".join(chunks)


def _pipeline(return_value=None, side_effect=None):
    p = MagicMock()
    p.retrieve = AsyncMock(return_value=return_value or [], side_effect=side_effect)
    return p


class ClassifyStrategyTests(unittest.TestCase):
    """策略判定：按设计文档 §三 判定顺序（试测集实题口径）"""

    def test_true_false_maps_to_s2(self):
        self.assertEqual(classify_strategy(
            "true_false", "牺牲一个存储单元方案的循环队列中，队满时 front == rear。", "循环队列"), "S2")

    def test_qa_maps_to_s5(self):
        self.assertEqual(classify_strategy(
            "Q_A", "简述单链表中设置头结点的两个主要作用。", "头结点"), "S5")

    def test_fill_count_maps_to_s4(self):
        self.assertEqual(classify_strategy(
            "Fill_blanks", "4 个不同元素依次进栈，则可能的出栈序列共有 ______ 种。", "栈"), "S4")

    def test_fill_pointer_code_maps_to_s3(self):
        self.assertEqual(classify_strategy(
            "Fill_blanks", "p 所指结点之后插入 s 所指新结点，需要依次执行两步操作：第一步 s->next = __", "单链表插入删除运算"), "S3")

    def test_choice_simulation_maps_to_s1(self):
        self.assertEqual(classify_strategy(
            "single_choice", "设元素 1、2、3、4、5 依次进栈，下列出栈序列中不可能得到的是？", "栈"), "S1")

    def test_choice_simulation_by_kg_node(self):
        # 题干无明显过程词，但挂接知识点为拓扑排序（图算法模拟族）→ S1
        self.assertEqual(classify_strategy(
            "single_choice", "下列关于该图的说法正确的是？", "拓扑排序"), "S1")

    def test_choice_concept_falls_back_to_s2(self):
        self.assertEqual(classify_strategy(
            "single_choice", "顺序队列在多次入队、出队后产生「假溢出」的根本原因是？", "假溢出"), "S2")

    def test_unknown_type_falls_back_to_s5(self):
        self.assertEqual(classify_strategy("unknown", "任意题干"), "S5")


class TaskMessageTests(unittest.TestCase):
    """级别任务组装：答案物理隔离 / 讲解态 / 重复语义"""

    BASE = dict(
        strategy="S2",
        question_description="队满时 front == rear。",
        question_type="true_false",
    )

    def test_level_mode_never_includes_reference_answer(self):
        answer = "队满条件应为 (rear+1)%MaxSize==front"
        msg = build_guided_task_message(level=2, reference_answer=answer, question_explanation="解析内容", **self.BASE)
        self.assertIn("【学生请求】", msg)
        self.assertIn("第 2 级提示", msg)
        self.assertNotIn("题库参考答案", msg)
        self.assertNotIn(answer, msg)
        self.assertNotIn("解析内容", msg)

    def test_unveil_includes_reference_answer(self):
        msg = build_guided_task_message(unveil=True, reference_answer="false", **self.BASE)
        self.assertIn("直接看讲解", msg)
        # 判断题参考答案在讲解态中文化：消除英文布尔与"题干命题真假"的歧义（防反向陈述）
        self.assertIn("【题库参考答案】该命题为假（错误）", msg)

    def test_true_false_reference_answer_true_is_localized(self):
        msg = build_guided_task_message(unveil=True, reference_answer="TRUE", **self.BASE)
        self.assertIn("【题库参考答案】该命题为真（正确）", msg)

    def test_non_true_false_reference_answer_kept_as_is(self):
        base = dict(self.BASE, question_type="single_choice")
        msg = build_guided_task_message(unveil=True, reference_answer="B", **base)
        self.assertIn("【题库参考答案】B", msg)

    def test_lecture_suffix_pins_reference_answer(self):
        """讲解态必须以题库参考答案为准，不得反向陈述命题/选项。"""
        self.assertIn("以【题库参考答案】为准", GUIDED_LECTURE_SUFFIX)
        self.assertIn("严禁反向陈述命题或选项", GUIDED_LECTURE_SUFFIX)

    def test_judged_status_switches_to_lecture(self):
        msg = build_guided_task_message(judge_status="failed", level=1, **self.BASE)
        self.assertIn("直接看讲解", msg)

    def test_repeat_askes_rephrase_not_upgrade(self):
        msg = build_guided_task_message(level=1, repeat=True, **self.BASE)
        self.assertIn("换一个角度重新表述", msg)
        self.assertIn("不得给出更高级别", msg)

    def test_s2_level3_asks_student_for_rule_instead_of_quoting_it(self):
        """S2（判断题/概念辨析）：L3 也不复述规则原文，先请学生给出取自教材的规则。"""
        msg = build_guided_task_message(level=3, **self.BASE)
        self.assertIn("写出他从教材取到的判定规则", msg)
        self.assertIn("结论留给他", msg)
        self.assertNotIn("关键规则", msg)

    def test_non_s2_level3_keeps_cumulative_rule_line(self):
        msg = build_guided_task_message(level=3, **dict(self.BASE, strategy="S3"))
        self.assertIn("关键规则", msg)
        self.assertIn("停笔", msg)

    def test_s2_playbook_forbids_rule_text(self):
        """判断题二级提示不给判定规则原文——给出原文＝直接报答案。"""
        self.assertIn("不给规则的具体取值", GUIDED_SYSTEM_PROMPT)
        self.assertIn("禁：写出本题判定所依据的规则原文", GUIDED_SYSTEM_PROMPT)



TEXTBOOK_CHUNK = ChunkResult(
    chunk_id=1,
    text="循环队列：牺牲一个存储单元方案下队空 front==rear，队满 (rear+1)%MaxSize==front。",
    metadata={},
    chapter_path="第3章 栈和队列 > 3.4 队列",
)

GUIDED_BASE_REQ = dict(
    retrieval_scope="graph", kg_graph_ids=[1],
    question_description="采用牺牲一个存储单元方案的循环队列中，队满时 front == rear。",
    question_type="true_false",
    kg_node_name="循环队列",
    level=2,
)


class GuidedEndpointTests(unittest.IsolatedAsyncioTestCase):
    """端点行为：meta 事件 / 注入与接地 / 两级失败语义 / token 上限"""

    async def test_meta_event_and_stream_shape(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ))
        body = await _drain(resp)
        events = [
            json.loads(line[6:])
            for line in body.strip().split("\n\n")
            if line.startswith("data: ") and "[DONE]" not in line
        ]
        self.assertEqual(events[0]["meta"], {"strategy": "S2", "strategy_name": "对照走查", "level": 2, "lecture": False})
        self.assertTrue(any("content" in e for e in events))
        self.assertTrue(body.endswith("data: [DONE]\n\n"))

    async def test_system_prompt_injection_and_textbook_grounding(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([TEXTBOOK_CHUNK])):
            resp = await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ))
        await _drain(resp)
        (messages, kwargs), = captured
        system = messages[0]["content"]
        self.assertTrue(system.startswith(GUIDED_SYSTEM_PROMPT))
        self.assertIn("策略册", system)
        self.assertIn("教材参考", system)
        self.assertIn("3.4 队列", system)
        self.assertIn("队满时 front == rear", messages[-1]["content"])
        self.assertIn("第 2 级提示", messages[-1]["content"])
        self.assertEqual(kwargs.get("max_tokens"), GUIDED_LEVEL_MAX_TOKENS[2])

    async def test_level1_token_cap_and_level_task(self):
        captured = []
        req = dict(GUIDED_BASE_REQ, level=1)
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**req))
        await _drain(resp)
        (messages, kwargs), = captured
        self.assertIn("定位级", messages[-1]["content"])
        self.assertEqual(kwargs.get("max_tokens"), GUIDED_LEVEL_MAX_TOKENS[1])

    async def test_unveil_lecture_mode_no_token_cap_and_answer_injected(self):
        captured = []
        req = dict(GUIDED_BASE_REQ, unveil=True, reference_answer="false", question_explanation="队空才是 front==rear")
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**req))
        body = await _drain(resp)
        (messages, kwargs), = captured
        self.assertTrue(messages[0]["content"].endswith("## 讲解态") or "## 讲解态" in messages[0]["content"])
        self.assertIn("【题库参考答案】该命题为假（错误）", messages[-1]["content"])
        self.assertIn("【题库解析】", messages[-1]["content"])
        self.assertIsNone(kwargs.get("max_tokens"))
        meta = json.loads([l for l in body.split("\n\n") if l.startswith("data: ")][0][6:])
        self.assertTrue(meta["meta"]["lecture"])
        self.assertIsNone(meta["meta"]["level"])

    async def test_judged_failure_switches_to_lecture(self):
        captured = []
        req = dict(GUIDED_BASE_REQ, judge_status="failed", level=1)
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**req))
        await _drain(resp)
        (messages, kwargs), = captured
        self.assertIn("讲解态", messages[0]["content"])
        self.assertIn("直接看讲解", messages[-1]["content"])
        self.assertIsNone(kwargs.get("max_tokens"))

    async def test_retrieval_failure_degrades_quietly(self):
        captured = []
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline(side_effect=RuntimeError("BGE 不可用"))):
            resp = await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ))
        body = await _drain(resp)
        (messages, _), = captured
        # 注入段标题（"## 教材参考（…）"）不在 prompt 中即安静降级；system 里的"教材参考使用规则"是常驻规则
        self.assertNotIn("## 教材参考（检索到的教材片段", messages[0]["content"])
        self.assertTrue(body.endswith("data: [DONE]\n\n"))

    async def test_llm_failure_yields_explicit_error_event(self):
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(exc=RuntimeError("上游超时"))), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ))
        body = await _drain(resp)
        self.assertIn('"error"', body)
        self.assertIn("AI 引导服务暂不可用", body)
        self.assertTrue(body.endswith("data: [DONE]\n\n"))

    async def test_profile_and_stuck_injected(self):
        captured = []
        req = dict(
            GUIDED_BASE_REQ,
            reader_profile={"g": {"循环队列": {"mastery": 0, "answered_count": 2}}},
            stuck_points=[{"kg_node_name": "循环队列", "description": "牺牲空位语义困惑"}],
        )
        with patch("app.api.chat.LLMClient", return_value=_fake_llm(captured)), \
             patch("app.api.chat.RagPipeline", return_value=_pipeline([])):
            resp = await guided_chat_stream(GuidedChatRequest(**req))
        await _drain(resp)
        (messages, _), = captured
        self.assertIn("读者画像", messages[0]["content"])
        self.assertIn("卡点", messages[0]["content"])


    async def test_guided_graph_scope_reaches_retriever(self):
        pipeline = _pipeline([TEXTBOOK_CHUNK])
        with patch("app.api.chat.LLMClient", return_value=_fake_llm()), \
             patch("app.api.chat.RagPipeline", return_value=pipeline):
            resp = await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ, source_names=["指定教材"]))
            await _drain(resp)
        self.assertEqual(pipeline.retrieve.call_args.kwargs["kg_graph_ids"], [1])
        self.assertEqual(pipeline.retrieve.call_args.kwargs["source_names"], ["指定教材"])

    async def test_unbound_skips_retrieval_and_selected_source_failure_is_explicit(self):
        from fastapi import HTTPException
        pipeline = _pipeline([])
        with patch("app.api.chat.LLMClient", return_value=_fake_llm()), \
             patch("app.api.chat.RagPipeline", return_value=pipeline):
            req = dict(GUIDED_BASE_REQ, retrieval_scope="none", kg_graph_ids=[])
            await _drain(await guided_chat_stream(GuidedChatRequest(**req)))
            pipeline.retrieve.assert_not_awaited()
            with self.assertRaises(HTTPException) as error:
                await guided_chat_stream(GuidedChatRequest(**GUIDED_BASE_REQ, source_names=["指定教材"]))
            self.assertEqual(error.exception.status_code, 503)

if __name__ == "__main__":
    unittest.main()
