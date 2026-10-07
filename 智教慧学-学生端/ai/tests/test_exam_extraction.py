"""试卷拆题器单元测试 — FakeLLM 替身，不调真实模型"""

import asyncio

import pytest

from app.engines.llm.client import ChatResponse
from app.exam_pipeline.extractor import PaperExtractionError, PaperExtractor, map_question_type
from app.exam_pipeline.models import ParsedQuestion


class FakeLLM:
    def __init__(self, content: str = "", error: Exception | None = None):
        self.content = content
        self.error = error
        self.calls: list[dict] = []

    async def chat(self, messages, temperature=0.7, profile=None, **kwargs):
        self.calls.append({"messages": messages, "temperature": temperature})
        if self.error:
            raise self.error
        return ChatResponse(content=self.content, tool_calls=None)


VALID_RESPONSE = '''```json
{"questions": [
  {"no": "1", "type": "单选", "content": "栈的插入删除发生在（　）。", "options": ["A. 栈底", "B. 栈顶"], "score": 2, "answer": null, "knowledge_hint": "栈"},
  {"no": "5(1)", "type": "综合应用", "content": "画出对序列建堆的过程。", "options": [], "score": 5, "answer": null, "knowledge_hint": "堆排序"},
  {"no": "6", "type": "简答", "content": "简述哈希冲突的处理方法。", "options": [], "score": null, "answer": "开放定址法等", "knowledge_hint": ""}
]}
```'''


def test_extract_valid_paper():
    ext = PaperExtractor(llm_client=FakeLLM(VALID_RESPONSE))
    questions = asyncio.run(ext.extract("一、单项选择题\\n1. 栈的插入删除发生在。\\n..."))

    assert len(questions) == 3
    assert questions[0].no == "1"
    assert questions[0].type == "single_choice"
    assert questions[0].options == ["A. 栈底", "B. 栈顶"]
    assert questions[0].score == 2.0
    # 小问拆行保留题号
    assert questions[1].no == "5(1)"
    assert questions[1].type == "Q_A"  # 综合应用归 Q_A
    # 分值缺失为 None；答案抄录卷面
    assert questions[2].score is None
    assert questions[2].answer == "开放定址法等"
    assert questions[2].knowledge_hint == ""


def test_extract_invalid_json_raises():
    ext = PaperExtractor(llm_client=FakeLLM("这不是 JSON，抱歉无法完成"))
    with pytest.raises(PaperExtractionError):
        asyncio.run(ext.extract("试卷内容"))


def test_extract_empty_paper_rejected():
    ext = PaperExtractor(llm_client=FakeLLM('{"questions": []}'))
    with pytest.raises(PaperExtractionError):
        asyncio.run(ext.extract("只有标题没有题目"))


def test_extract_llm_error_wrapped():
    ext = PaperExtractor(llm_client=FakeLLM(error=RuntimeError("timeout")))
    with pytest.raises(PaperExtractionError):
        asyncio.run(ext.extract("试卷内容"))


def test_extract_skips_rows_missing_no_or_content():
    raw = '{"questions": [{"no": "", "content": "x"}, {"no": "2", "content": ""}, {"no": "3", "content": "有效题"}]}'
    ext = PaperExtractor(llm_client=FakeLLM(raw))
    questions = asyncio.run(ext.extract("内容"))
    assert len(questions) == 1
    assert questions[0].no == "3"


def test_map_question_type():
    assert map_question_type("单选") == "single_choice"
    assert map_question_type("单项选择题") == "single_choice"
    assert map_question_type("多选") == "multiple_choice"
    assert map_question_type("判断") == "true_false"
    assert map_question_type("填空") == "fill_blank"
    assert map_question_type("简答") == "Q_A"
    assert map_question_type("名词解释") == "Q_A"
    assert map_question_type("综合应用") == "Q_A"
    assert map_question_type("程序员画图题") == "unknown"
    assert map_question_type("") == "unknown"
    assert map_question_type(None) == "unknown"


def test_parsed_question_defaults():
    q = ParsedQuestion(no="1")
    assert q.type == "unknown"
    assert q.options == []
    assert q.score is None
    assert q.knowledge_hint == ""
