"""拆题难度解析单元测试 — FakeLLM 替身，不调真实模型。

难度应由拆题 LLM 按内容给出（1~5），不再按题型一刀切：
- 合法整数/数字串 → 原样保留；
- 越界、非数、布尔、缺失 → None（约定后端入库回退题型默认档）。
"""

import asyncio

from app.engines.llm.client import ChatResponse
from app.exam_pipeline.extractor import PaperExtractor


class FakeLLM:
    def __init__(self, content: str = ""):
        self.content = content

    async def chat(self, messages, temperature=0.7, profile=None, **kwargs):
        return ChatResponse(content=self.content, tool_calls=None)


def _extract(raw: str):
    return asyncio.run(PaperExtractor(llm_client=FakeLLM(raw)).extract("一、单项选择题\n1. 题干。\n"))


def _raw(difficulty_fragment: str) -> str:
    return ('{"questions": [{"no":"1","type":"单选","content":"题干",'
            '"options":["A. 甲"],"score":2,"answer":null,"knowledge_hint":""'
            + ("," + difficulty_fragment if difficulty_fragment else "") + "}]}")


def test_difficulty_int_kept():
    assert _extract(_raw('"difficulty": 4'))[0].difficulty == 4


def test_difficulty_digit_string_accepted():
    assert _extract(_raw('"difficulty": "3"'))[0].difficulty == 3


def test_difficulty_out_of_range_or_non_numeric_becomes_none():
    for fragment in ('"difficulty": 0', '"difficulty": 9', '"difficulty": -1',
                     '"difficulty": "难"', '"difficulty": true', '"difficulty": null',
                     '"difficulty": 2.5'):
        q = _extract(_raw(fragment))[0]
        # 2.5 走 int() 截断为 2 是允许的（数值型取整）；其余非法一律 None
        if fragment == '"difficulty": 2.5':
            assert q.difficulty == 2, fragment
        else:
            assert q.difficulty is None, fragment


def test_difficulty_missing_is_none():
    assert _extract(_raw(""))[0].difficulty is None
