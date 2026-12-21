import asyncio
import copy
import json

import pytest

from app.services import visual_mismatch_audit as audit
from app.services import visual_oracle as oracle
from app.services import visual_pipeline as pipeline

WIDTHS = (960, 360, 390, 768)
TOP_KEYS = {
    "schema", "round", "phase", "case_count", "run_count", "failed_runs",
    "difference_count", "failure_count", "truncated", "first_failure",
    "categories", "sources", "reference", "failures",
}
ENTRY_KEYS = {"case_index", "width", "source", "category", "count", "matched", "restore"}
REFERENCE_KEYS = {"status", "basis", "verified_case_count"}


def slot_def(slot_id="s", **extra):
    slot = {
        "id": slot_id,
        "delivery": "canvas",
        "required_actions": [],
        "state_schema": "custom",
        "acceptance": [{"id": "c", "check": "一致"}],
    }
    slot.update(extra)
    return slot


def make_case(name, selector, expected, *, steps=None):
    return {
        "name": name,
        "steps": steps or [{"action": "click", "selector": selector}],
        "expected": expected,
    }


def make_row(case, width, **overrides):
    row = {
        "name": case["name"],
        "width": width,
        "ok": True,
        "layout": {
            "overflow": False,
            "text": "合成页面",
            "arrows": 0,
            "labels": [],
            "obscured": [],
            "clipped": [],
            "shapes": 1,
        },
        "before": "a" * 64,
        "intermediate": None,
        "after": "b" * 64,
        "matched": True,
        "mismatches": [],
        "domChanged": True,
        "stateChanged": True,
        "trace": [],
    }
    row.update(overrides)
    return row


def install_model(monkeypatch, handler):
    calls = []

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        record = {"phase": phase, "payload": copy.deepcopy(payload)}
        calls.append(record)
        result = handler(phase, payload)
        if asyncio.iscoroutine(result):
            result = await result
        return result

    monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
    return calls


def assert_audit_shape(record):
    assert set(record) == TOP_KEYS
    assert record["schema"] == audit.SCHEMA
    assert record["phase"] in audit.PHASES
    assert type(record["round"]) is int and 1 <= record["round"] <= audit.MAX_ROUND
    for key in ("case_count", "run_count", "failed_runs", "difference_count", "failure_count"):
        assert type(record[key]) is int and 0 <= record[key] <= max(
            audit.MAX_CASES, audit.MAX_RUNS, audit.MAX_DIFFERENCES, audit.MAX_FAILURES)
    assert type(record["truncated"]) is bool
    assert set(record["sources"]) == set(audit.SOURCES)
    assert all(type(value) is int and 0 <= value <= audit.MAX_CASES
               for value in record["sources"].values())
    assert set(record["reference"]) == REFERENCE_KEYS
    assert record["reference"]["status"] in audit.REFERENCE_STATUSES
    assert record["reference"]["basis"] in audit.REFERENCE_BASES
    assert type(record["reference"]["verified_case_count"]) is int
    assert record["reference"]["verified_case_count"] <= audit.MAX_RUNS
    assert record["categories"] == [c for c in audit.CATEGORIES if c in record["categories"]]
    assert len(record["failures"]) <= audit.MAX_ENTRIES
    for entry in record["failures"]:
        assert set(entry) == ENTRY_KEYS
        assert entry["source"] in audit.SOURCES
        assert entry["category"] in audit.CATEGORIES
        assert type(entry["count"]) is int and 1 <= entry["count"] <= audit.MAX_FAILURES
        assert type(entry["restore"]) is bool
        assert entry["case_index"] is None or 1 <= entry["case_index"] <= audit.MAX_CASES
        assert entry["width"] is None or 1 <= entry["width"] <= audit.MAX_WIDTH
        assert entry["matched"] is None or type(entry["matched"]) is bool
    if record["failures"]:
        assert record["first_failure"] == record["failures"][0]
        assert set(record["first_failure"]) == ENTRY_KEYS
    else:
        assert record["first_failure"] is None


def test_mismatch_categories_nested_restore_and_sanitized():
    basic = make_case("SECRET_CASE", "#SECRET_SELECTOR", {"SECRET_FIELD": "SECRET_EXPECTED"})
    restore_case = {
        "name": "SECRET_RESTORE_CASE",
        "steps": [
            {"action": "click", "selector": "#SECRET_SELECTOR", "expected": {"SECRET_FIELD": "SECRET_EXPECTED"}},
            {"action": "click", "selector": "#SECRET_SELECTOR"},
        ],
        "expected": {"SECRET_FIELD": "SECRET_EXPECTED"},
        "restoreAfter": 1,
    }

    def classified(expected, actual, case=basic, **extra):
        item = {
            "index": 1,
            "key": "SECRET_KEY",
            "expected": expected,
            "actual": actual,
            "keys": ["SECRET_KEY", "SECRET_OTHER"],
        }
        item.update(extra)
        return audit.classify_mismatch(case, item)

    assert classified('{"n":1}', "未上报该字段") == ("missing_field", False)
    assert classified("1", None) == ("missing_field", False)
    assert classified('{"a":{"b":1}}', '{"a":{}}') == ("missing_field", False)
    assert classified('{"a":true}', '{"a":1}') == ("type_mismatch", False)
    assert classified("true", "1") == ("type_mismatch", False)
    assert classified("null", "0") == ("type_mismatch", False)
    assert classified("[1,2]", "[2,1]") == ("value_mismatch", False)
    assert classified('{"a":1', '{"a":2}') == ("unknown", False)
    assert audit.classify_mismatch(basic, {"error": "快照缺失或不符合宿主协议"}) == (
        "snapshot_protocol", False)
    assert audit.classify_mismatch(basic, {"error": "控件被遮挡"}) == (
        "non_snapshot_failure", False)
    assert classified("1", "2", restore_case, index=2) == ("restore_mismatch", True)
    assert classified("1", "2", {
        "name": "单步恢复",
        "steps": [{"action": "click", "selector": "#go", "expected": {"n": 1}}],
        "expected": {"n": 1},
        "restoreAfter": 1,
    }) == ("value_mismatch", False)
    assert classified("1", "2", restore_case, index=3) == ("value_mismatch", False)
    for index in (1, 2):
        assert audit.classify_mismatch(restore_case, {"index": index, "error": "控件被遮挡"}) == (
            "non_snapshot_failure", False)
        assert audit.classify_mismatch(restore_case, {"index": index, "error": "快照缺失或不符合宿主协议"}) == (
            "snapshot_protocol", False)
    assert audit.classify_mismatch(basic, {"index": 1, "error": "SECRET_RAW_ERROR"})[0] == "non_snapshot_failure"
    assert audit.classify_mismatch(basic, {"index": 1})[0] == "unknown"
    assert audit.classify_mismatch(basic, "SECRET_RAW_ITEM")[0] == "unknown"

    cases = [basic, restore_case]
    rows = [
        make_row(restore_case, 960, ok=False, matched=False, mismatches=[
            {"index": 2, "key": "SECRET_KEY", "expected": '{"SECRET_FIELD":1}',
             "actual": '{"SECRET_FIELD":2}', "keys": ["SECRET_KEY"]},
            {"index": 2, "key": "SECRET_KEY", "expected": "true", "actual": "1", "keys": ["SECRET_KEY"]},
        ]),
    ]
    record = audit.build_round_audit(
        {"cases": cases, "runs": rows, "error": "SECRET_ERROR", "review": {"verdict": "fail"}},
        cases=cases, origins=["model_tests", "supplement"],
        reference=[], model=[basic], supplement=[restore_case],
        reference_status="not_run", reference_basis="none", round_number=1,
    )
    assert_audit_shape(record)
    encoded = json.dumps(record, ensure_ascii=False)
    for secret in (
        "SECRET_CASE", "SECRET_RESTORE_CASE", "SECRET_SELECTOR", "SECRET_FIELD",
        "SECRET_EXPECTED", "SECRET_KEY", "SECRET_OTHER", "SECRET_ERROR", "SECRET_RAW",
    ):
        assert secret not in encoded
    assert record["phase"] == "review"
    assert record["first_failure"]["case_index"] == 2
    assert record["first_failure"]["width"] == 960
    assert record["first_failure"]["source"] == "supplement"
    assert record["first_failure"]["category"] == "restore_mismatch"
    assert record["first_failure"]["restore"] is True
    assert record["sources"] == {
        "reference": 0, "model_tests": 1, "historical_regression": 0,
        "supplement": 1, "unknown": 0,
    }
    assert record["difference_count"] == 2
    assert record["failed_runs"] == 1
    assert record["reference"]["status"] == "not_run"


def test_freeze_cases_type_null_nested_array_and_same_name_paths():
    same_name = [
        make_case("同名", "#a", {"value": 1}),
        make_case("同名", "#b", {"value": [True, None]}),
    ]
    assert len(oracle.freeze_cases([], same_name).cases) == 2

    base = make_case("嵌套", "#x", {"obj": {"a": [1, 2], "b": None}})
    for other in (
        {"obj": {"a": [1, 2]}},
        {"obj": {"a": [1, 2], "b": 0}},
        {"obj": {"a": [2, 1], "b": None}},
        {"obj": {"a": [1, True], "b": None}},
    ):
        with pytest.raises(oracle.OracleConflict):
            oracle.freeze_cases([], [base, make_case("另一例", "#x", other)])
    oracle.freeze_cases([], [base, make_case("另一例", "#x", {"obj": {"a": [1, 2.0], "b": None}})])

    with pytest.raises(oracle.OracleConflict):
        oracle.freeze_cases([], [base, make_case("不同值", "#x", {"obj": {"a": [1, 2], "b": True}})])
    for bad in ({"v": (1, 2)}, {"v": {1: "x"}}):
        with pytest.raises(oracle.OracleConflict):
            oracle.freeze_cases([], [make_case("坏值", "#x", bad)])

    with pytest.raises(oracle.OracleConflict):
        oracle.freeze_cases([], [make_case("非字符串键", "#x", {1: "x"})])

    frozen = oracle.freeze_cases([], [base])
    base["expected"]["obj"]["a"].append(9)
    assert frozen.cases[0]["expected"] == {"obj": {"a": [1, 2], "b": None}}

    restore_path = {
        "name": "恢复",
        "steps": [
            {"action": "click", "selector": "#go", "expected": {"n": 1}},
            {"action": "click", "selector": "#go", "expected": {"n": 2}},
        ],
        "expected": {"n": 2},
        "restoreAfter": 1,
    }
    normal_path = {
        "name": "普通",
        "steps": [
            {"action": "click", "selector": "#go", "expected": {"n": 1}},
            {"action": "click", "selector": "#go", "expected": {"n": 3}},
        ],
        "expected": {"n": 3},
    }
    assert len(oracle.freeze_cases([], [restore_path, normal_path]).cases) == 2

    with pytest.raises(oracle.OracleConflict):
        oracle.freeze_cases([], [dict(restore_path, restoreAfter=True)])
    with pytest.raises(ValueError):
        oracle.freeze_cases([], [dict(restore_path, restoreAfter=True)])
    with pytest.raises(oracle.OracleConflict):
        oracle.freeze_cases([], [dict(restore_path, restoreAfter=3)])
    with pytest.raises(oracle.OracleConflict):
        oracle.freeze_cases([], [dict(restore_path, restoreAfter=2, steps=[
            {"action": "click", "selector": "#go", "expected": {"n": 1}},
            {"action": "click", "selector": "#go"},
        ], expected={"n": 1})])


def test_reference_program_missing_conflict_and_capture_isolation(monkeypatch):
    case = make_case("单步", "#go", {"n": 1})

    async def forbidden(*args, **kwargs):
        pytest.fail("缺失程序或错位输入不得执行")

    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program("", [{}], [case]))
    assert error.value.category == "reference_execution"
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program("p", [], [case]))
    assert error.value.category == "reference_count"
    inputs = [{"initial": {}, "steps": [{"action": "click", "selector": "#other"}], "keys": ["n"]}]
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program("p", inputs, [case]))
    assert (error.value.category, error.value.index) == ("reference_fields", 1)
    inputs = [{"initial": {}, "steps": [{"action": "click", "selector": "#go"}], "keys": ["wrong"]}]
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program("p", inputs, [case]))
    assert error.value.category == "reference_fields"

    captured = []

    async def conflicting(request, reference=False):
        return [{"n": 2}]

    monkeypatch.setattr(pipeline, "isolated_report", conflicting)
    good_inputs = [{"initial": {}, "steps": [{"action": "click", "selector": "#go"}], "keys": ["n"]}]
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program("p", good_inputs, [case], capture=captured.append))
    assert (error.value.category, error.value.index) == ("reference_value", 1)
    captured[0]["cases"][0]["expected"]["n"] = 999
    captured[0]["inputs"][0]["keys"].append("x")
    assert case["expected"] == {"n": 1}
    assert good_inputs[0]["keys"] == ["n"]

    async def boolean_output(request, reference=False):
        return [{"n": True}]

    monkeypatch.setattr(pipeline, "isolated_report", boolean_output)
    with pytest.raises(pipeline.ReferenceConflict) as error:
        asyncio.run(pipeline.verify_program(
            "p", good_inputs, [case], fields={"n": {"kind": "number"}}))
    assert error.value.category == "reference_type"


@pytest.mark.parametrize("missing_rounds", [1, 2])
def test_generate_missing_reference_program_rechecks_once(monkeypatch, missing_rounds):
    slot = slot_def("dyn", risk="high", acceptance=[{"id": "criterion", "check": "计数一致"}])
    case = make_case("单步", "#go", {"n": 1})
    reference_calls = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "plan_check":
            return {"findings": [{"id": "criterion", "status": "pass", "reason": "一致"}]}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "dyn", "state_schema": "custom", "plan_hash": payload["plan_hash"],
                "snapshot_fields": {"n": {"kind": "number"}},
            }
        if phase == "tests":
            return {"cases": [copy.deepcopy(case)]}
        if phase == "reference":
            reference_calls.append(payload["observations"].get("recheck"))
            if len(reference_calls) <= missing_rounds:
                return {"contract": "consistent", "program": ""}
            return {"contract": "consistent", "program": "program"}
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "criterion", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def isolated(request, reference=False):
        return [{"n": 1} for _ in request["inputs"]]

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [make_row(c, w) for w in WIDTHS for c in suite]

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    task = pipeline.generate({"stu_id": 1, "instruction": "单步", "context": {}, "on_evidence": evidence})
    if missing_rounds == 1:
        result = asyncio.run(task)
        assert reference_calls == [None, "reference_execution"]
        assert result[0]["verification"]["oracle"]["basis"] == "dynamic_crosscheck"
        assert events[0]["mismatch_audit"]["reference"]["status"] == "verified"
        assert events[0]["mismatch_audit"]["reference"]["basis"] == "dynamic_crosscheck"
    else:
        with pytest.raises(pipeline.OracleConflict):
            asyncio.run(task)
        assert reference_calls == [None, "reference_execution"]
        assert events == []


def test_generate_four_width_same_case_failure_audit(monkeypatch):
    slot = slot_def("s")
    cases = [
        make_case("用例1", "#go1", {"n": 1}),
        make_case("用例2", "#go2", {"n": 2}),
        make_case("用例3", "#go3", {"n": 3}),
    ]
    repairs = []
    suites = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": f"<div>v{len(repairs)}</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "c", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go1"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for case in suite:
                if len(suites) == 1 and case["name"] == "用例2":
                    rows.append(make_row(
                        case, width, ok=False, matched=False,
                        mismatches=[{
                            "index": 1, "key": "n", "expected": "2", "actual": "7",
                            "keys": ["n", "SECRET_STATE_FIELD"],
                        }],
                    ))
                else:
                    rows.append(make_row(case, width))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
    }))
    assert result[0]["slot_id"] == "s"
    assert len(events) == 2
    first, second = events[0], events[1]
    assert first["summary"]["category"] == "snapshot_mismatch"
    assert first["summary"]["width"] == 960 and first["summary"]["case_index"] == 2
    assert set(first["summary"]) == {
        "category", "categories", "width", "case_index", "stop_reason",
        "failed", "runs", "failures", "truncated",
    }
    audit1 = first["mismatch_audit"]
    assert_audit_shape(audit1)
    assert audit1["round"] == 1
    assert audit1["first_failure"]["case_index"] == 2
    assert audit1["first_failure"]["width"] == 960
    assert audit1["first_failure"]["source"] == "model_tests"
    assert audit1["first_failure"]["category"] == "value_mismatch"
    assert {entry["width"] for entry in audit1["failures"]} == set(WIDTHS)
    assert all(entry["case_index"] == 2 for entry in audit1["failures"])
    assert audit1["difference_count"] == 4
    assert audit1["sources"]["model_tests"] == 3
    assert audit1["reference"]["status"] == "not_run"
    assert audit1["reference"]["basis"] == "none"
    assert "SECRET_STATE_FIELD" not in json.dumps(audit1, ensure_ascii=False)

    audit2 = second["mismatch_audit"]
    assert_audit_shape(audit2)
    assert audit2["round"] == 2 and audit2["failed_runs"] == 0
    assert audit2["first_failure"] is None

    issues = repairs[0]
    assert set(issues) == {"first_failure", "other_failures", "cases", "reference_count"}
    assert issues["first_failure"]["case_index"] == 2
    assert issues["first_failure"]["width"] == 960
    assert issues["reference_count"] == 0
    assert issues["cases"] == cases


@pytest.mark.parametrize("kind", ["overflow", "unchanged"])
def test_generate_matched_true_ok_false_is_non_snapshot_failure(monkeypatch, kind):
    slot = slot_def("s")
    cases = [make_case("拒绝", "#go", {"n": 1})]
    repairs = []
    suites = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": f"<div>v{len(repairs)}</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "c", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        if len(suites) > 1:
            return [make_row(case, width) for width in WIDTHS for case in suite]
        rows = []
        for width in WIDTHS:
            for case in suite:
                if kind == "overflow":
                    rows.append(make_row(
                        case, width, ok=False, matched=True,
                        layout={"overflow": True, "text": "合成页面", "obscured": []},
                    ))
                else:
                    rows.append(make_row(
                        case, width, ok=False, matched=True,
                        before="a" * 64, after="a" * 64, intermediate=None,
                    ))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
    }))
    assert result[0]["slot_id"] == "s"
    assert len(events) == 2
    audit1 = events[0]["mismatch_audit"]
    assert_audit_shape(audit1)
    assert audit1["first_failure"]["case_index"] == 1
    assert audit1["first_failure"]["width"] == 960
    assert audit1["first_failure"]["category"] == "non_snapshot_failure"
    assert audit1["first_failure"]["matched"] is True
    assert audit1["difference_count"] == 0
    assert audit1["failed_runs"] == 4
    assert audit1["categories"] == ["non_snapshot_failure"]
    assert events[0]["summary"]["category"] == (
        "layout_overflow" if kind == "overflow" else "interaction_unchanged")
    assert repairs[0]["first_failure"]["case_index"] == 1
    if kind == "unchanged":
        assert repairs[0]["first_failure"]["unchanged_viewport"] is True
        assert "instruction" in repairs[0]["first_failure"]


def test_generate_conflict_after_repair_and_repeated_artifact(monkeypatch):
    slot = slot_def("s")
    cases = [make_case("边界", "#go", {"n": 1})]
    repair_calls = []
    suites = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "repair":
            repair_calls.append(copy.deepcopy(payload["issues"]))
            html = "<div>v0</div>" if len(repair_calls) == 2 else "<div>v1</div>"
            return {
                "html": html, "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for case in suite:
                rows.append(make_row(
                    case, width, ok=False, matched=False,
                    mismatches=[{
                        "index": 1, "key": "n", "expected": "1", "actual": "5",
                        "keys": ["n"],
                    }],
                ))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate({
            "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
        }))
    assert isinstance(caught.value.__cause__, pipeline.RepeatedArtifact)
    assert len(suites) == 2 and len(events) == 2 and len(repair_calls) == 2
    for position, event in enumerate(events, 1):
        audit_record = event["mismatch_audit"]
        assert_audit_shape(audit_record)
        assert audit_record["round"] == position
        assert audit_record["first_failure"]["case_index"] == 1
        assert audit_record["first_failure"]["width"] == 960
        assert audit_record["first_failure"]["category"] == "value_mismatch"
        assert audit_record["difference_count"] == 4
    assert events[0]["mismatch_audit"] != events[1]["mismatch_audit"]


def test_audit_dedicated_reference_same_name_alignment(monkeypatch):
    slot = slot_def("s")
    reference_case = make_case("同名", "#ref", {"n": 10})
    model_case = make_case("同名", "#model", {"n": 20})
    repairs = []
    suites = []

    monkeypatch.setattr(
        pipeline, "reference_cases",
        lambda instruction, product, *, slot=None, multi=False: [copy.deepcopy(reference_case)],
    )

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": [copy.deepcopy(model_case)]}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": f"<div>v{len(repairs)}</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "c", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "ref"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for position, case in enumerate(suite, 1):
                if len(suites) == 1 and position == 2:
                    rows.append(make_row(
                        case, width, ok=False, matched=False,
                        mismatches=[{
                            "index": 1, "key": "n", "expected": "20", "actual": "21",
                            "keys": ["n"],
                        }],
                    ))
                else:
                    rows.append(make_row(case, width))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
    }))
    assert result[0]["slot_id"] == "s"
    assert suites[0] == [reference_case, model_case]
    audit1 = events[0]["mismatch_audit"]
    assert_audit_shape(audit1)
    assert audit1["first_failure"]["case_index"] == 2
    assert audit1["first_failure"]["width"] == 960
    assert audit1["first_failure"]["source"] == "model_tests"
    assert audit1["sources"] == {
        "reference": 1, "model_tests": 1, "historical_regression": 0,
        "supplement": 0, "unknown": 0,
    }
    assert audit1["reference"] == {
        "status": "verified", "basis": "dedicated_reference", "verified_case_count": 1,
    }
    issues = repairs[0]
    assert issues["first_failure"]["case_index"] == 2
    assert issues["first_failure"]["width"] == 960
    assert issues["cases"] == [reference_case, model_case]
    assert issues["reference_count"] == 1


def test_audit_supplement_and_restoration_source(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "恢复后状态一致"}])
    base_case = make_case("单步", "#go", {"n": 1})
    repairs = []
    suites = []
    review_rounds = [
        {
            "verdict": "unknown",
            "checks": [{"id": "c", "status": "unknown", "reason": "缺少恢复证据"}],
        },
        {
            "verdict": "pass",
            "checks": [{"id": "c", "status": "pass", "reason": "恢复后一致"}],
        },
        {
            "verdict": "pass",
            "checks": [{"id": "c", "status": "pass", "reason": "恢复后一致"}],
        },
    ]

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            if "issues" in payload and "missing_checks" in payload["issues"]:
                assert payload["issues"]["missing_checks"][0]["id"] == "c"
                return {"cases": [copy.deepcopy(base_case)]}
            return {"cases": [copy.deepcopy(base_case)]}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": f"<div>v{len(repairs)}</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return review_rounds.pop(0)
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for position, case in enumerate(suite, 1):
                if len(suites) == 2 and position == 2:
                    rows.append(make_row(
                        case, width, ok=False, matched=False,
                        mismatches=[{
                            "index": 1, "key": "n", "expected": "1", "actual": "9",
                            "keys": ["n"],
                        }],
                    ))
                else:
                    rows.append(make_row(case, width))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
    }))
    assert result[0]["slot_id"] == "s"
    assert len(suites) == 3 and len(suites[1]) == 2
    restore = suites[1][1]
    assert restore["restoreAfter"] == 1
    assert restore["steps"][-1]["expected"] == {"n": 1}
    assert restore["expected"] is not restore["steps"][-1]["expected"]
    assert len(events) == 3
    audit2 = events[1]["mismatch_audit"]
    assert_audit_shape(audit2)
    assert audit2["round"] == 2
    assert audit2["first_failure"]["case_index"] == 2
    assert audit2["first_failure"]["width"] == 960
    assert audit2["first_failure"]["source"] == "supplement"
    assert audit2["first_failure"]["category"] == "value_mismatch"
    assert audit2["first_failure"]["restore"] is False
    assert audit2["sources"]["model_tests"] == 1
    assert audit2["sources"]["supplement"] == 1
    assert audit2["reference"]["status"] == "not_run"
    assert result[0]["verification"]["usage"]["supplements"] == 1
    assert result[0]["verification"]["usage"]["repairs"] == 1
    assert result[0]["verification"]["oracle"]["case_count"] == 2

    changed = {"name": "类型", "steps": [{"action": "click", "selector": "#go"}],
               "expected": {"done": False}}
    assert pipeline.restoration_probe(
        [changed], {"done": 0}, [{"id": "c", "reason": "缺少恢复"}],
        [{"id": "c", "check": "恢复后状态一致"}],
    )


@pytest.mark.parametrize("variant", ["duplicate", "different_field", "checkpoint", "conflict", "base_conflict"])
def test_supplement_same_path_checks_all_assertions(monkeypatch, variant):
    slot = slot_def("s")
    base_case = make_case("基础", "#one", {"n": 1})
    extra_case = make_case("补测", "#one", {"n": 2}, steps=[
        {"action": "click", "selector": "#one"},
        {"action": "click", "selector": "#two"},
    ])
    suites = []
    review_rounds = [
        {"verdict": "unknown", "checks": [{"id": "c", "status": "unknown", "reason": "缺少证据"}]},
        {"verdict": "pass", "checks": [{"id": "c", "status": "pass", "reason": "已实测"}]},
    ]

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            if "issues" in payload and "missing_checks" in payload["issues"]:
                other = copy.deepcopy(extra_case)
                other["name"] = "改名"
                if variant == "different_field":
                    other["expected"] = {"done": True}
                elif variant == "checkpoint":
                    other["steps"][0]["expected"] = {"done": False}
                elif variant == "conflict":
                    other["expected"] = {"n": 3}
                elif variant == "base_conflict":
                    other = dict(base_case, expected={"n": True})
                return {"cases": [copy.deepcopy(extra_case), other]}
            return {"cases": [copy.deepcopy(base_case)]}
        if phase == "review":
            return review_rounds.pop(0)
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "one"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        return [make_row(case, width) for width in WIDTHS for case in suite]

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    task = pipeline.generate({"stu_id": 1, "instruction": "操作", "context": {}})
    if variant in ("conflict", "base_conflict"):
        with pytest.raises(oracle.OracleConflict):
            asyncio.run(task)
        assert len(suites) == 1
        return
    result = asyncio.run(task)
    count = 2 if variant == "duplicate" else 3
    assert len(suites) == 2
    assert len(suites[0]) == 1 and len(suites[1]) == count
    assert result[0]["verification"]["oracle"]["case_count"] == count
    assert result[0]["verification"]["usage"]["supplements"] == 1


def test_multislot_concurrent_audits_are_isolated(monkeypatch):
    slots = [slot_def("a"), slot_def("b")]
    ref_case = make_case("乙参考", "#b_ref", {"n": 2})
    case_map = {
        "a": [make_case("甲", "#a", {"n": 1})],
        "b": [make_case("乙", "#b_model", {"n": 2})],
    }

    def fake_reference_cases(instruction, product, *, slot=None, multi=False):
        return [copy.deepcopy(ref_case)] if slot and slot["id"] == "b" else []

    monkeypatch.setattr(pipeline, "reference_cases", fake_reference_cases)
    repair_count = {"a": 0}
    suites = {"a": [], "b": []}

    def handler(phase, payload):
        slot_id = (payload.get("slot") or {}).get("id")
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": slots}}
        if phase == "compose":
            return {
                "html": f"<div>{slot_id}</div>", "runtime_version": "2", "title": slot_id,
                "slot_id": slot_id, "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(case_map[slot_id])}
        if phase == "repair":
            repair_count[slot_id] = repair_count.get(slot_id, 0) + 1
            return {
                "html": f"<div>{slot_id}-v{repair_count[slot_id]}</div>",
                "runtime_version": "2", "title": slot_id, "slot_id": slot_id,
                "state_schema": "custom", "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "c", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def browser(html, suite):
        await asyncio.sleep(0)
        if suite is None:
            return {"controls": [{"id": "a"}], "initial": {"n": 0}}
        slot_id = "b" if html.startswith("<div>b") else "a"
        suites[slot_id].append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for position, case in enumerate(suite, 1):
                fail = slot_id == "a" and len(suites["a"]) == 1 and position == 1
                if fail:
                    rows.append(make_row(
                        case, width, ok=False, matched=False,
                        mismatches=[{
                            "index": 1, "key": "n", "expected": "1", "actual": "4",
                            "keys": ["n"],
                        }],
                    ))
                else:
                    rows.append(make_row(case, width))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "并发实验", "context": {}, "on_evidence": evidence,
    }))
    assert all(item.get("status", "ready") == "ready" for item in result)
    by_slot = {"a": [], "b": []}
    for slot_id, report in events:
        by_slot[slot_id].append(report["mismatch_audit"])
    assert len(by_slot["a"]) == 2 and len(by_slot["b"]) == 1
    assert by_slot["a"][0]["round"] == 1 and by_slot["a"][1]["round"] == 2
    assert by_slot["a"][0]["first_failure"]["case_index"] == 1
    assert by_slot["a"][0]["reference"]["status"] == "not_run"
    assert by_slot["a"][1]["failed_runs"] == 0
    assert by_slot["b"][0]["first_failure"] is None
    assert by_slot["b"][0]["reference"] == {
        "status": "verified", "basis": "dedicated_reference", "verified_case_count": 1,
    }
    assert by_slot["b"][0]["sources"]["reference"] == 1
    assert by_slot["b"][0]["sources"]["model_tests"] == 1
    assert by_slot["b"][0]["round"] == 1


def test_repair_cannot_change_frozen_state_contract(monkeypatch):
    slot = slot_def("s")
    cases = [make_case("边界", "#go", {"n": 1})]
    suites = []
    repairs = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
                "snapshot_fields": {"n": {"kind": "number"}},
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": "<div>v1</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "s", "state_schema": "custom", "plan_hash": payload["plan_hash"],
                "snapshot_fields": {"n": {"kind": "number", "meaning": "被修改"}},
            }
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for case in suite:
                rows.append(make_row(
                    case, width, ok=False, matched=False,
                    mismatches=[{
                        "index": 1, "key": "n", "expected": "1", "actual": "3",
                        "keys": ["n"],
                    }],
                ))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate({
            "stu_id": 1, "instruction": "演示操作", "context": {}, "on_evidence": evidence,
        }))
    assert "状态表示契约" in str(caught.value.__cause__)
    assert len(suites) == 1 and len(events) == 1
    assert repairs[0]["cases"] == cases


def test_audit_bounds_unknown_sources_and_historical_mapping():
    case = make_case("SECRET_CASE", "#SECRET_SELECTOR", {"SECRET_FIELD": "SECRET_VALUE"})
    rows = []
    for _ in range(600):
        rows.append(make_row(
            case, 960, ok=False, matched=False,
            mismatches=[{
                "index": 1, "key": "SECRET_FIELD", "expected": "1", "actual": "2",
                "keys": ["SECRET_FIELD"],
            }],
        ))
    record = audit.build_round_audit(
        {"cases": [case], "runs": rows}, cases=[case], origins=["unknown"], round_number=999,
    )
    assert_audit_shape(record)
    assert record["truncated"] is True
    assert record["round"] == audit.MAX_ROUND
    assert record["run_count"] == audit.MAX_RUNS
    assert record["failed_runs"] == audit.MAX_RUNS
    assert record["difference_count"] == audit.MAX_DIFFERENCES
    assert record["failure_count"] == audit.MAX_FAILURES
    assert record["failures"][0]["count"] == audit.MAX_FAILURES
    assert record["sources"]["unknown"] == 1
    assert record["reference"] == {
        "status": "unknown", "basis": "unknown", "verified_case_count": 0,
    }
    encoded = json.dumps(record, ensure_ascii=False)
    for secret in ("SECRET_CASE", "SECRET_SELECTOR", "SECRET_FIELD", "SECRET_VALUE"):
        assert secret not in encoded

    invalid = make_case("坏用例", "#x", {"n": 1})
    invalid["steps"] = [{"action": "click", "selector": 123}]
    record2 = audit.build_round_audit(
        {"cases": [invalid], "runs": [make_row(case, 390, ok=False, matched=False, mismatches=[{"index": 1}])]},
        cases=[invalid], origins=["model_tests"], model=[case],
        reference_status="verified", reference_basis="dedicated_reference",
    )
    assert_audit_shape(record2)
    assert record2["sources"]["unknown"] == 1
    assert record2["first_failure"]["case_index"] == 1
    assert record2["first_failure"]["category"] == "unknown"
    assert record2["first_failure"]["restore"] is False

    historical = make_case("历史", "#h", {"n": 9})
    signature_case = copy.deepcopy(historical)
    assert audit.attribute_case_sources(
        [signature_case], reference=[], model=[], historical=[historical], supplement=[],
    ) == ["historical_regression"]
    assert audit.attribute_case_sources(
        [signature_case], reference=[historical], model=[], historical=[], supplement=[],
    ) == ["reference"]
    assert audit.attribute_case_sources(
        [signature_case], reference=[], model=[historical], historical=[], supplement=[historical],
    ) == ["unknown"]
    assert audit.attribute_case_sources(
        [signature_case], reference=[], model=[], historical=None, supplement=[], origins=["historical_regression"],
    ) == ["unknown"]
    assert audit.attribute_case_sources(
        [signature_case], reference=[], model=[], historical=[historical], supplement=[],
        origins=["historical_regression"],
    ) == ["historical_regression"]
    clashes = [
        {"index": 1, "error": "SECRET_ERROR"},
        {"index": 1, "key": "SECRET_FIELD", "expected": "1", "actual": "2"},
    ]
    row = make_row(case, 390, ok=False, matched=True, mismatches=clashes,
                   layout={"overflow": True, "text": "合成页面", "obscured": []})
    record3 = audit.build_round_audit({"cases": [case], "runs": [row]}, cases=[case],
                                      origins=["model_tests"], model=[case])
    assert_audit_shape(record3)
    assert "non_snapshot_failure" in record3["categories"]
    assert "value_mismatch" in record3["categories"]
    assert "SECRET_ERROR" not in json.dumps(record3, ensure_ascii=False)


def test_recount_rejects_missing_or_conflicting_counter_program():
    step = {"action": "click", "selector": "#go"}
    inputs = [{"initial": {"count": 0}, "steps": [step, step], "keys": ["count"]}]
    cases = [make_case("累计", "#go", {"count": 1}, steps=[step, step])]
    fields = {"count": {"kind": "number", "cumulative": True}}

    def run(ledger):
        async def request_ledger(item):
            return ledger

        return asyncio.run(pipeline.recount_candidate(
            "reference-program", inputs, cases, [{"count": 2}], fields, request_ledger))

    with pytest.raises(pipeline.ReferenceConflict) as error:
        run({"additive": True, "rule": "每次加一", "program": "reference-program"})
    assert error.value.category == "reference_value"
    with pytest.raises(pipeline.ReferenceConflict):
        run({"additive": True, "rule": "每次加一", "program": "   reference-program  "})
    with pytest.raises(pipeline.ReferenceConflict):
        run({"additive": True, "rule": "每次加一", "program": ""})
    with pytest.raises(pipeline.ReferenceConflict):
        run({"additive": True, "rule": "", "program": "counter"})
    with pytest.raises(pipeline.ReferenceConflict):
        run(None)


def test_generate_dynamic_reference_audit_status(monkeypatch):
    slot = slot_def("dyn", risk="high", acceptance=[{"id": "criterion", "check": "计数一致"}])
    cases = [make_case("两步", "#go", {"n": 2}, steps=[
        {"action": "click", "selector": "#go"},
        {"action": "click", "selector": "#go"},
    ])]
    suites = []
    repairs = []

    def handler(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "plan_check":
            return {"findings": [{"id": "criterion", "status": "pass", "reason": "一致"}]}
        if phase == "compose":
            return {
                "html": "<div>v0</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "dyn", "state_schema": "custom", "plan_hash": payload["plan_hash"],
                "snapshot_fields": {"n": {"kind": "number"}},
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "reference":
            return {"contract": "consistent", "program": "program", "value_sensitive": False}
        if phase == "repair":
            repairs.append(copy.deepcopy(payload["issues"]))
            return {
                "html": f"<div>v{len(repairs)}</div>", "runtime_version": "2", "title": "实验",
                "slot_id": "dyn", "state_schema": "custom", "plan_hash": payload["plan_hash"],
                "snapshot_fields": {"n": {"kind": "number"}},
            }
        if phase == "review":
            return {"verdict": "pass", "checks": [{"id": "criterion", "status": "pass", "reason": "一致"}]}
        raise AssertionError(phase)

    async def isolated(request, reference=False):
        return [{"n": len(item["steps"])} for item in request["inputs"]]

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        rows = []
        for width in WIDTHS:
            for case in suite:
                if len(suites) == 1:
                    rows.append(make_row(
                        case, width, ok=False, matched=False,
                        mismatches=[{
                            "index": 2, "key": "n", "expected": "2", "actual": "1",
                            "keys": ["n"],
                        }],
                    ))
                else:
                    rows.append(make_row(case, width))
        return pipeline.browser_rows(rows, suite, False)

    install_model(monkeypatch, handler)
    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate({
        "stu_id": 1, "instruction": "单步", "context": {}, "on_evidence": evidence,
    }))
    assert result[0]["slot_id"] == "dyn"
    audit1 = events[0]["mismatch_audit"]
    assert_audit_shape(audit1)
    assert audit1["first_failure"]["case_index"] == 1
    assert audit1["first_failure"]["source"] == "model_tests"
    assert audit1["reference"] == {
        "status": "verified", "basis": "dynamic_crosscheck", "verified_case_count": 1,
    }
    assert audit1["sources"]["model_tests"] == 1
