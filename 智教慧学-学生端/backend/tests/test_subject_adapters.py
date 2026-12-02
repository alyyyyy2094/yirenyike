# -*- coding: utf-8 -*-
"""四类学科兼容夹具与适配器注册表。

边界：这些夹具验证确定性工具/契约，不证明模型教学、教师审校或真人学习效果。
"""
from __future__ import annotations

import asyncio

from app.services.learning_quantitative import QuantitativeInput, analyze
from app.services.subject_adapters import (
    ADAPTERS,
    evaluate_all,
    evaluate_fixture,
    load_fixture,
    subject_for_course_name,
    validate_adapter,
)
from app.services.teaching_runtime.catalog import (
    ANALYZE_QUANTITATIVE,
    FIND_REFERENCE,
    FindReferenceAdapter,
    QuantitativeAdapter,
)
from app.services.teaching_runtime.contracts import (
    ErrorCode,
    ToolCall,
    ToolContext,
)
from app.services.teaching_runtime.executor import ToolExecutor
from app.services.tool_specs import TOOL_SPECS


def test_all_adapters_have_registered_tools_and_fixtures():
    assert set(ADAPTERS) == {
        "data_structures", "mathematics", "natural_science", "humanities", "language",
    }
    for adapter in ADAPTERS.values():
        assert not validate_adapter(adapter), adapter.id
        for name in adapter.tool_allowlist:
            assert name in TOOL_SPECS


def test_four_cross_subject_fixtures_pass_deterministic_checks():
    results = evaluate_all()
    assert {item["subject"] for item in results} == {
        "mathematics", "natural_science", "humanities", "language",
    }
    for item in results:
        assert item["passed"], (item["subject"], item.get("failures"), item.get("error"))


def test_math_fixture_equates_under_given_condition():
    result = evaluate_fixture("mathematics")
    assert result["passed"]
    assert result["actual"]["kind"] == "expression"
    assert result["actual"]["equal"] is True
    assert result["actual"]["excluded_right"] == ["1"]


def test_math_without_given_condition_keeps_intrinsic_domain_difference():
    # 不传 excluded 时，左式在 x=1 无定义、右式有定义；这才是真正的定义域差异。
    actual = analyze(QuantitativeInput(
        expression="(x^2-1)/(x-1)", comparison="x+1", variable="x",
    ))
    assert actual["same_on_common_domain"] is True
    assert actual["equal"] is False
    assert actual["excluded_left"] == ["1"]
    assert actual["excluded_right"] == []


def test_science_fixture_rejects_cross_dimension_summary(monkeypatch):
    adapter = ADAPTERS["natural_science"]
    fixture = load_fixture(adapter)
    broken = {
        **fixture,
        "input": {
            "observations": ["1.2", "800"],
            "observation_units": ["m", "s"],
            "unit": "m",
        },
    }
    monkeypatch.setattr(
        "app.services.subject_adapters.load_fixture", lambda _adapter: broken,
    )
    result = evaluate_fixture("natural_science")
    assert result["passed"] is False
    assert "不能汇总" in result["error"]


def test_humanities_fixture_requires_verbatim_quotes():
    result = evaluate_fixture("humanities")
    assert result["passed"]
    assert all(item["found"] for item in result["actual"]["findings"])
    assert [item["line_start"] for item in result["actual"]["findings"]] == [1, 2]


def test_forged_quote_fails_humanities_contract(monkeypatch):
    adapter = ADAPTERS["humanities"]
    fixture = load_fixture(adapter)
    broken = {
        **fixture,
        "input": {
            **fixture["input"],
            "quotes": ["材料里没有这句话"],
        },
    }
    monkeypatch.setattr(
        "app.services.subject_adapters.load_fixture", lambda _adapter: broken,
    )
    result = evaluate_fixture("humanities")
    assert result["passed"] is False
    assert any(item.startswith("found=[False]") for item in result["failures"])
    assert any(item.startswith("line_start=[None]") for item in result["failures"])


def test_language_fixture_uses_real_review_contract_and_pending_status():
    result = evaluate_fixture("language")
    assert result["passed"]
    actual = result["actual"]
    assert actual["profile"] == "writing"
    assert actual["review_status"] == "pending_manual_review"
    assert actual["formal_score"] is None
    assert actual["recorded_grade"] is False
    assert [item["id"] for item in actual["criteria"]] == ["answer", "evidence", "limits"]


def test_fixture_tool_must_be_in_adapter_allowlist():
    from app.services.subject_adapters import SubjectAdapter

    adapter = ADAPTERS["language"]
    broken = SubjectAdapter(
        id="fixture-check",
        label="夹具校验",
        language="中文",
        course_scope="contract",
        tool_allowlist=("verify_material_quotes",),
        evaluation_modes=("contract",),
        rubric_profiles=("writing",),
        fixture=adapter.fixture,
    )
    errors = validate_adapter(broken)
    assert any("不在白名单" in item for item in errors), errors


def test_course_name_maps_to_registered_subject_and_unknown_is_not_silently_data_structures():
    assert subject_for_course_name("数据结构") == "data_structures"
    assert subject_for_course_name("数学") == ""
    assert subject_for_course_name("") == "data_structures"


def test_executor_rejects_tool_outside_subject_allowlist():
    executor = ToolExecutor({
        FIND_REFERENCE.name: (FIND_REFERENCE, FindReferenceAdapter()),
    })
    call = ToolCall(
        tool_call_id="subject-check-1", name="find_reference",
        version=FIND_REFERENCE.version, arguments={"query": "BFS"},
    )
    result = asyncio.run(executor.execute(
        call, ToolContext(student_id=101, course_id=10, subject_id="humanities"),
    ))
    assert result.ok is False
    assert result.error is not None
    assert result.error.code == ErrorCode.SUBJECT_TOOL_NOT_ALLOWED


def test_executor_rejects_unregistered_subject_before_tool_adapter():
    executor = ToolExecutor({
        FIND_REFERENCE.name: (FIND_REFERENCE, FindReferenceAdapter()),
    })
    call = ToolCall(
        tool_call_id="subject-check-2", name="find_reference",
        version=FIND_REFERENCE.version, arguments={"query": "BFS"},
    )
    result = asyncio.run(executor.execute(
        call, ToolContext(student_id=101, course_id=10, subject_id="unknown"),
    ))
    assert result.ok is False
    assert result.error is not None
    assert result.error.code == ErrorCode.SUBJECT_NOT_REGISTERED


def test_math_subject_allows_registered_quantitative_tool():
    executor = ToolExecutor({
        ANALYZE_QUANTITATIVE.name: (ANALYZE_QUANTITATIVE, QuantitativeAdapter()),
    })
    call = ToolCall(
        tool_call_id="subject-check-3", name="analyze_quantitative",
        version=ANALYZE_QUANTITATIVE.version,
        arguments={"expression": "(x^2-1)/(x-1)", "comparison": "x+1", "variable": "x"},
    )
    result = asyncio.run(executor.execute(
        call, ToolContext(student_id=101, course_id=10, subject_id="mathematics"),
    ))
    assert result.ok is True, result.error


def test_tool_specs_register_status_side_effects_retry_budget_and_acceptance():
    for name, spec in TOOL_SPECS.items():
        assert spec.status == "active", name
        assert spec.side_effects == "read_only", name
        assert spec.retryable is True, name
        assert spec.budget, name
        assert spec.acceptance, name
