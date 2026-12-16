from __future__ import annotations

import pytest

from app.services.generated_visuals import (
    anchor_offset,
    is_text_only,
    locate_anchor,
    public_authoritative_data,
    validate_generated,
    validate_plan,
    visual_expectation,
)

ANSWER = "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。\n\n- 第二步检查 next\n- 第三步结束"


def test_expectation_and_text_only():
    assert visual_expectation("画一个 KMP 流程图") == "explicit"
    assert visual_expectation("讲一下 KMP") == "auto"
    assert is_text_only("只用文字，不要图")
    assert not is_text_only("给我看看过程")


def test_locate_anchor_paragraph_and_list_boundary():
    quote = "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。"
    found = locate_anchor(ANSWER, quote)
    assert found["start"] == 0
    assert found["end"] > len(quote)
    assert found["end"] == ANSWER.index("- 第二步检查")
    list_anchor = locate_anchor(ANSWER, "第二步检查 next")
    assert list_anchor["end"] == len(ANSWER)
    assert anchor_offset(ANSWER, "第三步结束") == len(ANSWER)


def test_locate_anchor_rejects_missing_duplicate_and_unsafe():
    with pytest.raises(ValueError):
        locate_anchor(ANSWER, "不存在的句子")
    with pytest.raises(ValueError):
        locate_anchor("同一句 \n\n同一句", "同一句")
    with pytest.raises(ValueError):
        locate_anchor("```\ncode\n```\n\n段落", "code")
    with pytest.raises(ValueError):
        locate_anchor("> 引用\n\n段落", "引用")
    with pytest.raises(ValueError):
        locate_anchor("| a | b |\n| - | - |", "a")


def test_plan_validation():
    needed = {
        "needed": True, "kind": "interaction", "title": "next 数组",
        "anchor_quote": "第三步结束", "parameters": {"pattern": "ababa"},
        "brief": "展示推导", "illustrative": False, "reason": "ok",
    }
    out = validate_plan(needed, ANSWER)
    assert out["needed"] is True and out["title"] == "next 数组"
    assert validate_plan({"needed": False, "kind": "other"}, ANSWER)["needed"] is False
    with pytest.raises(ValueError):
        validate_plan(dict(needed, anchor_quote=""), ANSWER)
    with pytest.raises(ValueError):
        validate_plan(dict(needed, kind="bad"), ANSWER)


def test_generated_validation_grounding_and_authoritative_data():
    payload = {
        "title": "动手试试",
        "anchor_quote": "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。",
        "height": 360,
        "html": "<div>ababa</div><script>window.x=1</script>",
        "parameters": {"pattern": "ababa", "i": 4},
        "claims": ["next[4]=3"],
        "illustrative": False,
    }
    result = validate_generated(payload, ANSWER)
    assert result["illustrative"] is False
    assert result["anchor_start"] == 0
    assert result["anchor_end"] > 10

    ungrounded = dict(payload, parameters={"pattern": "zzzz"})
    assert validate_generated(ungrounded, ANSWER)["illustrative"] is True

    with pytest.raises(ValueError):
        validate_generated(dict(payload, html="<!doctype html><div>x</div>"), ANSWER)
    with pytest.raises(ValueError):
        validate_generated(dict(payload, html="<div>" + "a" * 25000 + "</div>"), ANSWER)
    with pytest.raises(ValueError):
        validate_generated(dict(payload, height=700), ANSWER)
    with pytest.raises(ValueError):
        validate_generated(dict(payload, parameters={"pattern": "other"}),
                           ANSWER, authoritative_data={"parameters": {"pattern": "ababa"}})


def test_authoritative_grounding_accepts_renamed_param_and_step_text():
    payload = {
        "title": "KMP next",
        "anchor_quote": "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。",
        "height": 360,
        "html": "<div>ababa</div>",
        "parameters": {"string": "ababa", "i": 4, "steps": ["i=4", "写回"]},
        "claims": ["next[4]=3"],
        "illustrative": False,
    }
    data = {
        "artifact_type": "simulate_example",
        "algorithm": "kmp_next",
        "parameters": {"pattern": "ababa", "i": 4},
        "steps": ["i=4", "写回"],
    }
    result = validate_generated(payload, ANSWER, authoritative_data=data)
    assert result["illustrative"] is False


def test_public_authoritative_data():
    result = {
        "artifacts": [{
            "type": "simulate_example", "status": "validated",
            "data": {
                "algorithm": "kmp_next",
                "parameters": {"algorithm": "kmp_next", "pattern": "ababa"},
                "steps": [{"label": "比较", "text": "i=4"}, {"label": "写回", "text": "next[4]=3"}],
            },
        }],
    }
    data = public_authoritative_data(result)
    assert data is not None
    assert data["algorithm"] == "kmp_next"
    assert data["parameters"]["pattern"] == "ababa"
    assert len(data["steps"]) == 2
