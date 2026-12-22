"""W13 主控联合回归：独立参考覆盖接线、预算事件、批次清单与探针回调边界。"""
import asyncio
import copy
import inspect
import json
import sys

import pytest

from app.services import visual_pipeline as pipeline
from tools.visual_entries_probe import budget_record
from tools.visual_runtime_host_probe import write_batch_manifest

WIDTHS = (960, 360, 390, 768)


def queue_fields():
    return {
        "items": {
            "kind": "array",
            "item_kind": "number",
            "meaning": "当前队列元素，从队首到队尾",
        },
        "result": {
            "kind": "mixed",
            "nullable": True,
            "meaning": "最近一次操作的返回值",
            "result_scope": "last_operation",
        },
        "ok": {"kind": "boolean", "meaning": "本次操作是否成功"},
        "size": {"kind": "number", "meaning": "当前元素个数"},
    }


def queue_initial():
    return {"items": [], "result": None, "ok": True, "size": 0}


def discovery_controls():
    return [
        {"tag": "INPUT", "id": "val", "disabled": False, "label": "输入元素", "value": "1"},
        {"tag": "BUTTON", "id": "enq", "disabled": False, "label": "入队", "value": ""},
        {"tag": "BUTTON", "id": "deq", "disabled": False, "label": "出队", "value": ""},
        {"tag": "BUTTON", "id": "reset", "disabled": False, "label": "复位", "value": ""},
    ]


def queue_slot(acceptance=("c0",)):
    return {
        "id": "s",
        "section_id": "main",
        "delivery": "canvas",
        "form": "补救实验",
        "required_actions": [],
        "acceptance": [{"id": item, "check": "按队列顺序出队"} for item in acceptance],
        "evidence_refs": [],
        "state_schema": "custom.v1",
        "risk": "low",
    }


def enqueue_dequeue_case(value="1"):
    return {
        "name": "入队后出队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": value},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [], "result": int(value), "ok": True, "size": 0},
    }


def double_enqueue_case(value="2"):
    return {
        "name": "连续入队后出队",
        "steps": [
            {"action": "fill", "selector": "#val", "value": value},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#enq"},
            {"action": "click", "selector": "#deq"},
        ],
        "expected": {"items": [int(value)], "result": int(value), "ok": True, "size": 1},
    }


def cost(total=120, completion=20):
    return {"prompt_tokens": total - completion, "completion_tokens": completion}


class FakeModel:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, *, student, timeout, max_bytes, label):
            phase = path.rsplit("/", 1)[-1]
            self.calls.append({"phase": phase, "payload": payload})
            result = self.handler(phase, payload)
            if inspect.isawaitable(result):
                result = await result
            return result

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


def plan_reply(slot, usage):
    return {
        "intent": {"data_policy": "exact"},
        "plan": {"needed": True, "slots": [slot]},
        "usage": usage,
    }


def product_reply(payload, fields, usage):
    return {
        "slot_id": "s",
        "title": "队列实验",
        "plan_hash": payload["plan_hash"],
        "state_schema": "custom.v1",
        "runtime_version": "2",
        "html": "<div>队列实验</div>",
        "snapshot_fields": fields,
        "usage": usage,
    }


def review_reply(acceptance, usage, unknown=()):
    checks = []
    for entry in acceptance:
        ident = entry["id"]
        status = "unknown" if ident in unknown else "pass"
        checks.append({"id": ident, "status": status, "reason": "证据" if status == "pass" else "缺少证据"})
    verdict = "pass" if not unknown else "unknown"
    return {"verdict": verdict, "checks": checks, "usage": usage}


def browser_rows(cases):
    rows = []
    for width in WIDTHS:
        for case in cases:
            rows.append({
                "name": case["name"],
                "width": width,
                "ok": True,
                "matched": True,
                "before": "a" * 64,
                "after": "b" * 64,
                "intermediate": None,
                "layout": {"overflow": False, "obscured": [], "clipped": []},
                "mismatches": [],
                "domChanged": True,
                "stateChanged": True,
                "trace": [],
            })
    return rows


def install_browser(monkeypatch, initial, controls):
    state = {"round": 0, "suites": []}

    async def inspect(html, cases):
        if cases is None:
            return {"controls": controls, "error": None, "initial": initial}
        state["round"] += 1
        state["suites"].append(cases)
        return browser_rows(cases)

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    return state


def run_generate(monkeypatch, *, fields, initial, controls, cases_for, review_replies, slot=None):
    slot = slot or queue_slot()
    events = []
    model = FakeModel(
        lambda phase, payload: {
            "plan": lambda: plan_reply(slot, cost()),
            "compose": lambda: product_reply(payload, fields, cost()),
            "tests": lambda: {"cases": copy.deepcopy(cases_for(payload)), "usage": cost()},
            "review": lambda: review_reply(slot["acceptance"], cost(), review_replies.pop(0)),
        }[phase]()
    ).install(monkeypatch)
    browser = install_browser(monkeypatch, initial, controls)

    async def evidence(slot_id, report):
        events.append(copy.deepcopy(report))

    payload = dict(stu_id=1, instruction="队列实验", context={}, on_evidence=evidence)
    result = asyncio.run(pipeline.generate(payload))
    return result, events, model, browser


def test_generate_records_verified_coverage_and_publishes(monkeypatch):
    result, events, model, browser = run_generate(
        monkeypatch,
        fields=queue_fields(), initial=queue_initial(), controls=discovery_controls(),
        cases_for=lambda payload: [enqueue_dequeue_case()], review_replies=[set()],
    )
    assert len(result) == 1
    verification = result[0]["verification"]
    assert verification["reference_coverage"] == {
        "status": "verified", "checked_count": 1, "conflicts": [],
    }
    assert verification["reference_coverage_diagnostics"] == ["verified"]
    assert verification["oracle"]["basis"] == "observations_only"
    coverage_events = [event.get("reference_coverage") for event in events if event.get("reference_coverage")]
    assert coverage_events and coverage_events[-1]["status"] == "verified"
    assert coverage_events[-1]["checked_count"] == 1
    diagnostics_events = [event.get("reference_coverage_diagnostics") for event in events
                          if event.get("reference_coverage")]
    assert diagnostics_events[-1] == ["verified"]
    # 独立参考覆盖与既有 mismatch_audit 的专属/动态参考状态分开记录。
    assert events[-1]["mismatch_audit"]["reference"]["status"] == "not_run"
    assert [call["phase"] for call in model.calls] == ["plan", "compose", "tests", "review"]
    assert len(browser["suites"]) == 1


def test_generate_records_unsupported_without_blocking_release(monkeypatch):
    fields = {
        "items": {"kind": "array", "item_kind": "number", "meaning": "队列元素"},
        "queue": {"kind": "array", "item_kind": "number", "meaning": "队列顺序"},
        "ok": {"kind": "boolean", "meaning": "操作是否成功"},
    }
    initial = {"items": [], "queue": [], "ok": True}
    case = {
        "name": "切换", "steps": [{"action": "click", "selector": "#enq"}],
        "expected": {"items": [], "ok": True},
    }
    result, events, _, _ = run_generate(
        monkeypatch, fields=fields, initial=initial, controls=discovery_controls(),
        cases_for=lambda payload: [case], review_replies=[set()],
    )
    assert result[0]["verification"]["reference_coverage"] == {
        "status": "unsupported", "checked_count": 0, "conflicts": [],
    }
    assert result[0]["verification"]["reference_coverage_diagnostics"] == [
        "multiple_sequence_fields",
    ]
    coverage_events = [event["reference_coverage"] for event in events if event.get("reference_coverage")]
    assert coverage_events[-1]["status"] == "unsupported"


def test_edit_plan_inherits_previous_state_schema(monkeypatch):
    slot = queue_slot()
    slot["state_schema"] = "queue.drifted.v1"
    fields = queue_fields()
    initial = queue_initial()
    controls = discovery_controls()
    case = enqueue_dequeue_case()
    previous = {
        "version": 1,
        "title": "队列实验",
        "artifact": {
            "title": "队列实验", "html": "<div>旧版</div>", "runtime_version": "2",
            "slot_id": "s", "state_schema": "queue.fixed.v1",
            "plan_hash": "old", "snapshot_fields": fields,
        },
        "state": {"schema": "queue.fixed.v1", "revision": 1, "last_seq": 0, "snapshot": {}},
        "verification": {
            "intent": {
                "goal": "队列实验", "required": [], "excluded": [],
                "data_policy": "exact", "givens": [],
                "convention": "先进先出", "assumptions": [], "supersedes": [],
            },
            "slot": {"required_actions": [], "state_schema": "queue.fixed.v1"},
        },
    }

    def handler(phase, payload):
        if phase == "plan":
            return {
                "intent": {
                    "goal": "队列实验", "required": [], "excluded": [],
                    "data_policy": "exact", "givens": [],
                    "convention": "先进先出", "assumptions": [], "supersedes": [],
                },
                "plan": {"needed": True, "slots": [slot]},
                "usage": cost(),
            }
        if phase == "compose":
            return {**product_reply(payload, fields, cost()),
                    "state_schema": payload["slot"]["state_schema"]}
        if phase == "tests":
            return {"cases": [copy.deepcopy(case)], "usage": cost()}
        if phase == "review":
            return review_reply(slot["acceptance"], cost(), set())
        raise AssertionError(phase)

    model = FakeModel(handler).install(monkeypatch)
    install_browser(monkeypatch, initial, controls)
    result = asyncio.run(pipeline.generate(dict(
        stu_id=1, instruction="增加长度标签", context={}, previous=previous,
    )))
    assert result[0]["artifact"]["state_schema"] == "queue.fixed.v1"
    assert result[0]["verification"]["slot"]["state_schema"] == "queue.fixed.v1"
    compose_call = next(call for call in model.calls if call["phase"] == "compose")
    assert compose_call["payload"]["slot"]["state_schema"] == "queue.fixed.v1"


def test_supplement_reaudit_replaces_count_without_double_counting(monkeypatch):
    slot = queue_slot(("c0", "c1"))
    tests_calls = {"count": 0}

    def cases_for(payload):
        tests_calls["count"] += 1
        if tests_calls["count"] == 1:
            return [enqueue_dequeue_case()]
        return [double_enqueue_case()]

    result, events, model, _ = run_generate(
        monkeypatch, fields=queue_fields(), initial=queue_initial(),
        controls=discovery_controls(), cases_for=cases_for,
        review_replies=[{"c1"}, set()], slot=slot,
    )
    assert [call["phase"] for call in model.calls] == [
        "plan", "compose", "tests", "review", "tests", "review",
    ]
    coverage = [event["reference_coverage"]["checked_count"]
                for event in events if event.get("reference_coverage")]
    assert coverage == [1, 2]
    result_coverage = result[0]["verification"]["reference_coverage"]
    assert result_coverage == {"status": "verified", "checked_count": 2, "conflicts": []}
    assert events[-1]["reference_coverage"]["status"] == "verified"


def test_budget_boundary_reports_fixed_event_and_never_publishes(monkeypatch):
    events = []
    calls = []

    async def fake_post(self, path, payload, **kwargs):
        calls.append(path)
        pytest.fail("预算不足时不得发送模型请求")

    monkeypatch.setattr(pipeline.PlanningClient, "_post", fake_post)
    events_async = []

    async def budget(event):
        events_async.append(event)

    payload = dict(
        stu_id=1, instruction="队列实验", context={},
        usage={"calls": 0, "tokens": 99_000, "repairs": 0},
        on_budget=budget,
    )
    with pytest.raises(pipeline.BudgetExceeded) as caught:
        asyncio.run(pipeline.generate(payload))
    assert caught.value.reason == "tokens_insufficient"
    assert caught.value.phase == "plan"
    assert calls == []
    assert len(events_async) == 1
    event = events_async[0]
    assert event["phase"] == "plan"
    assert event["reason"] == "tokens_insufficient"
    assert event["tokens_used"] == 99_000
    assert event["estimate_tokens"] > 0
    assert isinstance(event["tokens_left"], int) and event["tokens_left"] >= 0


def test_budget_record_whitelists_fields_and_rejects_non_integer_values():
    sentinel = "SECRET_MODEL_TEXT"
    row = budget_record("diagnosis", True, {
        "phase": "review", "reason": "tokens_insufficient",
        "calls_used": 6, "tokens_used": 85061, "reserved_tokens": 0,
        "tokens_left": True, "seconds_left": -1, "estimate_tokens": "9000",
        "extra": sentinel, "note": sentinel,
    })
    assert row == {
        "source": "diagnosis", "edit": True, "phase": "review",
        "reason": "tokens_insufficient", "calls_used": 6, "tokens_used": 85061,
        "reserved_tokens": 0,
    }
    assert sentinel not in json.dumps(row, ensure_ascii=False)
    assert budget_record("wrong", False, None) is None


def test_manifest_writer_uses_candidate_sha_and_sanitized_levels(tmp_path, monkeypatch):
    monkeypatch.setenv("VISUAL_CANDIDATE_SHA", "53C64DA6" + "a" * 32)
    written = write_batch_manifest(
        tmp_path, ["workspace", "wrong", "diagnosis", "material"],
        level_by_kind={"workspace": "route", "wrong": "route",
                       "diagnosis": "route", "material": "route"},
        params={"browser": "chrome", "width": 1366, "height": 950, "isolation": "docker"},
    )
    stored = json.loads((tmp_path / "manifest.json").read_text(encoding="utf8"))
    assert stored == written
    assert stored["schema"] == "visual_batch_manifest.v1"
    assert stored["candidate_sha"] == "53c64da6" + "a" * 32
    assert [item["kind"] for item in stored["entries"]] == [
        "workspace", "wrong", "diagnosis", "material",
    ]
    with pytest.raises(ValueError):
        write_batch_manifest(
            tmp_path, ["workspace"], level_by_kind={"workspace": "screen"}, params={},
        )
