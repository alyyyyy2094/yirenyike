from __future__ import annotations

import pytest

from app.services.generated_visuals import (
    anchor_offset,
    is_text_only,
    locate_anchor,
    public_authoritative_data,
    validate_canvas_contract,
    validate_generated,
    validate_plan,
    validate_steps_plan,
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


def test_process_authoritative_data_and_markdown_grounding():
    result = {
        "artifacts": [{
            "type": "demonstrate_process", "status": "draft",
            "data": {
                "title": "KMP 匹配流程",
                "example": "主串 S=abab，模式串 T=aba",
                "steps": [
                    {"title": "初始化", "detail": "i=1，j=1，开始比较"},
                    {"title": "失配回退", "detail": "j=next[j]，i 不动"},
                ],
            },
        }],
    }
    data = public_authoritative_data(result)
    assert data["artifact_type"] == "demonstrate_process"
    assert data["title"] == "KMP 匹配流程"
    assert data["steps"][0] == "初始化：i=1，j=1，开始比较"
    assert len(data["steps"]) == 2

    answer = "下面是 KMP 匹配流程的逐步演示。模式串 ABAB，失配时主串指针**不回溯**，只移动模式串指针。"
    payload = {
        "title": "KMP 匹配流程图",
        "anchor_quote": "下面是 KMP 匹配流程的逐步演示。",
        "height": 420,
        "html": "<div>KMP</div>",
        "parameters": {"pattern": "ABAB", "steps": ["初始化：i=1，j=1，开始比较"]},
        "claims": ["失配时主串指针不回溯，只移动模式串指针", "模式串 ABAB：失配时主串指针不回溯"],
        "illustrative": False,
    }
    valid = validate_generated(payload, answer, mode="explicit", authoritative_data=data)
    assert valid["illustrative"] is False

    payload["parameters"] = {"pattern": "ZZZZ"}
    assert validate_generated(payload, answer, mode="explicit", authoritative_data=data)["illustrative"] is True


def test_steps_plan_validation_and_substeps():
    plan = {
        "needed": True,
        "kind": "flowchart",
        "presentation": "steps",
        "title": "KMP 求 next 流程",
        "anchor_quote": "第三步结束",
        "parameters": {"pattern": "ababa"},
        "illustrative": False,
        "reason": "ok",
        "steps": [
            {
                "title": "准备",
                "detail": "",
                "substeps": [
                    {"detail": "设置 next[0] = -1", "state": ["next[0]=-1"]},
                    {"detail": "从右向左比较字符"},
                ],
            },
            {"title": "比较", "detail": "比较当前字符", "state": ["i=4", "j=2"], "branch": "相等 → 前进"},
            {"title": "回退", "detail": "失配时 j 回到 next[j]", "branch": "不相等 → 回退"},
        ],
    }
    validated = validate_plan(plan, ANSWER)
    assert validated["presentation"] == "steps"
    assert len(validated["steps"]) == 3
    assert len(validated["steps"][0]["substeps"]) == 2
    assert validated["steps"][1]["branch"] == "相等 → 前进"
    steps_payload = validate_steps_plan(validated, ANSWER)
    assert steps_payload["presentation"] == "steps"
    assert steps_payload["html"] == ""

    with pytest.raises(ValueError):
        validate_plan({**plan, "presentation": "canvas"}, ANSWER)
    with pytest.raises(ValueError):
        validate_plan({**plan, "steps": [{"title": "步骤", "detail": ""}]}, ANSWER)
    with pytest.raises(ValueError):
        validate_plan({**plan, "kind": "chart"}, ANSWER)


def test_canvas_contract_rejects_bad_style_and_external_content():
    validate_canvas_contract('<div class="gv-canvas"><div class="gv-card"><p>ok</p></div></div>')
    with pytest.raises(ValueError):
        validate_canvas_contract("<div>missing canvas</div>")
    with pytest.raises(ValueError):
        validate_canvas_contract('<div class="gv-canvas"><a href="https://example.com">x</a></div>')
    with pytest.raises(ValueError):
        validate_canvas_contract('<div class="gv-canvas"><script>fetch("/x")</script></div>')
    with pytest.raises(ValueError):
        validate_canvas_contract('<div class="gv-canvas" style="color:#123456">x</div>')
    validate_canvas_contract('<div class="gv-canvas" style="color:var(--color-primary)">x</div>')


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
