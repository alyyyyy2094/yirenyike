"""共用 AI 出题回归：五码归一/选项答案一致性/判断答案白名单/难度 clamp/截断/失败降级。不调真实模型。"""
import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from app.question_gen.generator import VALID_TYPES, QuestionGenerator

VALID_RESPONSE = """{"questions": [
  {"question_type": "single_choice", "question_description": "循环队列队空条件是？",
   "question_options": ["A. front==rear", "B. front==rear+1", "C. rear==0", "D. front==0"],
   "question_answer": "A", "question_explanation": "牺牲一格法", "kg_node_name": "循环队列",
   "question_difficulty": 2},
  {"question_type": "判断题", "question_description": "栈是先进先出结构。",
   "question_options": null, "question_answer": "false", "question_explanation": null,
   "kg_node_name": "栈", "question_difficulty": 1},
  {"question_type": "fill_blank", "question_description": "栈的特点是____。",
   "question_options": null, "question_answer": "先进后出", "question_explanation": null,
   "kg_node_name": "栈", "question_difficulty": 2}
]}"""


def _generator_returning(content: str) -> tuple[QuestionGenerator, MagicMock]:
    llm = MagicMock()
    resp = MagicMock()
    resp.content = content
    llm.chat = AsyncMock(return_value=resp)
    return QuestionGenerator(llm_client=llm), llm


class GenerateTests(unittest.IsolatedAsyncioTestCase):
    def test_type_fallback_normalized(self):
        gen, llm = _generator_returning(VALID_RESPONSE)
        drafts = asyncio.run(gen.generate("循环队列是利用取模运算实现首尾相接的队列结构，" * 3))
        self.assertEqual(len(drafts), 3)
        self.assertEqual(drafts[0]["question_type"], "single_choice")
        self.assertEqual(drafts[1]["question_type"], "true_false")  # "判断题" 归一
        self.assertIn(drafts[2]["question_type"], VALID_TYPES)
        # 调用形态：KG flash 档透传 + JSON response_format
        kwargs = llm.chat.call_args.kwargs
        self.assertEqual(kwargs.get("response_format"), {"type": "json_object"})
        self.assertIsNotNone(kwargs.get("profile"))

    def test_option_answer_mismatch_dropped(self):
        bad = """{"questions": [
          {"question_type": "single_choice", "question_description": "题干",
           "question_options": ["A. x", "B. y"], "question_answer": "C",
           "kg_node_name": "栈", "question_difficulty": 2}
        ]}"""
        gen, _ = _generator_returning(bad)
        drafts = asyncio.run(gen.generate("栈是限定仅在表尾进行插入删除操作的线性表，" * 3))
        self.assertEqual(drafts, [])  # 答案字母悬空 → 整题丢弃

    def test_true_false_answer_whitelist(self):
        bad = """{"questions": [
          {"question_type": "true_false", "question_description": "题干",
           "question_options": null, "question_answer": "对", "question_difficulty": 1}
        ]}"""
        gen, _ = _generator_returning(bad)
        drafts = asyncio.run(gen.generate("队列是先进先出的线性表，" * 5))
        self.assertEqual(drafts, [])

    def test_count_cap_and_difficulty_clamp(self):
        many = {"questions": [
            {"question_type": "Q_A", "question_description": f"题{i}", "question_answer": "要点",
             "question_difficulty": 9, "kg_node_name": "栈"}
            for i in range(12)
        ]}
        gen, _ = _generator_returning(__import__("json").dumps(many, ensure_ascii=False))
        drafts = asyncio.run(gen.generate("哈希冲突的处理方法包括链地址法与开放定址法，" * 5, count=3))
        self.assertEqual(len(drafts), 3)
        self.assertTrue(all(d["question_difficulty"] == 5 for d in drafts))  # clamp 1~5

    def test_short_content_rejected(self):
        gen, llm = _generator_returning(VALID_RESPONSE)
        drafts = asyncio.run(gen.generate("太短"))
        self.assertEqual(drafts, [])
        llm.chat.assert_not_awaited()

    def test_llm_failure_degrades_empty(self):
        gen, _ = _generator_returning("")
        gen.llm.chat = AsyncMock(side_effect=RuntimeError("llm down"))
        drafts = asyncio.run(gen.generate("二叉树遍历有前序中序后序三种，" * 5))
        self.assertEqual(drafts, [])  # 安静降级空草稿


class SanitizeTests(unittest.IsolatedAsyncioTestCase):
    def test_garbage_payload_degrades(self):
        gen = QuestionGenerator(llm_client=MagicMock())
        self.assertEqual(gen._sanitize(None, 5), [])
        self.assertEqual(gen._sanitize("not-a-list", 5), [])
        self.assertEqual(gen._sanitize([{"question_type": "single_choice"}], 5), [])  # 缺题干答案

    def test_options_min_two(self):
        gen = QuestionGenerator(llm_client=MagicMock())
        cleaned = gen._clean_options(["A. 只有", "  "])
        self.assertIsNone(cleaned)  # 有效选项不足 2 个
        cleaned2 = gen._clean_options(["A. x", "B. y", "C. z"])
        self.assertEqual(len(cleaned2), 3)


if __name__ == "__main__":
    unittest.main()
