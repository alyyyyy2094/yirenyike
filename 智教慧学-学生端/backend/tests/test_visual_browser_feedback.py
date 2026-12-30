import asyncio
import copy
import json

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_diagnosis import (
    RUN_FAILURE_CATEGORIES,
    failure_summary,
    run_failure_categories,
)


WIDTHS = (960, 360, 390, 768)
SUMMARY_KEYS = {
    "category",
    "categories",
    "width",
    "case_index",
    "stop_reason",
    "failed",
    "runs",
    "failures",
    "truncated",
}
FAILURE_KEYS = {"category", "width", "case_index"}


def slot_def(slot_id, **extra):
    slot = {
        "id": slot_id,
        "delivery": "canvas",
        "required_actions": [],
        "state_schema": "custom",
        "acceptance": [{"id": "c", "check": "一致"}],
    }
    slot.update(extra)
    return slot


def make_cases(count=4, *, name_secret=False):
    return [
        {
            "name": f"SECRET_CASE_{i}" if name_secret else f"用例{i}",
            "steps": [{"action": "click", "selector": f"#go{i}"}],
            "expected": {"n": i, "预期": "SECRET_EXPECTED"},
        }
        for i in range(1, count + 1)
    ]


def browser_row(case, width, **overrides):
    layout = {
        "overflow": False,
        "text": "SECRET_DOM_TEXT 学生私有正文",
        "arrows": 0,
        "labels": ["SECRET_LABEL"],
        "obscured": [],
        "clipped": [],
        "shapes": 1,
    }
    layout.update(overrides.pop("layout", {}))
    row = {
        "name": case["name"],
        "width": width,
        "ok": False,
        "layout": layout,
        "before": "a" * 64,
        "intermediate": None,
        "after": "b" * 64,
        "matched": True,
        "mismatches": [],
        "domChanged": False,
        "stateChanged": False,
        "trace": [{"visibleText": "SECRET_TRACE", "snapshot": "SECRET_SNAPSHOT"}],
    }
    row.update(overrides)
    return row


def rows_for(cases, factory):
    rows = []
    for width in WIDTHS:
        for index, case in enumerate(cases):
            rows.append(factory(case, width, index))
    return rows


def assert_summary_safe(summary, forbidden=()):
    assert set(summary) == SUMMARY_KEYS
    assert type(summary["category"]) is str or summary["category"] is None
    assert type(summary["categories"]) is list
    assert all(type(value) is str for value in summary["categories"])
    assert type(summary["width"]) is int or summary["width"] is None
    assert type(summary["case_index"]) is int or summary["case_index"] is None
    assert type(summary["stop_reason"]) is str or summary["stop_reason"] is None
    assert type(summary["failed"]) is int
    assert type(summary["runs"]) is int
    assert type(summary["truncated"]) is bool
    assert type(summary["failures"]) is list
    for entry in summary["failures"]:
        assert set(entry) == FAILURE_KEYS
        assert entry["category"] in RUN_FAILURE_CATEGORIES
        assert type(entry["width"]) is int or entry["width"] is None
        assert type(entry["case_index"]) is int or entry["case_index"] is None
    encoded = json.dumps(summary, ensure_ascii=False)
    for secret in forbidden:
        assert secret not in encoded


def assert_ledger(model, recorder, initial, repairs_added=0, final_usage=None):
    calls = model.calls
    expected = {
        "calls": initial.get("calls", 0) + len(calls),
        "tokens": initial.get("tokens", 0),
        "repairs": initial.get("repairs", 0) + repairs_added,
        "prompt_tokens": initial.get("prompt_tokens", 0),
        "completion_tokens": initial.get("completion_tokens", 0),
        "unknown_calls": initial.get("unknown_calls", 0),
    }
    for record in calls:
        phase = record["phase"]
        expected[f"{phase}_calls"] = expected.get(f"{phase}_calls", 0) + 1
        cost = record.get("cost") if isinstance(record.get("cost"), dict) else {}
        known = {}
        for key in ("prompt_tokens", "completion_tokens"):
            value = cost.get(key)
            if type(value) is int and value >= 0:
                known[key] = value
            value = known.get(key, 0)
            expected[key] += value
            expected[f"{phase}_{key}"] = expected.get(f"{phase}_{key}", 0) + value
        if len(known) < 2 or not sum(known.values()):
            expected["unknown_calls"] += 1
            expected[f"{phase}_unknown_calls"] = expected.get(f"{phase}_unknown_calls", 0) + 1
        expected["tokens"] += sum(known.values())
    events = recorder.events
    assert len(events) == len(calls) * 2
    deltas = [delta for _, delta in events]
    assert deltas.count(1) == len(calls)
    assert deltas.count(-1) == len(calls)
    assert sum(deltas) == 0
    final = events[-1][0]
    for key, value in expected.items():
        assert final.get(key, 0) == value, key
    if final_usage is not None:
        assert final_usage == final
    return expected, final


class UsageRecorder:
    def __init__(self):
        self.events = []

    async def __call__(self, usage, delta):
        self.events.append((copy.deepcopy(usage), delta))


class FakeModel:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, *, student, timeout, max_bytes, label):
            phase = path.rsplit("/", 1)[-1]
            record = {
                "phase": phase,
                "payload": payload,
                "slot_id": (payload.get("slot") or {}).get("id"),
                "cost": None,
            }
            self.calls.append(record)
            result = self.handler(phase, payload)
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, dict):
                record["cost"] = copy.deepcopy(result.get("usage"))
            return result

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


def payload_for(recorder=None, usage=None, **extra):
    data = {"stu_id": 1, "instruction": "演示操作", "context": {}}
    if recorder is not None:
        data["record_usage"] = recorder
    if usage is not None:
        data["usage"] = dict(usage)
    data.update(extra)
    return data


def test_real_shape_matched_but_ok_false_classifies_and_sanitizes():
    cases = make_cases(4, name_secret=True)
    rows = rows_for(
        cases,
        lambda case, width, index: browser_row(
            case,
            width,
            ok=False,
            matched=True,
            before="a" * 64,
            after="a" * 64 if index == 2 else "b" * 64,
            layout={
                "overflow": index == 0,
                "obscured": ["SECRET_CONTROL"] if index == 1 else [],
                "clipped": ["SECRET_CLIP"] if index == 0 else [],
            },
            mismatches=[],
        ),
    )
    validated = pipeline.browser_rows(rows, cases, False)
    assert all(not row["ok"] and row["matched"] for row in validated)
    assert all(row["unchanged_viewport"] is (position % 4 == 2) for position, row in enumerate(validated))
    summary = failure_summary(validated, cases)
    assert_summary_safe(
        summary,
        forbidden=(
            "SECRET_DOM_TEXT",
            "SECRET_LABEL",
            "SECRET_TRACE",
            "SECRET_SNAPSHOT",
            "SECRET_CONTROL",
            "SECRET_CLIP",
            "SECRET_CASE_",
            "SECRET_EXPECTED",
        ),
    )
    assert summary["runs"] == 16 and summary["failed"] == 16
    assert summary["category"] == "layout_overflow"
    assert summary["width"] == 960 and summary["case_index"] == 1
    assert set(summary["categories"]) == {
        "layout_overflow",
        "layout_obscured",
        "interaction_unchanged",
        "invalid_report",
    }
    by_case = {(entry["width"], entry["case_index"]): entry["category"] for entry in summary["failures"]}
    assert by_case[(960, 2)] == "layout_obscured"
    assert by_case[(960, 3)] == "interaction_unchanged"
    assert by_case[(960, 4)] == "invalid_report"
    assert all(entry["width"] in WIDTHS for entry in summary["failures"])
    assert all(1 <= entry["case_index"] <= 4 for entry in summary["failures"])
    assert summary["stop_reason"] is None


def test_real_shape_mismatch_action_and_invalid_report_categories():
    cases = make_cases(1, name_secret=True)
    rows = [
        browser_row(
            cases[0],
            960,
            matched=False,
            mismatches=[
                {
                    "index": 1,
                    "key": "SECRET_KEY",
                    "expected": "SECRET_EXPECTED_VALUE",
                    "actual": "SECRET_ACTUAL",
                    "keys": ["SECRET_KEY"],
                }
            ],
        ),
        browser_row(
            cases[0],
            360,
            matched=False,
            mismatches=[{"index": 1, "error": "快照缺失或不符合宿主协议"}],
        ),
        browser_row(
            cases[0],
            390,
            matched=False,
            mismatches=[{"index": 1, "error": "交互缺少真实变化"}],
        ),
        browser_row(
            cases[0],
            768,
            matched=False,
            mismatches=[{"index": 1, "error": "控件被遮挡"}],
        ),
        browser_row(
            cases[0],
            960,
            matched=False,
            mismatches=[{"index": 2, "error": "控件不可用"}],
        ),
        browser_row(
            cases[0],
            360,
            matched=False,
            mismatches=["SECRET_RAW_MISMATCH"],
        ),
    ]
    summary = failure_summary(rows, cases)
    assert_summary_safe(
        summary,
        forbidden=(
            "SECRET_DOM_TEXT",
            "SECRET_LABEL",
            "SECRET_TRACE",
            "SECRET_SNAPSHOT",
            "SECRET_CASE_",
            "SECRET_KEY",
            "SECRET_EXPECTED_VALUE",
            "SECRET_ACTUAL",
            "SECRET_RAW_MISMATCH",
        ),
    )
    assert summary["category"] == "snapshot_mismatch"
    assert set(summary["categories"]) == {
        "snapshot_mismatch",
        "interaction_unchanged",
        "layout_obscured",
        "interaction_failed",
        "invalid_report",
    }
    assert run_failure_categories(rows[3]) == ["layout_obscured"]
    assert run_failure_categories(rows[4]) == ["interaction_failed"]
    assert run_failure_categories(rows[5]) == ["invalid_report"]


def test_repair_feedback_is_minimal_and_does_not_mutate_rows():
    cases = [{"name": "边界", "steps": [{"action": "click", "selector": "#go"}], "expected": {"n": 1}}]
    row = browser_row(
        cases[0],
        390,
        matched=False,
        layout={"overflow": True, "obscured": ["btn-x"], "clipped": ["box-y"]},
        mismatches=[
            {
                "index": index,
                "key": f"k{index}",
                "expected": "SECRET_EXPECTED_VALUE",
                "actual": "SECRET_ACTUAL_VALUE",
                "keys": ["SECRET_KEY", "other"],
            }
            for index in range(1, 6)
        ],
    )
    original = copy.deepcopy(row)
    feedback = pipeline.repair_feedback([row], cases, 2)
    assert row == original
    report = feedback["first_failure"]
    assert set(feedback) == {"first_failure", "other_failures", "cases", "reference_count"}
    assert "trace" not in report
    for key in ("before", "after", "intermediate", "domChanged", "stateChanged"):
        assert key not in report
    assert "instruction" not in report
    assert report["width"] == 390
    assert report["case_index"] == 1
    assert report["matched"] is False
    assert report["mismatch_count"] == 5
    assert len(report["mismatches"]) == 3
    assert all("keys" not in diff for diff in report["mismatches"])
    assert report["layout"] == {"overflow": True, "obscured": ["btn-x"], "clipped": ["box-y"]}
    assert set(report["categories"]) == {"layout_overflow", "layout_obscured", "snapshot_mismatch"}
    encoded = json.dumps(feedback, ensure_ascii=False)
    assert "SECRET_DOM_TEXT" not in encoded
    assert "SECRET_LABEL" not in encoded
    assert "SECRET_TRACE" not in encoded
    assert "SECRET_SNAPSHOT" not in encoded
    assert "SECRET_KEY" not in encoded
    assert "SECRET_EXPECTED_VALUE" in encoded and "SECRET_ACTUAL_VALUE" in encoded
    assert feedback["cases"] == cases and feedback["reference_count"] == 2

    unchanged = dict(row, unchanged_viewport=True, mismatches=[], layout={})
    instruction = pipeline.repair_feedback([unchanged], cases, 2)["first_failure"]
    assert "instruction" in instruction
    assert instruction["unchanged_viewport"] is True
    assert instruction["categories"] == ["interaction_unchanged"]


def test_repair_feedback_marks_restore_probe_case_without_changing_cases():
    restore_case = {
        "name": "重建沙箱并恢复终态",
        "restoreAfter": 1,
        "steps": [{"action": "click", "selector": "#enqueue", "expected": {"queue": [17]}}],
        "expected": {"queue": [17], "size": 1},
    }
    plain_case = copy.deepcopy(restore_case)
    plain_case.pop("restoreAfter")
    plain_case["name"] = "普通用例"
    cases = [plain_case, restore_case]
    rows = [
        browser_row(cases[1], 960, matched=False, mismatches=[
            {"index": 1, "key": "queue", "expected": "[17]", "actual": "[18]"},
        ]),
        browser_row(cases[1], 360, matched=False, mismatches=[
            {"index": 1, "key": "queue", "expected": "[17]", "actual": "[18]"},
        ]),
    ]
    original = copy.deepcopy(rows)
    feedback = pipeline.repair_feedback(rows, cases, 0)
    assert rows == original
    assert cases == [plain_case, restore_case]
    assert feedback["cases"] == cases
    assert feedback["first_failure"]["case_index"] == 2
    assert feedback["first_failure"]["restore_after"] == 1
    assert feedback["other_failures"][0]["restore_after"] == 1

    plain_rows = [browser_row(plain_case, 960, matched=False, mismatches=[
        {"index": 1, "key": "queue", "expected": "[17]", "actual": "[18]"},
    ])]
    plain_feedback = pipeline.repair_feedback(plain_rows, [plain_case], 0)
    assert "restore_after" not in plain_feedback["first_failure"]


def install_simple_model(handler):
    async def post(self, path, payload, **kwargs):
        return handler(path.rsplit("/", 1)[-1], payload)

    return post


def base_handler(slot, cases, *, product_title="实验", failures=None, reviews=None):
    repairs = []

    def handle(phase, payload):
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose" or phase == "repair":
            if phase == "repair":
                repairs.append(payload.get("issues"))
            return {
                "html": f"<div>{product_title}{len(repairs)}</div>",
                "runtime_version": "2",
                "title": product_title,
                "slot_id": slot["id"],
                "state_schema": slot["state_schema"],
                "plan_hash": payload["plan_hash"],
                "usage": {"prompt_tokens": 5, "completion_tokens": 1},
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases), "usage": {"prompt_tokens": 4, "completion_tokens": 1}}
        if phase == "review":
            if reviews is not None and reviews:
                return reviews.pop(0)
            return {
                "verdict": "pass",
                "checks": [{"id": item["id"], "status": "pass", "reason": "已实测"} for item in slot["acceptance"]],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            }
        raise AssertionError(f"未预期阶段 {phase}")

    return handle, repairs


def test_terminal_repeat_limit_writes_last_evidence_once(monkeypatch):
    slot = slot_def(
        "s",
        risk="high",
        acceptance=[{"id": "c", "check": "布局一致"}],
    )
    cases = make_cases(4, name_secret=True)
    repairs, suites, events = [], [], []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "plan_check":
            return {"findings": [{"id": "c", "status": "pass", "reason": "独立复核一致"}]}
        if phase == "compose":
            return {
                "html": "<div>v0</div>",
                "runtime_version": "2",
                "title": "实验",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases)}
        if phase == "reference":
            return {"contract": "consistent", "program": "reference-program"}
        if phase == "repair":
            repairs.append(payload.get("issues"))
            return {
                "html": f"<div>v{len(repairs)}</div>",
                "runtime_version": "2",
                "title": "实验",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
            }
        raise AssertionError(phase)

    async def isolated(request, reference=False):
        assert reference is True and request["program"] == "reference-program"
        rows = []
        for item in request["inputs"]:
            selector = item["steps"][0]["selector"]
            number = int(selector.replace("#go", ""))
            rows.append({"n": number, "预期": "SECRET_EXPECTED"})
        return rows

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        return [
            browser_row(
                case,
                width,
                ok=False,
                matched=True,
                before="a" * 64,
                after="a" * 64,
                layout={"overflow": True, "obscured": [], "clipped": ["SECRET_CLIP"]},
            )
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert len(repairs) == 2
    assert len(suites) == 3
    assert suites[0] == suites[1] == suites[2]
    assert len(events) == 3
    for slot_id, report in events:
        assert slot_id == "s"
        assert {"cases", "runs", "summary"} <= set(report)
        assert report["cases"] == suites[0]
        assert len(report["runs"]) == 16
        assert_summary_safe(
            report["summary"],
            forbidden=(
                "SECRET_DOM_TEXT",
                "SECRET_LABEL",
                "SECRET_TRACE",
                "SECRET_SNAPSHOT",
                "SECRET_CLIP",
                "SECRET_CASE_",
                "SECRET_EXPECTED",
            ),
        )
        assert report["summary"]["category"] == "layout_overflow"
        assert report["summary"]["width"] == 960
        assert report["summary"]["case_index"] == 1
    assert [slot_report["summary"]["stop_reason"] for _, slot_report in events] == [
        None,
        None,
        "repeat_limit_reached",
    ]
    assert set(events[-1][1]["summary"]["categories"]) == {
        "layout_overflow",
        "repeat_limit_reached",
    }
    for issues in repairs:
        encoded = json.dumps(issues, ensure_ascii=False)
        assert "SECRET_DOM_TEXT" not in encoded
        assert "SECRET_TRACE" not in encoded
        assert "SECRET_LABEL" not in encoded
        assert issues["first_failure"]["categories"] == ["layout_overflow"]
        assert issues["first_failure"]["width"] == 960
        assert issues["first_failure"]["case_index"] == 1


def test_terminal_invalid_report_and_browser_unavailable_record_evidence(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    cases = make_cases(2, name_secret=True)
    handler, _ = base_handler(slot, cases)
    FakeModel(handler).install(monkeypatch)
    events = []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [
            browser_row(case, width, ok=False, matched=True, layout={})
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.EvidenceIncomplete, match="run_failure_without_detail"):
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert len(events) == 1
    report = events[0][1]
    assert {"cases", "runs", "summary"} <= set(report)
    assert len(report["runs"]) == 8 and len(report["cases"]) == 2
    assert_summary_safe(
        report["summary"],
        forbidden=("SECRET_DOM_TEXT", "SECRET_CASE_", "SECRET_EXPECTED", "SECRET_TRACE"),
    )
    assert report["summary"]["category"] == "invalid_report"
    assert report["summary"]["stop_reason"] == "run_failure_without_detail"
    assert report["summary"]["width"] == 960
    assert report["summary"]["case_index"] == 1

    events.clear()

    async def unavailable(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        raise pipeline.VerificationUnavailable("浏览器报告格式错误")

    monkeypatch.setattr(pipeline, "inspect_browser", unavailable)
    with pytest.raises(pipeline.VerificationUnavailable):
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert len(events) == 1
    report = events[0][1]
    assert report["error"] == "浏览器报告格式错误"
    assert report["cases"] == cases
    assert_summary_safe(report["summary"])
    assert report["summary"]["category"] == "invalid_report"
    assert report["summary"]["stop_reason"] == "verification_unavailable"
    assert report["summary"]["runs"] == 0 and report["summary"]["failed"] == 0


def test_terminal_budget_stops_record_evidence_with_distinct_categories(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    cases = make_cases(1)
    reviews = [{
        "verdict": "fail",
        "checks": [{"id": "c", "status": "fail", "reason": "核对失败"}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1},
    }]
    handler, _ = base_handler(slot, cases, reviews=reviews)
    model = FakeModel(handler).install(monkeypatch)
    events = []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append(report)

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(
            usage={"calls": 0, "tokens": 0, "repairs": 2}, on_evidence=evidence)))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests", "review"]
    assert len(events) == 1
    assert {"cases", "runs", "review", "summary"} <= set(events[0])
    assert events[0]["review"]["verdict"] == "fail"
    assert_summary_safe(events[0]["summary"])
    assert events[0]["summary"]["category"] == "budget_insufficient"
    assert events[0]["summary"]["stop_reason"] == "budget_insufficient"
    assert events[0]["summary"]["failed"] == 0
    assert "cases" in events[0] and len(events[0]["runs"]) == 4

    events.clear()
    model.calls.clear()

    async def failing(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [
            browser_row(case, width, ok=False, matched=True, layout={"overflow": True}, after="a" * 64)
            for width in WIDTHS
            for case in suite
        ]

    monkeypatch.setattr(pipeline, "inspect_browser", failing)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(
            usage={"calls": 0, "tokens": 0, "repairs": 2}, on_evidence=evidence)))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests"]
    assert len(events) == 1
    summary = events[0]["summary"]
    assert_summary_safe(summary)
    assert summary["category"] == "layout_overflow"
    assert summary["stop_reason"] == "budget_insufficient"
    assert set(summary["categories"]) == {"layout_overflow", "budget_insufficient"}
    assert summary["width"] == 960 and summary["case_index"] == 1


@pytest.mark.parametrize("phase", ["discovery", "browser", "review"])
def test_discovery_and_terminal_exceptions_are_recorded_once(monkeypatch, phase):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    handler, _ = base_handler(slot, make_cases(1))
    discoveries, events = [], []

    def model(step, payload):
        if step == "review":
            raise pipeline.BudgetExceeded("SECRET")
        return handler(step, payload)

    async def browser(html, suite):
        if suite is None:
            if phase == "discovery":
                raise pipeline.VerificationUnavailable("SECRET")
            return {"controls": [{"id": "SECRET"}], "initial": {"n": 0}}
        if phase == "browser":
            raise RuntimeError("SECRET")
        return [browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
                for width in WIDTHS for case in suite]

    async def discovery(slot_id, report):
        discoveries.append(report)

    async def evidence(slot_id, report):
        events.append(report)

    FakeModel(model).install(monkeypatch)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises((ValueError, pipeline.VerificationUnavailable)):
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence, on_discovery=discovery)))
    assert discoveries == [{"status": "verification_unavailable" if phase == "discovery" else "ready"}]
    if phase == "discovery":
        assert not events
        return
    assert len(events) == 1
    summary = events[0]["summary"]
    assert summary["stop_reason"] == ("browser_error" if phase == "browser" else "budget_insufficient")
    assert summary["category"] == ("invalid_report" if phase == "browser" else "budget_insufficient")
    assert "SECRET" not in json.dumps(summary)


@pytest.mark.parametrize("replacement", ["@playTrace:other", "@playTrace:read"])
def test_entry_repair_cannot_chain_into_another_entry_failure(monkeypatch, replacement):
    handler, repairs = base_handler(slot_def("s"), make_cases(1))
    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    def respond(phase, payload):
        response = handler(phase, payload)
        if phase in ("compose", "repair"):
            header = "@playTrace:bad" if phase == "compose" else replacement
            response["html"] = header + "\n<button id='next'>继续</button>"
        return response

    async def browser(html, suite):
        assert replacement == "@playTrace:read" and "function playTrace(" in html and suite is None
        return {"error": "初始化失败", "controls": [], "initial": None}

    model = FakeModel(respond).install(monkeypatch)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    request = payload_for(mode="explicit", source={"kind": "workspace", "id": "synthetic"})
    with pytest.raises(pipeline.EvidenceIncomplete, match="入口修复后"):
        asyncio.run(pipeline.generate(request))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "repair"]
    assert len(repairs) == 1 and repairs[0]["error"] == "未知统一轨迹模式"


def test_missing_initial_uses_full_rewrite_fallback_and_recovers(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    cases = make_cases(1)
    handler, repairs = base_handler(slot, cases)
    model = FakeModel(handler).install(monkeypatch)
    discoveries, seen_html = [], []

    async def browser(html, suite):
        if suite is None:
            seen_html.append(html)
            if len(seen_html) == 1:
                return {"error": "初始化失败", "controls": [], "initial": None}
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
                for width in WIDTHS for case in suite]

    async def discovery(slot_id, report):
        discoveries.append(report["status"])

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    result = asyncio.run(pipeline.generate(payload_for(on_discovery=discovery)))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "repair", "tests", "review"]
    assert discoveries == ["missing_initial", "ready"]
    assert len(seen_html) == 2 and seen_html[0] != seen_html[1]
    assert len(repairs) == 1 and isinstance(repairs[0], list) and len(repairs[0]) == 2
    assert "初始化缺失兜底" in repairs[0][0]
    assert repairs[0][1]["error"].startswith("请检查初始化异常")
    assert result[0]["verification"]["usage"]["repairs"] == 1


def test_missing_initial_full_rewrite_stops_after_failed_fallback(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    cases = make_cases(1)
    handler, repairs = base_handler(slot, cases)
    model = FakeModel(handler).install(monkeypatch)
    discoveries = []

    async def browser(html, suite):
        return {"error": "初始化失败", "controls": [], "initial": None}

    async def discovery(slot_id, report):
        discoveries.append(report["status"])

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.EvidenceIncomplete, match="完整重写后仍无法读取初态"):
        asyncio.run(pipeline.generate(payload_for(on_discovery=discovery)))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "repair"]
    assert len(repairs) == 1
    assert discoveries == ["missing_initial", "missing_initial"]


def test_review_terminal_stop_preserves_review_and_records_once(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "一致"}])
    cases = make_cases(1)
    reviews = [
        {
            "verdict": "fail",
            "checks": [{"id": "c", "status": "fail", "reason": "SECRET_REVIEW_REASON"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1},
        }
        for _ in range(3)
    ]
    handler, repairs = base_handler(slot, cases, reviews=reviews)
    model = FakeModel(handler).install(monkeypatch)
    events = []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append(report)

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    phases = [call["phase"] for call in model.calls]
    assert phases.count("review") == 3 and phases.count("repair") == 2
    assert len(repairs) == 2
    assert len(events) == 3
    for report in events:
        assert {"cases", "runs", "review", "summary"} <= set(report)
        assert report["review"]["verdict"] == "fail"
        assert "SECRET_REVIEW_REASON" not in json.dumps(report["summary"], ensure_ascii=False)
    assert [report["summary"]["stop_reason"] for report in events] == [
        None,
        None,
        "budget_insufficient",
    ]
    assert events[-1]["summary"]["category"] == "budget_insufficient"
    assert events[-1]["summary"]["categories"] == ["budget_insufficient"]


def test_supplement_restoration_checkpoint_and_frozen_cases(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "恢复后状态一致"}])
    cases = [dict(name="两步", steps=[{"action": "click", "selector": "#go"}], expected={"n": 1})]
    phases = []
    reviews = [
        {
            "verdict": "unknown",
            "checks": [{"id": "c", "status": "unknown", "reason": "缺少恢复证据"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        },
        {
            "verdict": "pass",
            "checks": [{"id": "c", "status": "pass", "reason": "恢复后一致"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        },
    ]

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>操作</div>",
                "runtime_version": "2",
                "title": "操作",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
                "usage": {"prompt_tokens": 5, "completion_tokens": 1},
            }
        if phase == "tests":
            if "issues" in payload:
                assert payload["issues"]["missing_checks"][0]["id"] == "c"
                assert payload["issues"]["existing"] == cases
            return {"cases": copy.deepcopy(cases), "usage": {"prompt_tokens": 4, "completion_tokens": 1}}
        if phase == "review":
            return reviews.pop(0)
        raise AssertionError(phase)

    suites, events = [], []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append(report)

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    result = asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert phases == ["plan", "compose", "tests", "review", "tests", "review"]
    assert len(suites) == 2
    assert len(suites[0]) == 1 and len(suites[1]) == 2
    assert suites[1][0] == suites[0][0]
    restore = suites[1][1]
    assert restore["restoreAfter"] == 1
    assert restore["steps"][-1]["expected"] == {"n": 1}
    assert restore["steps"][-1]["action"] == "click"
    assert len(events) == 2
    for report in events:
        assert_summary_safe(report["summary"])
        assert report["summary"]["category"] is None
        assert report["summary"]["stop_reason"] is None
        assert report["summary"]["failed"] == 0
    assert events[0]["review"]["verdict"] == "unknown"
    assert events[1]["review"]["verdict"] == "pass"
    assert events[1]["cases"] == suites[1]
    result = result[0]
    assert result["slot_id"] == "s"
    assert result["verification"]["oracle"]["case_count"] == 2
    assert result["verification"]["usage"]["supplements"] == 1
    assert result["verification"]["usage"]["repairs"] == 0


@pytest.mark.parametrize("title_only", [False, True])
def test_generate_repair_freezes_cases_and_keeps_accounting(monkeypatch, title_only):
    slot = slot_def("s", acceptance=[{"id": "c", "check": "计数一致"}])
    cases = make_cases(2)
    recorder = UsageRecorder()
    review = {
        "verdict": "pass",
        "checks": [{"id": "c", "status": "pass", "reason": "已实测"}],
        "usage": {"prompt_tokens": 16, "completion_tokens": 4},
    }

    def handler(phase, payload):
        if phase == "plan":
            return {
                "intent": {"data_policy": "exact"},
                "plan": {"slots": [slot]},
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            }
        if phase in ("compose", "repair"):
            if phase == "repair" and title_only:
                if isinstance(payload["issues"], dict):
                    return dict(payload["artifact"], title="只改标题", usage={"prompt_tokens": 18, "completion_tokens": 6})
                assert payload["issues"][1] == model.calls[3]["payload"]["issues"]
            title = "初版" if phase == "compose" else "修复版"
            return {
                "html": f"<div>{title}</div>",
                "runtime_version": "2",
                "title": "实验",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
                "usage": {
                    "prompt_tokens": 12 if phase == "compose" else 18,
                    "completion_tokens": 4 if phase == "compose" else 6,
                },
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(cases), "usage": {"prompt_tokens": 8, "completion_tokens": 2}}
        if phase == "review":
            return review
        raise AssertionError(phase)

    model = FakeModel(handler).install(monkeypatch)
    suites, events = [], []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        if len(suites) == 1:
            return [
                browser_row(
                    case,
                    width,
                    ok=False,
                    matched=False,
                    layout={"overflow": False, "obscured": []},
                    mismatches=[{
                        "index": 1,
                        "key": "n",
                        "expected": "SECRET_EXPECTED_VALUE",
                        "actual": "SECRET_ACTUAL_VALUE",
                        "keys": ["n"],
                    }],
                )
                for width in WIDTHS
                for case in suite
            ]
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    result = asyncio.run(pipeline.generate(payload_for(recorder, on_evidence=evidence)))
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests"] + ["repair"] * (1 + title_only) + ["review"]
    assert suites[0] == suites[1]
    assert len(events) == 2
    assert events[0][1]["summary"]["category"] == "snapshot_mismatch"
    assert events[0][1]["summary"]["width"] == 960
    assert events[0][1]["summary"]["case_index"] == 1
    assert events[0][1]["cases"] == suites[0]
    assert events[1][1]["summary"]["category"] is None
    assert events[1][1]["review"]["verdict"] == "pass"
    repair_payload = next(call["payload"] for call in model.calls if call["phase"] == "repair")
    issues = repair_payload["issues"]
    first = issues["first_failure"]
    assert first["categories"] == ["snapshot_mismatch"]
    assert first["width"] == 960 and first["case_index"] == 1
    assert "trace" not in first and "before" not in first and "after" not in first
    assert "SECRET_DOM_TEXT" not in json.dumps(issues, ensure_ascii=False)
    assert "SECRET_TRACE" not in json.dumps(issues, ensure_ascii=False)
    assert result[0]["artifact"]["html"] == "<div>修复版</div>"
    expected, final = assert_ledger(
        model,
        recorder,
        {"calls": 0, "tokens": 0, "repairs": 0},
        repairs_added=1 + title_only,
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 5 + title_only
    assert final["tokens"] == 82 + 24 * title_only


def test_generate_multi_slot_events_and_billing(monkeypatch):
    slots = [
        slot_def("a", acceptance=[{"id": "c", "check": "甲一致"}]),
        slot_def("b", acceptance=[{"id": "c", "check": "乙一致"}]),
    ]
    recorder = UsageRecorder()
    case_map = {
        "a": [dict(name="甲", steps=[{"action": "click", "selector": "#go"}], expected={"n": 1})],
        "b": [dict(name="乙", steps=[{"action": "click", "selector": "#go"}], expected={"n": 2})],
    }

    def handler(phase, payload):
        slot_id = (payload.get("slot") or {}).get("id")
        if phase == "plan":
            return {
                "intent": {"data_policy": "exact"},
                "plan": {"slots": slots},
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            }
        if phase == "compose":
            return {
                "html": f"<div>{slot_id}</div>",
                "runtime_version": "2",
                "title": slot_id,
                "slot_id": slot_id,
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            }
        if phase == "tests":
            return {"cases": copy.deepcopy(case_map[slot_id]), "usage": {"prompt_tokens": 8, "completion_tokens": 2}}
        if phase == "review":
            return {
                "verdict": "pass",
                "checks": [{"id": "c", "status": "pass", "reason": "已实测"}],
                "usage": {"prompt_tokens": 16, "completion_tokens": 4},
            }
        raise AssertionError(phase)

    model = FakeModel(handler).install(monkeypatch)
    suites, events = {"a": [], "b": []}, []

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"n": 0}}
        slot_id = html[5:-6]
        suites[slot_id].append(copy.deepcopy(suite))
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    result = asyncio.run(pipeline.generate(payload_for(recorder, on_evidence=evidence)))
    assert [item["slot_id"] for item in result] == ["a", "b"]
    assert all(item.get("status", "ready") == "ready" for item in result)
    assert len(events) == 2
    assert {slot_id for slot_id, _ in events} == {"a", "b"}
    for slot_id, report in events:
        assert_summary_safe(report["summary"])
        assert report["summary"]["category"] is None
        assert report["summary"]["runs"] == 4
        assert report["cases"] == suites[slot_id][0]
    assert suites["a"][0] == case_map["a"] and suites["b"][0] == case_map["b"]
    assert len(model.calls) == 7
    expected, final = assert_ledger(
        model,
        recorder,
        {"calls": 0, "tokens": 0, "repairs": 0},
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 7
    assert final["compose_calls"] == 2 and final["tests_calls"] == 2 and final["review_calls"] == 2
    assert final["tokens"] == 12 + 2 * 16 + 2 * 10 + 2 * 20 == 104
    assert final.get("unknown_calls", 0) == 0


def install_high_risk_model(monkeypatch, *, double_conflict=False):
    slot = slot_def(
        "dyn",
        risk="high",
        acceptance=[{"id": "criterion", "check": "累计次数"}],
    )
    phases = []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "plan_check":
            return {"findings": [{"id": "criterion", "status": "pass", "reason": "独立复核一致"}]}
        if phase == "compose":
            return {
                "html": "<div>累计实验</div>",
                "runtime_version": "2",
                "title": "累计实验",
                "slot_id": "dyn",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
                "snapshot_fields": {
                    "count": {"kind": "number", "cumulative": True},
                    "size": {"kind": "number"},
                },
            }
        if phase == "tests":
            expected = {"count": 1, "size": 1 if double_conflict else 2}
            return {
                "cases": [{
                    "name": "两步累计",
                    "steps": [
                        {"action": "click", "selector": "#go"},
                        {"action": "click", "selector": "#go"},
                    ],
                    "expected": expected,
                }]
            }
        if phase == "reference":
            return {"contract": "consistent", "program": "reference-program"}
        if phase == "recount":
            assert payload["observations"]["input"]["keys"] == ["count"]
            return {
                "additive": True,
                "rule": "每次点击计数加一",
                "program": "counter-program",
            }
        if phase == "review":
            return {
                "verdict": "pass",
                "checks": [{"id": "criterion", "status": "pass", "reason": "已实测"}],
            }
        raise AssertionError(phase)

    async def isolated(request, reference=False):
        assert reference is True
        if request.get("program") == "counter-program":
            return [{"deltas": [1] * len(request["inputs"][0]["steps"])}]
        assert request["program"] == "reference-program"
        return [
            {
                "count": item["initial"].get("count", 0) + len(item["steps"]),
                "size": len(item["steps"]),
            }
            for item in request["inputs"]
        ]

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "go"}], "initial": {"count": 0, "size": 0}}
        suites.append(copy.deepcopy(suite))
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    suites = []
    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    return phases, suites


def test_generate_independent_recount_boundary_updates_frozen_cases(monkeypatch):
    phases, suites = install_high_risk_model(monkeypatch)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    result = asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert phases == ["plan", "plan_check", "compose", "tests", "reference", "recount", "review"]
    assert len(suites) == 1
    assert suites[0][0]["expected"] == {"count": 2, "size": 2}
    oracle = result[0]["verification"]["oracle"]
    assert oracle["basis"] == "dynamic_crosscheck"
    assert oracle["recount"]["original"] == 1
    assert oracle["recount"]["revised"] == 2
    assert oracle["recount"]["case_position"] == 1
    assert oracle["recount"]["field"] == "count"
    assert len(events) == 1
    assert events[0]["cases"] == suites[0]
    assert_summary_safe(events[0]["summary"])
    assert events[0]["summary"]["category"] is None


def test_failure_summary_rejects_unknown_stop_reason_and_caps_entries():
    cases = make_cases(1, name_secret=True)
    rows = [
        browser_row(cases[0], 960, ok=False, matched=True, layout={"overflow": True})
        for _ in range(300)
    ]
    summary = failure_summary(rows, cases, stop={"action": "stop", "reason": "secret_token"})
    assert_summary_safe(summary, forbidden=("SECRET_DOM_TEXT", "SECRET_CASE_", "secret_token"))
    assert summary["stop_reason"] is None
    assert summary["failed"] == 300 and summary["runs"] == 300
    assert len(summary["failures"]) == 64
    assert summary["truncated"] is True
    assert summary["category"] == "layout_overflow"


def test_supplement_exhausted_guard_records_terminal_evidence(monkeypatch):
    slot = slot_def("s", acceptance=[{"id": "a", "check": "甲一致"}, {"id": "b", "check": "乙一致"}])
    first_cases = [dict(name="首选", steps=[{"action": "click", "selector": "#one"}], expected={"n": 1})]
    extra_cases = [dict(name="补测", steps=[{"action": "click", "selector": "#one"},
                                            {"action": "click", "selector": "#two"}], expected={"n": 2})]
    repairs, suites, events = [], [], []
    review_rounds = [
        {
            "verdict": "fail",
            "checks": [
                {"id": "a", "status": "fail", "reason": "甲失败"},
                {"id": "b", "status": "unknown", "reason": "缺少乙证据"},
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        },
        {
            "verdict": "fail",
            "checks": [
                {"id": "a", "status": "fail", "reason": "甲仍失败"},
                {"id": "b", "status": "unknown", "reason": "仍缺乙证据"},
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        },
    ]

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        if phase == "plan":
            return {"intent": {"data_policy": "exact"}, "plan": {"slots": [slot]}}
        if phase == "compose":
            return {
                "html": "<div>初版</div>",
                "runtime_version": "2",
                "title": "操作",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
            }
        if phase == "tests":
            if "issues" in payload:
                assert [item["id"] for item in payload["issues"]["missing_checks"]] == ["b"]
                return {"cases": copy.deepcopy(extra_cases)}
            return {"cases": copy.deepcopy(first_cases)}
        if phase == "repair":
            repairs.append(payload.get("issues"))
            return {
                "html": "<div>修复版</div>",
                "runtime_version": "2",
                "title": "操作",
                "slot_id": "s",
                "state_schema": "custom",
                "plan_hash": payload["plan_hash"],
            }
        if phase == "review":
            return review_rounds.pop(0)
        raise AssertionError(phase)

    async def browser(html, suite):
        if suite is None:
            return {"controls": [{"id": "one"}], "initial": {"n": 0}}
        suites.append(copy.deepcopy(suite))
        return [
            browser_row(case, width, ok=True, matched=True, layout={}, after="b" * 64)
            for width in WIDTHS
            for case in suite
        ]

    async def evidence(slot_id, report):
        events.append((slot_id, report))

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.EvidenceIncomplete, match="补测后仍缺少验收证据"):
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert len(repairs) == 1
    assert len(suites) == 3
    assert len(suites[0]) == 1 and len(suites[1]) == 1 and len(suites[2]) == 2
    assert suites[2][0] == suites[0][0] and suites[2][1] == extra_cases[0]
    assert len(events) == 3
    last = events[-1][1]
    assert last["review"]["verdict"] == "fail"
    assert last["cases"] == suites[2]
    assert_summary_safe(last["summary"])
    assert last["summary"]["category"] == "invalid_report"
    assert last["summary"]["stop_reason"] == "supplement_exhausted"
    assert last["summary"]["runs"] == 8 and last["summary"]["failed"] == 0


def test_generate_independent_recount_rejects_multiple_differences(monkeypatch):
    phases, suites = install_high_risk_model(monkeypatch, double_conflict=True)
    events = []

    async def evidence(slot_id, report):
        events.append(report)

    with pytest.raises(pipeline.ReferenceConflict, match="reference_value"):
        asyncio.run(pipeline.generate(payload_for(on_evidence=evidence)))
    assert phases == ["plan", "plan_check", "compose", "tests", "reference"]
    assert suites == []
    assert events == []
    assert "repair" not in phases and "recount" not in phases


def test_workspace_read_shell_preserves_custom_controls():
    source = ("@playTrace:read\n<div id='view'></div><script>"
              "function read(){return document.querySelector('#arg').value}</script>")
    html = pipeline.workspace_trace(source, True)
    pipeline.check_html(html)
    for name in ("arg", "next", "back", "reset"):
        assert html.count(f'id="{name}"') == 1
    assert pipeline.workspace_trace(source, False) == source
    for changed in (
        source.replace("read()", "read(action)"),
        source.replace("#arg", "#custom"),
        source.replace("<div", "<button id='go'></button><div"),
        source.replace("</script>", "document.createElement('button')</script>"),
        source.replace(":read", ":batch"),
    ):
        assert pipeline.workspace_trace(changed, True) == pipeline.bundle_trace(changed)


def test_open_workspace_sends_mounted_page_to_browser(monkeypatch):
    handler, repairs = base_handler(slot_def("s"), make_cases(1))
    monkeypatch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    def respond(phase, payload):
        response = handler(phase, payload)
        if phase == "compose":
            response["html"] = ("@playTrace:read\n<div id='view'></div><script>"
                                "function read(){const field=document.getElementById('arg');"
                                "return field.value}</script>")
        return response

    class BrowserReached(Exception):
        pass

    async def browser(html, suite):
        assert suite is None and 'id="arg"' in html and 'function playTrace(' in html
        raise BrowserReached

    FakeModel(respond).install(monkeypatch)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    request = payload_for(mode="explicit", source={"kind": "workspace", "id": "synthetic"})
    with pytest.raises(ValueError, match="无可安全发布") as failure:
        asyncio.run(pipeline.generate(request))
    assert isinstance(failure.value.__cause__, BrowserReached)
    assert not repairs
