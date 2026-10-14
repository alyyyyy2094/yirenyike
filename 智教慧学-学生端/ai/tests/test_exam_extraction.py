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


def test_bold_sections_scope_identical_numbers_including_first_section():
    import json
    from app.exam_pipeline.source_structure import assemble_source_questions
    class ScopedFake:
        async def chat(self,messages,**kwargs):
            is_stack='一、' in messages[-1]['content']
            hint='栈' if is_stack else '链表'
            return ChatResponse(content=json.dumps({'questions':[{'no':'1','type':'简答','content':hint+'结构请说明操作过程。','knowledge_hint':hint}]}))
    text='一、简答题\n1.栈结构请说明操作过程。\n**二、简答题**\n1.链表结构请说明操作过程。'
    hints=asyncio.run(PaperExtractor(llm_client=ScopedFake()).extract(text))
    assert [q.no for q in hints]==['一1','二1']
    assert [q.knowledge_hint for q in assemble_source_questions(text,hints)]==['栈','链表']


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


def test_sanitize_strips_exercise_ref_marks():
    """教材习题号引用标记剥离（卷题清理立项 M1）：窄模式必须含"数字-字母数字"成分。"""
    from app.exam_pipeline.extractor import sanitize_paper_text
    assert sanitize_paper_text(
        "既然可以在 O(n) 时间内找出中位数，快速排序算法 (12-A1) 即可优化至 O(n log n)。"
    ) == "既然可以在 O(n) 时间内找出中位数，快速排序算法即可优化至 O(n log n)。"
    assert sanitize_paper_text("在 BST 中删除两个节点（7-B2），则最终拓扑结构相同。") == \
        "在 BST 中删除两个节点，则最终拓扑结构相同。"


def test_sanitize_keeps_semantic_parens():
    """语义性括号不命中：纯数字差值 / 键值清单 / LaTeX 记法原样保留。"""
    from app.exam_pipeline.extractor import sanitize_paper_text
    assert sanitize_paper_text("共有 (100-1) 种取值") == "共有 (100-1) 种取值"
    assert sanitize_paper_text("在 BST 中删除两个节点（7B3）") == "在 BST 中删除两个节点（7B3）"
    assert sanitize_paper_text(r"复杂度为 $O ( \log n )$") == r"复杂度为 $O ( \log n )$"


def test_sanitize_collapses_whitespace():
    from app.exam_pipeline.extractor import sanitize_paper_text
    assert sanitize_paper_text("高度为  7  层") == "高度为 7 层"


def test_extract_applies_sanitize_to_content_and_options():
    """拆题输出侧：题干与选项同过净化（替身 LLM 注入带习题号标记的原文）。"""
    raw = ('{"questions": [{"no": "8", "type": "判断", '
           '"content": "对 BST 做平衡化 (12-A1) 并没有什么用。", '
           '"options": ["A. 正确 (3-C2)", "B. 错误"], "score": 2, '
           '"answer": null, "knowledge_hint": "平衡二叉树"}]}')
    ext = PaperExtractor(llm_client=FakeLLM(raw))
    questions = asyncio.run(ext.extract("正文"))
    assert questions[0].content == "对 BST 做平衡化并没有什么用。"
    assert questions[0].options == ["A. 正确", "B. 错误"]
