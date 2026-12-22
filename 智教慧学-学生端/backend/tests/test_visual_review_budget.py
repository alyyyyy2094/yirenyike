import asyncio
import copy
import inspect
import json

import pytest

from app.services import visual_pipeline as pipeline
from app.services import visual_review_budget as review_budget


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.ticks = 0

    def time(self):
        return self.now

    def monotonic_ns(self):
        value = self.ticks * 1_000_000
        self.ticks += 1
        return value


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()

    async def forbidden(*args, **kwargs):
        pytest.fail("预算回归不得调用容器或浏览器子进程")

    monkeypatch.setattr(pipeline, "time", fake.time)
    monkeypatch.setattr(pipeline, "monotonic_ns", fake.monotonic_ns)
    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    monkeypatch.setattr(pipeline, "_run_browser", forbidden)
    monkeypatch.setattr(
        pipeline.subprocess, "Popen",
        lambda *args, **kwargs: pytest.fail("预算回归不得启动子进程"),
    )
    return fake


class Recorder:
    def __init__(self):
        self.events = []

    async def __call__(self, usage, delta):
        self.events.append((copy.deepcopy(usage), delta))

    @property
    def final(self):
        return self.events[-1][0] if self.events else {}

    @property
    def deltas(self):
        return [delta for _, delta in self.events]


class FakeModel:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def install(self, monkeypatch):
        async def post(client, path, payload, *, student, timeout, max_bytes, label):
            phase = path.rsplit("/", 1)[-1]
            slot = payload.get("slot") if isinstance(payload.get("slot"), dict) else {}
            record = {
                "phase": phase,
                "payload": payload,
                "slot_id": slot.get("id"),
                "outcome": "ok",
                "cost": None,
                "timeout": timeout,
            }
            self.calls.append(record)
            try:
                result = self.handler(phase, payload)
                if inspect.isawaitable(result):
                    result = await result
            except asyncio.CancelledError:
                record["outcome"] = "cancelled"
                raise
            except BaseException as exc:
                record["outcome"] = "error"
                record["error"] = exc
                raise
            if isinstance(result, dict):
                record["cost"] = copy.deepcopy(result.get("usage"))
            return result

        monkeypatch.setattr(pipeline.PlanningClient, "_post", post)
        return self


WIDTHS = (960, 360, 390, 768)


def compact_bytes(payload):
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())


def cost(total, completion=0):
    return {"prompt_tokens": total - completion, "completion_tokens": completion}


def payload_for(recorder=None, usage=None, deadline=None, **extra):
    data = dict(stu_id=1, instruction="演示操作", context={})
    if recorder is not None:
        data["record_usage"] = recorder
    if usage is not None:
        data["usage"] = dict(usage)
    if deadline is not None:
        data["deadline"] = deadline
    data.update(extra)
    return data


def canvas_slot(acceptance=("c0",), slot_id="s"):
    return {
        "id": slot_id,
        "section_id": "main",
        "delivery": "canvas",
        "form": "补救实验",
        "required_actions": [],
        "acceptance": [{"id": item, "check": "操作结果一致"} for item in acceptance],
        "evidence_refs": ["evidence"],
        "state_schema": "custom",
        "risk": "low",
    }


def static_slot(acceptance=("c",), slot_id="s"):
    return {
        "id": slot_id,
        "section_id": "main",
        "delivery": "static",
        "form": "静态展示",
        "required_actions": [],
        "acceptance": [{"id": item, "check": "显示内容一致"} for item in acceptance],
        "evidence_refs": [],
        "state_schema": "v1",
        "risk": "low",
    }


def plan_reply(slots, usage, intent=None):
    return {
        "intent": {
            "data_policy": "exact",
            "goal": "目标",
            "required": [],
            "excluded": [],
            "givens": [],
            "convention": "从零开始",
            "assumptions": [],
            "supersedes": [],
            **(intent or {}),
        },
        "plan": {"needed": True, "slots": slots},
        "usage": usage,
    }


def product_reply(payload, usage, html="<div>结果</div>", fields=None):
    slot = payload["slot"]
    return {
        "slot_id": slot["id"],
        "title": "实验",
        "html": html,
        "runtime_version": "2",
        "state_schema": slot["state_schema"],
        "plan_hash": payload["plan_hash"],
        "snapshot_fields": fields or {"result": {"kind": "number", "meaning": "结果"}},
        "usage": usage,
    }


def review_reply(verdict, acceptance, usage, reason="依据充分"):
    return {
        "verdict": verdict,
        "checks": [{"id": item, "status": verdict, "reason": reason} for item in acceptance],
        "usage": usage,
    }


def row(case, width, *, ok=True, trace=None, mismatches=None):
    return {
        "name": case["name"],
        "width": width,
        "ok": ok,
        "matched": ok,
        "before": "a" * 64,
        "after": ("b" if ok else "a") * 64,
        "intermediate": None,
        "layout": {"overflow": False, "obscured": [], "clipped": []},
        "mismatches": mismatches or [],
        "domChanged": True,
        "stateChanged": True,
        "trace": trace or [],
    }


def uniform_rows(cases, *, failing=None, trace_bytes=0):
    rows = []
    for width in WIDTHS:
        for index, case in enumerate(cases):
            fail = failing is not None and index in failing
            trace = []
            if trace_bytes and width == 960:
                trace = [{
                    "index": 1,
                    "clickNumber": 0,
                    "active": ["node", "active"],
                    "feedback": "反馈",
                    "visibleText": ("可" * max(1, trace_bytes // 4)) + str(index),
                    "snapshot": "{\"result\":1}",
                }]
            rows.append(row(
                case,
                width,
                ok=not fail,
                trace=trace,
                mismatches=[{"index": 1, "key": "result", "expected": "1", "actual": "2"}] if fail else [],
            ))
    return rows


def install_rows(monkeypatch, factory):
    state = {"round": 0, "records": []}

    async def inspect(html, cases):
        if cases is None:
            return {"controls": [{"id": "go"}], "initial": {"result": 0}}
        state["round"] += 1
        rows = factory(state["round"], cases)
        state["records"].append(rows)
        return rows

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    return state


def test_review_budget_helpers_bound_empty_and_never_reduce_estimates():
    request = {"text": "中文", "items": [1, 2]}
    size = review_budget.request_bytes(request)
    assert size == len(json.dumps(request, ensure_ascii=False).encode())
    assert review_budget.request_estimate("compose", request) == size // 3 + 6000
    assert review_budget.request_estimate("repair", request) == size // 3 + 6000
    assert review_budget.request_estimate("review", request) == size // 3 + 3000
    with pytest.raises(ValueError):
        review_budget.estimate_for_bytes("unknown", size)
    assert review_budget.calibrated_estimate(1000, None) == 1000
    assert review_budget.calibrated_estimate(1000, 0.5) == 1000
    assert review_budget.calibrated_estimate(1000, 1.25) == 1250
    assert review_budget.calibrated_estimate(10_000_000, 5) == review_budget.MAX_EVENT_VALUE
    assert review_budget.projected_review_reserve(100, None) == 9000
    assert review_budget.projected_review_reserve(30000, 1.2) == 15600
    assert review_budget.projected_review_reserve(30000, None, extra_bytes=3000) == 14000

    assert review_budget.observed_ratio(None, 1000, 500, 500) == 1.0
    assert review_budget.observed_ratio(None, 1000, 600, 600) == 1.2
    assert review_budget.observed_ratio(1.5, 1000, 100, 100) == 1.5
    assert review_budget.observed_ratio(None, 1000, 500, None) == 1.0
    assert review_budget.observed_ratio(None, 1000, 0, 0) == 1.0

    assert review_budget.settlement_shortfall(1000, {}) == 1000
    assert review_budget.settlement_shortfall(1000, {"prompt_tokens": 200}) == 800
    assert review_budget.settlement_shortfall(1000, {"prompt_tokens": 200, "completion_tokens": 0}) == 800
    assert review_budget.settlement_shortfall(1000, {"prompt_tokens": 0, "completion_tokens": 0}) == 1000
    assert review_budget.settlement_shortfall(1000, {"prompt_tokens": 1200, "completion_tokens": 0}) == 0
    assert review_budget.settlement_shortfall(1000, {"prompt_tokens": -1}) == 1000
    assert review_budget.growth_allowance(100, 50) == 2 * (100 + 4 * 50)

    base = {
        "calls_left": 2, "tokens_left": 15000, "seconds_left": 11,
        "repairs_left": 1, "supplements_left": 1,
        "next_tokens": 6000, "reserve_tokens": 9000,
        "next_seconds": 1, "reserve_seconds": 10,
    }
    assert review_budget.diagnose_limit_reason("repair", base) == "budget_insufficient"
    assert review_budget.diagnose_limit_reason("repair", {**base, "calls_left": 1}) == "calls_exhausted"
    assert review_budget.diagnose_limit_reason("repair", {**base, "tokens_left": 14999}) == "tokens_insufficient"
    assert review_budget.diagnose_limit_reason("repair", {**base, "seconds_left": 10}) == "deadline_insufficient"
    assert review_budget.diagnose_limit_reason("repair", {**base, "repairs_left": 0}) == "repairs_insufficient"
    assert review_budget.diagnose_limit_reason(
        "supplement", {**base, "supplements_left": 0}) == "supplements_insufficient"
    assert review_budget.diagnose_limit_reason(
        "repair", {**base, "repairs_left": 0, "tokens_left": 1}) == "tokens_insufficient"
    with pytest.raises(ValueError):
        review_budget.diagnose_limit_reason("stop", base)

    event = review_budget.budget_event(
        "review", "tokens_insufficient",
        calls_used=99_999_999, tokens_used=99_999_999, uncertain_tokens=-0,
        reserved_tokens=99_999_999, estimate_tokens=99_999_999, reserve_tokens=99_999_999,
        calls_left=99_999_999, tokens_left=99_999_999, seconds_left=99_999_999,
    )
    assert set(event) == {
        "phase", "reason", "calls_used", "tokens_used", "uncertain_tokens",
        "reserved_tokens", "estimate_tokens", "reserve_tokens",
        "calls_left", "tokens_left", "seconds_left",
    }
    assert event["phase"] == "review" and event["reason"] == "tokens_insufficient"
    for key in ("calls_used", "tokens_used", "uncertain_tokens", "reserved_tokens",
                "estimate_tokens", "reserve_tokens", "calls_left", "tokens_left"):
        assert 0 <= event[key] <= review_budget.MAX_EVENT_VALUE
    assert 0 <= event["seconds_left"] <= review_budget.MAX_EVENT_SECONDS
    with pytest.raises(ValueError):
        review_budget.budget_event(
            "bad", "tokens_insufficient", calls_used=0, tokens_used=0, uncertain_tokens=0,
            reserved_tokens=0, estimate_tokens=0, reserve_tokens=0,
            calls_left=0, tokens_left=0, seconds_left=0,
        )


def test_first_review_release_supplement_reserve_exact_and_one_short(monkeypatch, clock):
    acceptance = ("c0", "c1", "c2")
    context = {
        "original": "诊断原题" * 400,
        "diagnosis_context": {"summary": "诊断" * 1800, "observations": ["观察" * 180] * 10},
        "evidence": {"nodes": ["节点"] * 20},
    }
    payload_preferences = {"density": "compact"}
    source = {"kind": "diagnosis", "id": "diag-9", "revision": "a" * 64}
    sentinel = "SECRET_SENTINEL_SUPPLEMENT"
    instruction = "为诊断重点设计补救实验 " + sentinel

    def make_handler():
        state = {"tests": 0, "reviews": 0}

        def handler(phase, payload):
            if phase == "plan":
                return plan_reply([canvas_slot(acceptance)], cost(120, 20))
            if phase == "compose":
                return product_reply(payload, cost(250, 50),
                                     html="<div>" + "a" * 2500 + "</div>")
            if phase == "tests":
                state["tests"] += 1
                if payload.get("issues"):
                    cases = [
                        {"name": f"补测{i}", "steps": [{"action": "click", "selector": "#go"}] * n,
                         "expected": {"result": n}}
                        for i, n in ((1, 3), (2, 4))
                    ]
                else:
                    cases = [
                        {"name": f"用例{i}", "steps": [{"action": "click", "selector": "#go"}] * i,
                         "expected": {"result": i}}
                        for i in (1, 2)
                    ]
                return {"cases": cases, "usage": cost(350, 50)}
            if phase == "review":
                state["reviews"] += 1
                verdict = "unknown" if state["reviews"] == 1 else "pass"
                return review_reply(verdict, acceptance, cost(9000, 300), reason="缺少证据" if verdict == "unknown" else "证据充分")
            pytest.fail(f"未预期阶段 {phase}")

        return state, handler

    def browser_factory(round_no, cases):
        return uniform_rows(cases, trace_bytes=400)

    def run(initial_tokens=None, collect=None):
        state, handler = make_handler()
        model = FakeModel(handler).install(monkeypatch)
        browser_state = install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(
            recorder, usage=usage, instruction=instruction, context=copy.deepcopy(context),
            source=source, mode="edit", preferences=payload_preferences,
            on_budget=collect,
        )
        try:
            result = asyncio.run(pipeline.generate(payload))
            outcome = "ready"
        except Exception as exc:
            result = exc
            outcome = type(exc).__name__
        return outcome, result, model, recorder, browser_state

    probe_outcome, probe_result, probe_model, _, _ = run()
    phases = [item["phase"] for item in probe_model.calls]
    assert probe_outcome == "ready", (probe_outcome, probe_result, phases)
    assert phases == ["plan", "compose", "tests", "review", "tests", "review"]
    assert probe_result and probe_result[0]["verification"]["usage"]["supplements"] == 1
    first_review = next(item["payload"] for item in probe_model.calls
                        if item["phase"] == "review")
    second_review = [item["payload"] for item in probe_model.calls if item["phase"] == "review"][1]
    supplement_tests = [item["payload"] for item in probe_model.calls if item["phase"] == "tests"][1]
    assert supplement_tests["context"] == {}
    assert all(item["payload"]["context"] == {}
               for item in probe_model.calls if item["phase"] == "tests")

    raw_review1 = review_budget.request_estimate("review", first_review)
    ratio_review = review_budget.observed_ratio(None, raw_review1, 8700, 300)
    observations = first_review["observations"]
    case_bytes = max(review_budget.request_bytes(case) for case in observations["cases"])
    run_bytes = max(review_budget.request_bytes(item) for item in observations["runs"])
    allowance = review_budget.growth_allowance(case_bytes, run_bytes)
    reserve_supplement = review_budget.projected_review_reserve(
        review_budget.request_bytes(first_review), ratio_review, extra_bytes=allowance)
    predicted_supplement = review_budget.request_estimate("tests", supplement_tests)
    tokens_before_supplement = 120 + 250 + 350 + 9000
    initial_max = 100000 - tokens_before_supplement - predicted_supplement - reserve_supplement
    predicted_review2 = review_budget.calibrated_estimate(
        review_budget.request_estimate("review", second_review), ratio_review)
    assert initial_max > 0
    assert predicted_supplement + reserve_supplement >= 15000
    assert predicted_review2 <= reserve_supplement

    events = []
    outcome, result, exact_model, exact_recorder, _ = run(initial_max, events.append)
    assert outcome == "ready"
    assert [item["phase"] for item in exact_model.calls] == phases
    assert result[0]["verification"]["usage"]["tokens"] <= 100000
    assert result[0]["verification"]["usage"]["supplements"] == 1
    assert events == []
    assert sentinel not in json.dumps(events, ensure_ascii=False)

    short_events = []
    outcome, result, short_model, short_recorder, _ = run(initial_max + 1, short_events.append)
    assert outcome == "ValueError"
    assert isinstance(result.__cause__, pipeline.BudgetExceeded)
    assert str(result.__cause__) == "调用预算耗尽"
    assert [item["phase"] for item in short_model.calls] == ["plan", "compose", "tests", "review"]
    assert short_recorder.final["tokens"] <= 100000
    assert short_recorder.final.get("supplements", 0) == 0
    assert len(short_events) == 1
    event = short_events[0]
    assert event["phase"] == "tests"
    assert event["reason"] == "tokens_insufficient"
    assert event["estimate_tokens"] == predicted_supplement
    assert event["reserve_tokens"] == reserve_supplement
    assert event["reserved_tokens"] == 0
    assert event["uncertain_tokens"] == 0
    assert sentinel not in json.dumps(event, ensure_ascii=False)


def test_repair_reserves_actual_final_review_and_stops_hopeless_repair(monkeypatch, clock):
    acceptance = ("c0", "c1", "c2")
    context = {
        "original": "诊断原题" * 400,
        "diagnosis_context": {"summary": "诊断" * 1800, "observations": ["观察" * 180] * 10},
        "evidence": {"nodes": ["节点"] * 20},
    }
    source = {"kind": "diagnosis", "id": "diag-11", "revision": "b" * 64}
    sentinel = "SECRET_SENTINEL_REPAIR"
    previous = {
        "app_id": 1,
        "version": 1,
        "head_version": 1,
        "parent": None,
        "source": source,
        "title": "旧实验",
        "instruction": "旧指令",
        "favorite": False,
        "created": 1.0,
        "verification": {
            "intent": {
                "goal": "旧目标", "required": ["旧要求"], "excluded": [],
                "data_policy": "exact", "givens": [], "convention": "从零开始",
                "assumptions": [], "supersedes": [],
            },
            "slot": {"required_actions": [], "state_schema": "custom"},
            "oracle": {"scope": "limited", "basis": "observations_only", "case_count": 1, "reference_count": 0},
        },
        "artifact": {
            "html": "<div>" + "x" * 1500 + "</div>", "title": "旧实验", "runtime_version": "2",
            "slot_id": "s", "state_schema": "custom", "plan_hash": "h" * 64,
            "snapshot_fields": {"result": {"kind": "number", "meaning": "结果"}},
        },
        "state": {"schema": "custom", "revision": 2, "last_seq": 1, "snapshot": {"result": 1}},
    }
    old_html = "<div>" + "a" * 1500 + "</div>"
    fixed_html = "<div>" + "b" * 1500 + "</div>"
    instruction = "增加复位并保留旧功能 " + sentinel

    def make_handler():
        state = {"tests": 0, "reviews": 0}

        def handler(phase, payload):
            if phase == "plan":
                slot = canvas_slot(acceptance)
                return plan_reply([slot], cost(600, 100), intent={"required": ["增加复位"]})
            if phase == "compose":
                return product_reply(payload, cost(2000, 500), html=old_html)
            if phase == "tests":
                state["tests"] += 1
                if payload.get("issues"):
                    cases = [
                        {"name": f"补测{i}", "steps": [{"action": "click", "selector": "#go"}] * n,
                         "expected": {"result": n}}
                        for i, n in ((1, 3), (2, 4))
                    ]
                else:
                    cases = [
                        {"name": f"用例{i}", "steps": [{"action": "click", "selector": "#go"}] * i,
                         "expected": {"result": i}}
                        for i in (1, 2)
                    ]
                return {"cases": cases, "usage": cost(1000, 200)}
            if phase == "review":
                state["reviews"] += 1
                verdict = "unknown" if state["reviews"] == 1 else "pass"
                return review_reply(verdict, acceptance, cost(11300, 300),
                                    reason="缺少证据" if verdict == "unknown" else "证据充分")
            if phase == "repair":
                return product_reply(payload, cost(1700, 200), html=fixed_html)
            pytest.fail(f"未预期阶段 {phase}")

        return state, handler

    def browser_factory(round_no, cases):
        failing = {0} if round_no == 2 else None
        return uniform_rows(cases, failing=failing, trace_bytes=260)

    def run(initial_tokens=None, collect=None):
        state, handler = make_handler()
        model = FakeModel(handler).install(monkeypatch)
        browser_state = install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(
            recorder, usage=usage, instruction=instruction, context=copy.deepcopy(context),
            source=source, mode="edit", previous=copy.deepcopy(previous), on_budget=collect,
        )
        try:
            result = asyncio.run(pipeline.generate(payload))
            outcome = "ready"
        except Exception as exc:
            result = exc
            outcome = type(exc).__name__
        return outcome, result, model, recorder, browser_state

    probe_outcome, probe_result, probe_model, _, probe_browser = run()
    phases = [item["phase"] for item in probe_model.calls]
    assert probe_outcome == "ready", (probe_outcome, probe_result, phases)
    assert phases == ["plan", "compose", "tests", "review", "tests", "repair", "review"]
    assert probe_result and probe_result[0]["artifact"]["html"] == fixed_html
    review_payloads = [item["payload"] for item in probe_model.calls if item["phase"] == "review"]
    repair_payload = next(item["payload"] for item in probe_model.calls if item["phase"] == "repair")
    assert set(repair_payload["context"]) == {"previous_requirements"}
    assert all(set(item) <= {"overflow", "obscured", "clipped"}
               for item in repair_payload["issues"].get("observed", []))
    first_review, second_review = review_payloads
    failing_runs = probe_browser["records"][1]

    project_context = {key: value for key, value in probe_model.calls[0]["payload"]["context"].items()
                       if key not in {"preferences", "evidence_index", "previous_requirements"}}
    projected_request = copy.deepcopy(second_review)
    projected_request["artifact"] = {
        "slot_id": "s", "title": "实验", "html": old_html, "runtime_version": "2",
        "state_schema": "custom", "plan_hash": second_review["plan_hash"],
        "snapshot_fields": {"result": {"kind": "number", "meaning": "结果"}},
    }
    projected_request["context"] = project_context
    projected_request["observations"] = pipeline.review_evidence({
        "cases": copy.deepcopy(second_review["observations"]["cases"]), "runs": failing_runs})

    raw_review1 = review_budget.request_estimate("review", first_review)
    ratio_review = review_budget.observed_ratio(None, raw_review1, 11000, 300)
    reserve_repair = review_budget.projected_review_reserve(
        review_budget.request_bytes(projected_request), ratio_review)
    predicted_repair = review_budget.calibrated_estimate(
        review_budget.request_estimate("repair", repair_payload), None)
    tokens_before_repair = 600 + 2000 + 1000 + 11300 + 1000
    initial_max = 100000 - tokens_before_repair - predicted_repair - reserve_repair
    predicted_review2 = review_budget.calibrated_estimate(
        review_budget.request_estimate("review", second_review), ratio_review)
    assert initial_max > 0
    assert reserve_repair > review_budget.REVIEW_HOLD_FLOOR
    assert predicted_repair + reserve_repair >= 15000
    assert predicted_review2 <= reserve_repair

    events = []
    outcome, result, exact_model, exact_recorder, _ = run(initial_max, events.append)
    assert outcome == "ready"
    assert [item["phase"] for item in exact_model.calls] == phases
    assert result[0]["artifact"]["html"] == fixed_html
    assert result[0]["verification"]["usage"]["tokens"] <= 100000
    assert events == []

    short_events = []
    outcome, result, short_model, short_recorder, _ = run(initial_max + 1, short_events.append)
    assert outcome == "ValueError"
    assert isinstance(result.__cause__, pipeline.BudgetExceeded)
    assert str(result.__cause__) == "调用预算耗尽"
    assert [item["phase"] for item in short_model.calls] == [
        "plan", "compose", "tests", "review", "tests",
    ]
    assert short_recorder.final["tokens"] <= 100000
    assert short_recorder.final.get("repair_calls", 0) == 0
    assert len(short_events) == 1
    event = short_events[0]
    assert event["phase"] == "repair"
    assert event["reason"] == "tokens_insufficient"
    assert event["estimate_tokens"] == predicted_repair
    assert event["reserve_tokens"] == reserve_repair
    assert event["reserved_tokens"] == 0
    assert sentinel not in json.dumps(event, ensure_ascii=False)
    old_flat_threshold = 100000 - tokens_before_repair - predicted_repair - 9000
    assert old_flat_threshold > initial_max + 1


def test_two_repairs_each_reserve_followup_review(monkeypatch, clock):
    slot = static_slot(("c",))
    slot_history = []
    review_plan = ["fail", "fail", "pass"]

    def make_handler():
        state = {"reviews": 0, "repairs": 0}

        def handler(phase, payload):
            if phase == "plan":
                return plan_reply([copy.deepcopy(slot)], cost(120, 20))
            if phase == "compose":
                return product_reply(payload, cost(250, 50), html="<div>" + "a" * 240 + "</div>")
            if phase == "review":
                verdict = review_plan[state["reviews"]]
                state["reviews"] += 1
                reason = "布局不符" if verdict == "fail" else "证据充分"
                return review_reply(verdict, ("c",), cost(1300, 100), reason=reason)
            if phase == "repair":
                state["repairs"] += 1
                html = "<div>" + ("b" if state["repairs"] == 1 else "c") * 240 + "</div>"
                return product_reply(payload, cost(900, 100), html=html)
            pytest.fail(f"未预期阶段 {phase}")

        return state, handler

    def browser_factory(round_no, cases):
        return uniform_rows(cases)

    def run(initial_tokens=None, collect=None):
        state, handler = make_handler()
        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(recorder, usage=usage, on_budget=collect)
        try:
            result = asyncio.run(pipeline.generate(payload))
            outcome = "ready"
        except Exception as exc:
            result = exc
            outcome = type(exc).__name__
        return outcome, result, model, recorder

    _, probe_result, probe_model, _ = run()
    phases = [item["phase"] for item in probe_model.calls]
    assert phases == ["plan", "compose", "review", "repair", "review", "repair", "review"]
    assert probe_result and probe_result[0]["artifact"]["html"].startswith("<div>c")
    reviews = [item["payload"] for item in probe_model.calls if item["phase"] == "review"]
    repairs = [item["payload"] for item in probe_model.calls if item["phase"] == "repair"]
    assert len(reviews) == 3 and len(repairs) == 2

    ratio_review = review_budget.observed_ratio(
        None, review_budget.request_estimate("review", reviews[0]), 1200, 100)
    ratio_repair = review_budget.observed_ratio(
        None, review_budget.request_estimate("repair", repairs[0]), 800, 100)
    reserve_repair2 = review_budget.projected_review_reserve(
        review_budget.request_bytes(reviews[1]), ratio_review)
    predicted_repair2 = review_budget.calibrated_estimate(
        review_budget.request_estimate("repair", repairs[1]), ratio_repair)
    tokens_before_repair2 = 120 + 250 + 1300 + 900 + 1300
    initial_max = 100000 - tokens_before_repair2 - predicted_repair2 - reserve_repair2
    assert initial_max > 0
    assert predicted_repair2 + reserve_repair2 >= 15000

    events = []
    outcome, result, exact_model, exact_recorder = run(initial_max, events.append)
    assert outcome == "ready"
    assert [item["phase"] for item in exact_model.calls] == phases
    assert result[0]["verification"]["usage"]["repairs"] == 2
    assert result[0]["verification"]["usage"]["tokens"] <= 100000
    assert events == []

    short_events = []
    outcome, result, short_model, short_recorder = run(initial_max + 1, short_events.append)
    assert outcome == "ValueError"
    assert isinstance(result.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in short_model.calls] == [
        "plan", "compose", "review", "repair", "review",
    ]
    assert short_recorder.final["tokens"] <= 100000
    assert short_recorder.final["repairs"] == 1
    assert len(short_events) == 1
    event = short_events[0]
    assert event["phase"] == "repair"
    assert event["reason"] == "tokens_insufficient"
    assert event["estimate_tokens"] == predicted_repair2
    assert event["reserve_tokens"] == reserve_repair2


def test_parallel_slots_reserve_actual_review_projection(monkeypatch, clock):
    context = {"original": "情" * 6500, "evidence": {"nodes": ["节点"] * 10}}
    slots = [static_slot(("c",), slot_id="a"), static_slot(("c",), slot_id="b")]

    def make_handler(gate=None):
        def handler(phase, payload):
            if phase == "plan":
                return plan_reply([copy.deepcopy(item) for item in slots], cost(60, 10))
            if phase == "compose":
                item = payload["slot"]
                text = "a" if item["id"] == "a" else "b"
                return product_reply(payload, cost(25, 5), html=f"<div>{text}</div>")
            if phase == "review":
                return review_reply("pass", ("c",), cost(12, 2))
            pytest.fail(f"未预期阶段 {phase}")

        return handler

    def browser_factory(round_no, cases):
        return uniform_rows(cases)

    def run(initial_tokens=None, gated=False, collect=None):
        entered = asyncio.Event()
        release = asyncio.Event()
        base_handler = make_handler()

        async def handler(phase, payload):
            if gated and phase == "compose" and payload.get("slot", {}).get("id") == "a":
                entered.set()
                await release.wait()
            return base_handler(phase, payload)

        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(recorder, usage=usage, context=copy.deepcopy(context),
                              on_budget=collect)
        if not gated:
            try:
                result = asyncio.run(pipeline.generate(payload))
                return "ready", result, model, recorder, None
            except Exception as exc:
                return type(exc).__name__, exc, model, recorder, None

        async def driver():
            task = asyncio.create_task(pipeline.generate(payload))
            await entered.wait()
            for _ in range(6):
                await asyncio.sleep(0)
            release.set()
            return await task

        try:
            result = asyncio.run(driver())
            return "ready", result, model, recorder, None
        except Exception as exc:
            return type(exc).__name__, exc, model, recorder, None

    _, probe_result, probe_model, _, _ = run()
    assert len(probe_result) == 2
    compose_payloads = {item["slot_id"]: item["payload"] for item in probe_model.calls
                        if item["phase"] == "compose"}
    review_payloads = {item["slot_id"]: item["payload"] for item in probe_model.calls
                       if item["phase"] == "review"}
    reserves = {}
    estimates = {}
    for slot_id in ("a", "b"):
        skeleton = copy.deepcopy(review_payloads[slot_id])
        skeleton.pop("artifact", None)
        skeleton["observations"] = {"cases": [], "runs": []}
        reserves[slot_id] = review_budget.projected_review_reserve(
            review_budget.request_bytes(skeleton), None)
        estimates[slot_id] = review_budget.request_estimate("compose", compose_payloads[slot_id])
    assert all(value > review_budget.REVIEW_HOLD_FLOOR for value in reserves.values())
    initial_max = (100000 - 60 - estimates["a"] - estimates["b"]
                   - reserves["a"] - reserves["b"])
    assert initial_max > 0

    events = []
    outcome, result, exact_model, exact_recorder, _ = run(initial_max, gated=True, collect=events.append)
    assert outcome == "ready"
    assert [item["slot_id"] for item in result] == ["a", "b"]
    assert sorted(item["phase"] for item in exact_model.calls) == [
        "compose", "compose", "plan", "review", "review",
    ]
    assert exact_recorder.final["tokens"] <= 100000

    short_events = []
    async def gated_run():
        nonlocal short_events
        entered = asyncio.Event()
        release = asyncio.Event()
        base_handler = make_handler()

        async def handler(phase, payload):
            if phase == "compose" and payload.get("slot", {}).get("id") == "a":
                entered.set()
                await release.wait()
            return base_handler(phase, payload)

        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        payload = payload_for(
            recorder, usage=dict(calls=0, tokens=initial_max + 1, repairs=0),
            context=copy.deepcopy(context), on_budget=short_events.append)
        task = asyncio.create_task(pipeline.generate(payload))
        await entered.wait()
        for _ in range(6):
            await asyncio.sleep(0)
        release.set()
        try:
            result = await task
            return "ready", result, model, recorder
        except Exception as exc:
            return type(exc).__name__, exc, model, recorder

    outcome, result, short_model, short_recorder = asyncio.run(gated_run())
    assert outcome == "ready"
    assert [item["slot_id"] for item in result] == ["a"]
    assert result[0]["status"] == "degraded"
    assert [item["phase"] for item in short_model.calls] == ["plan", "compose", "review"]
    assert [item["slot_id"] for item in short_model.calls if item["phase"] == "compose"] == ["a"]
    assert short_recorder.final["tokens"] <= 100000
    assert len(short_events) == 1
    event = short_events[0]
    assert event["phase"] == "compose"
    assert event["reason"] == "tokens_insufficient"
    assert event["estimate_tokens"] == estimates["b"]
    assert event["reserve_tokens"] == reserves["a"] + reserves["b"]
    assert event["uncertain_tokens"] == 0


@pytest.mark.parametrize("first_usage", [None, {"prompt_tokens": 500}])
def test_exception_and_partial_usage_reserve_shortfall(monkeypatch, clock, first_usage):
    acceptance = ("c",)
    sentinel = "SECRET_SENTINEL_USAGE"

    def make_handler():
        state = {"reviews": 0}

        def handler(phase, payload):
            if phase == "plan":
                return plan_reply([static_slot(acceptance)], cost(120, 20))
            if phase == "compose":
                return product_reply(payload, cost(250, 50),
                                     html="<div>" + "x" * 20000 + "</div>")
            if phase == "review":
                state["reviews"] += 1
                if state["reviews"] == 1:
                    raise pipeline.InvalidVisualOutput(
                        reason="schema", usage=copy.deepcopy(first_usage))
                return review_reply("pass", acceptance, cost(100, 20))
            pytest.fail(f"未预期阶段 {phase}")

        return state, handler

    def browser_factory(round_no, cases):
        return uniform_rows(cases)

    def run(initial_tokens=None, collect=None):
        state, handler = make_handler()
        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, browser_factory)
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(
            recorder, usage=usage, instruction="演示 " + sentinel,
            on_budget=collect,
        )
        try:
            result = asyncio.run(pipeline.generate(payload))
            outcome = "ready"
        except Exception as exc:
            result = exc
            outcome = type(exc).__name__
        return outcome, result, model, recorder

    probe_outcome, probe_result, probe_model, probe_recorder = run()
    reviews = [item["payload"] for item in probe_model.calls if item["phase"] == "review"]
    compose_payload = next(item["payload"] for item in probe_model.calls if item["phase"] == "compose")
    assert probe_outcome == "ready", (probe_outcome, probe_result, probe_recorder.final)
    assert len(reviews) == 2
    raw_review1 = review_budget.request_estimate("review", reviews[0])
    raw_review2 = review_budget.request_estimate("review", reviews[1])
    known = {} if first_usage is None else {"prompt_tokens": 500}
    uncertain = review_budget.settlement_shortfall(raw_review1, known)
    known_total = sum(known.values())
    tokens_before_retry = 120 + 250 + known_total
    retry_limit = 100000 - tokens_before_retry - uncertain - raw_review2
    compose_limit = (100000 - 120 - review_budget.request_estimate("compose", compose_payload)
                     - review_budget.REVIEW_HOLD_FLOOR)
    assert retry_limit < compose_limit
    initial_max = retry_limit

    probe_usage = probe_recorder.final
    assert probe_usage["tokens"] == 120 + 250 + known_total + 100
    assert probe_usage["unknown_calls"] == 1
    assert probe_usage["review_unknown_calls"] == 1
    assert probe_usage["review_prompt_tokens"] == known.get("prompt_tokens", 0) + 80
    assert probe_usage["review_completion_tokens"] == 20
    assert probe_recorder.deltas == [1, -1, 1, -1, 1, -1, 1, -1]

    events = []
    outcome, result, exact_model, exact_recorder = run(initial_max, events.append)
    assert outcome == "ready", (outcome, result, getattr(result, "__cause__", None),
                                events, exact_recorder.final)
    assert [item["phase"] for item in exact_model.calls] == ["plan", "compose", "review", "review"]
    assert exact_model.calls[2]["outcome"] == "error"
    assert isinstance(exact_model.calls[2]["error"], pipeline.InvalidVisualOutput)
    assert exact_recorder.final["tokens"] <= 100000
    assert exact_recorder.final["unknown_calls"] == 1
    assert events == []

    short_events = []
    outcome, result, short_model, short_recorder = run(initial_max + 1, short_events.append)
    assert outcome == "ValueError"
    assert isinstance(result.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in short_model.calls] == ["plan", "compose", "review"]
    assert short_model.calls[2]["outcome"] == "error"
    assert short_recorder.final["tokens"] == initial_max + 1 + tokens_before_retry
    assert short_recorder.final["unknown_calls"] == 1
    assert len(short_events) == 1
    event = short_events[0]
    assert event["phase"] == "review"
    assert event["reason"] == "tokens_insufficient"
    assert event["uncertain_tokens"] == uncertain
    assert event["reserved_tokens"] == 0
    assert event["estimate_tokens"] == raw_review2
    assert sentinel not in json.dumps(event, ensure_ascii=False)


def test_review_service_failure_settles_unknown_and_releases_reservation(monkeypatch, clock):
    acceptance = ("c",)

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply([static_slot(acceptance)], cost(120, 20))
        if phase == "compose":
            return product_reply(payload, cost(250, 50), html="<div>结果</div>")
        if phase == "review":
            raise pipeline.HTTPException(503, "上游异常")
        pytest.fail(f"未预期阶段 {phase}")

    model = FakeModel(handler).install(monkeypatch)
    install_rows(monkeypatch, lambda round_no, cases: uniform_rows(cases))
    recorder = Recorder()
    events = []
    payload = payload_for(recorder, on_evidence=lambda slot_id, event: events.append(event) or asyncio.sleep(0))
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(caught.value.__cause__, pipeline.HTTPException)
    assert caught.value.__cause__.status_code == 503
    assert [item["phase"] for item in model.calls] == ["plan", "compose", "review"]
    assert model.calls[2]["outcome"] == "error"
    assert recorder.deltas == [1, -1, 1, -1, 1, -1]
    final = recorder.final
    assert final["calls"] == 3
    assert final["tokens"] == 120 + 250
    assert final["unknown_calls"] == 1
    assert final["review_unknown_calls"] == 1
    assert len(events) == 1
    assert events[0]["summary"]["stop_reason"] == "unknown_error"
    assert events[0]["summary"]["category"] == "invalid_report"


def test_cancel_during_repair_keeps_ledger_and_releases_inflight(monkeypatch, clock):
    acceptance = ("c",)

    async def run():
        entered = asyncio.Event()
        blocker = asyncio.Event()
        budget_events = []

        async def handler(phase, payload):
            if phase == "plan":
                return plan_reply([static_slot(acceptance)], cost(120, 20))
            if phase == "compose":
                return product_reply(payload, cost(250, 50), html="<div>初版</div>")
            if phase == "review":
                return review_reply("fail", acceptance, cost(1300, 100), reason="布局越界")
            if phase == "repair":
                entered.set()
                await blocker.wait()
                return product_reply(payload, cost(900, 100), html="<div>修复版</div>")
            pytest.fail(f"未预期阶段 {phase}")

        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, lambda round_no, cases: uniform_rows(cases))
        recorder = Recorder()
        payload = payload_for(recorder, on_budget=budget_events.append)
        task = asyncio.create_task(pipeline.generate(payload))
        await entered.wait()
        assert len(model.calls) == 4
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return model, recorder, budget_events

    model, recorder, budget_events = asyncio.run(run())
    assert [item["phase"] for item in model.calls] == ["plan", "compose", "review", "repair"]
    assert [item["outcome"] for item in model.calls] == ["ok", "ok", "ok", "cancelled"]
    assert recorder.deltas == [1, -1, 1, -1, 1, -1, 1, 0]
    final = recorder.final
    assert final["calls"] == 4
    assert final["tokens"] == 120 + 250 + 1300
    assert final["repairs"] == 1
    assert final["repair_calls"] == 1
    assert final["unknown_calls"] == 1
    assert final["repair_unknown_calls"] == 1
    assert budget_events == []


def test_reclaim_counts_prior_usage_and_deadline_and_accumulates(monkeypatch, clock):
    acceptance = ("c",)

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply([static_slot(acceptance)], cost(60, 10))
        if phase == "compose":
            return product_reply(payload, cost(25, 5), html="<div>结果</div>")
        if phase == "review":
            return review_reply("pass", acceptance, cost(12, 2))
        pytest.fail(f"未预期阶段 {phase}")

    def setup(usage, deadline=None):
        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, lambda round_no, cases: uniform_rows(cases))
        recorder = Recorder()
        events = []
        payload = payload_for(recorder, usage=usage, deadline=deadline, on_budget=events.append)
        return model, recorder, events, payload

    model, recorder, events, payload = setup(dict(calls=14, tokens=0, repairs=0))
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in model.calls] == ["plan"]
    assert recorder.final["calls"] == 15
    assert recorder.final["tokens"] == 60
    assert len(events) == 1
    assert (events[0]["phase"], events[0]["reason"]) == ("compose", "calls_exhausted")
    assert events[0]["reserve_tokens"] == review_budget.REVIEW_HOLD_FLOOR

    model, recorder, events, payload = setup(dict(calls=2, tokens=85000, repairs=0))
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in model.calls] == ["plan"]
    assert recorder.final["calls"] == 3
    assert recorder.final["tokens"] == 85060
    assert len(events) == 1
    assert (events[0]["phase"], events[0]["reason"]) == ("compose", "tokens_insufficient")
    assert events[0]["tokens_used"] == 85060
    assert events[0]["reserve_tokens"] == review_budget.REVIEW_HOLD_FLOOR

    model, recorder, events, payload = setup(
        dict(calls=0, tokens=0, repairs=0), deadline=clock.now + 5)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in model.calls] == ["plan"]
    assert model.calls[0]["timeout"] == pytest.approx(5.0)
    assert recorder.final["tokens"] == 60
    assert len(events) == 1
    assert (events[0]["phase"], events[0]["reason"]) == ("compose", "deadline_insufficient")
    assert events[0]["seconds_left"] == 5

    model, recorder, events, payload = setup(dict(calls=2, tokens=100, repairs=0))
    result = asyncio.run(pipeline.generate(payload))
    assert result and result[0]["verification"]["usage"]["tokens"] == 100 + 60 + 25 + 12
    assert result[0]["verification"]["usage"]["calls"] == 5
    assert recorder.events[0][0]["calls"] == 3
    assert recorder.events[0][0]["tokens"] == 100
    assert events == []


def test_observed_review_usage_ratio_inflates_repair_reserve(monkeypatch, clock):
    acceptance = ("c",)
    html = "<div>" + "a" * 3000 + "</div>"
    fixed = "<div>" + "b" * 3000 + "</div>"

    def make_handler():
        state = {"reviews": 0}

        def handler(phase, payload):
            if phase == "plan":
                return plan_reply([static_slot(acceptance)], cost(120, 20))
            if phase == "compose":
                return product_reply(payload, cost(250, 50), html=html)
            if phase == "review":
                state["reviews"] += 1
                if state["reviews"] == 1:
                    return review_reply("fail", acceptance, cost(30000, 100), reason="布局越界")
                return review_reply("pass", acceptance, cost(100, 20))
            if phase == "repair":
                return product_reply(payload, cost(1000, 100), html=fixed)
            pytest.fail(f"未预期阶段 {phase}")

        return state, handler

    def run(initial_tokens=None, collect=None):
        state, handler = make_handler()
        model = FakeModel(handler).install(monkeypatch)
        install_rows(monkeypatch, lambda round_no, cases: uniform_rows(cases))
        recorder = Recorder()
        usage = dict(calls=0, tokens=initial_tokens, repairs=0) if initial_tokens is not None else None
        payload = payload_for(recorder, usage=usage, on_budget=collect)
        try:
            result = asyncio.run(pipeline.generate(payload))
            outcome = "ready"
        except Exception as exc:
            result = exc
            outcome = type(exc).__name__
        return outcome, result, model, recorder

    probe_outcome, probe_result, probe_model, _ = run()
    phases = [item["phase"] for item in probe_model.calls]
    assert probe_outcome == "ready", (probe_outcome, probe_result, phases)
    assert phases == ["plan", "compose", "review", "repair", "review"]
    first_review = probe_model.calls[2]["payload"]
    repair_payload = probe_model.calls[3]["payload"]
    raw_review1 = review_budget.request_estimate("review", first_review)
    ratio = review_budget.observed_ratio(None, raw_review1, 29900, 100)
    assert ratio > 1
    reserve_calibrated = review_budget.projected_review_reserve(
        review_budget.request_bytes(first_review), ratio)
    reserve_floor = review_budget.projected_review_reserve(
        review_budget.request_bytes(first_review), None)
    assert reserve_calibrated > reserve_floor
    predicted_repair = review_budget.request_estimate("repair", repair_payload)
    tokens_before = 120 + 250 + 30000
    initial_max = 100000 - tokens_before - predicted_repair - reserve_calibrated
    assert initial_max > 0

    events = []
    outcome, result, exact_model, exact_recorder = run(initial_max, events.append)
    assert outcome == "ready", (outcome, result, exact_recorder.final)
    assert [item["phase"] for item in exact_model.calls] == phases
    assert result[0]["verification"]["usage"]["tokens"] <= 100000
    assert events == []

    short_events = []
    outcome, result, short_model, short_recorder = run(initial_max + 1, short_events.append)
    assert outcome == "ValueError"
    assert isinstance(result.__cause__, pipeline.BudgetExceeded)
    assert [item["phase"] for item in short_model.calls] == ["plan", "compose", "review"]
    assert short_recorder.final["tokens"] <= 100000
    assert len(short_events) == 1
    event = short_events[0]
    assert (event["phase"], event["reason"]) == ("repair", "tokens_insufficient")
    assert event["estimate_tokens"] == predicted_repair
    assert event["reserve_tokens"] == reserve_calibrated
    uncalibrated_threshold = 100000 - tokens_before - predicted_repair - reserve_floor
    assert uncalibrated_threshold > initial_max + 1


def test_expired_deadline_before_final_review_stops_with_reason(monkeypatch, clock):
    acceptance = ("c",)
    deadline = clock.now + 30.0

    def handler(phase, payload):
        if phase == "plan":
            return plan_reply([static_slot(acceptance)], cost(120, 20))
        if phase == "compose":
            return product_reply(payload, cost(250, 50), html="<div>结果</div>")
        if phase == "review":
            return review_reply("pass", acceptance, cost(100, 20))
        pytest.fail(f"未预期阶段 {phase}")

    def browser_factory(round_no, cases):
        clock.now = deadline
        return uniform_rows(cases)

    model = FakeModel(handler).install(monkeypatch)
    install_rows(monkeypatch, browser_factory)
    recorder = Recorder()
    events = []
    payload = payload_for(recorder, deadline=deadline, on_budget=events.append)
    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(pipeline.generate(payload))
    assert isinstance(caught.value.__cause__, pipeline.BudgetExceeded)
    assert caught.value.__cause__.reason == "deadline_insufficient"
    assert [item["phase"] for item in model.calls] == ["plan", "compose"]
    assert recorder.final["tokens"] == 120 + 250
    assert len(events) == 1
    event = events[0]
    assert event["phase"] == "browser"
    assert event["reason"] == "deadline_insufficient"
    assert event["seconds_left"] == 0
    assert event["calls_used"] == 2
    assert event["reserve_tokens"] == 0


def test_review_payload_projection_drops_redundant_fields_without_losing_evidence(monkeypatch, clock):
    acceptance = ("c",)
    source = {"kind": "diagnosis", "id": "diag-3", "revision": "d" * 64}
    preferences = {"density": "compact", "motion": "reduced"}
    context = {
        "original": "保留原题 " + "原题" * 300,
        "evidence": {"facts": ["事实" * 20]},
        "question": "题面",
    }
    previous = {
        "app_id": 1,
        "version": 1,
        "head_version": 1,
        "parent": None,
        "source": source,
        "title": "旧实验",
        "instruction": "旧指令",
        "favorite": False,
        "created": 1.0,
        "verification": {
            "intent": {
                "goal": "旧目标", "required": ["旧要求"], "excluded": [],
                "data_policy": "exact", "givens": [], "convention": "从零开始",
                "assumptions": [], "supersedes": [],
            },
            "slot": {"required_actions": [], "state_schema": "custom"},
            "oracle": {"scope": "limited", "basis": "observations_only", "case_count": 1, "reference_count": 0},
        },
        "artifact": {
            "html": "<div>" + "x" * 600 + "</div>", "title": "旧实验", "runtime_version": "2",
            "slot_id": "s", "state_schema": "custom", "plan_hash": "p" * 64,
            "snapshot_fields": {"result": {"kind": "number", "meaning": "结果"}},
        },
        "state": {"schema": "custom", "revision": 2, "last_seq": 1,
                  "snapshot": {"result": 1, "note": "状态" * 400}},
    }
    first_html = "<div>" + "a" * 600 + "</div>"
    fixed_html = "<div>" + "b" * 600 + "</div>"
    state = {"reviews": 0, "repairs": 0}

    def handler(phase, payload):
        if phase == "plan":
            slot = static_slot(acceptance)
            slot["required_actions"] = []
            return plan_reply([slot], cost(120, 20), intent={"required": ["增加复位"]})
        if phase == "compose":
            return product_reply(payload, cost(300, 60), html=first_html)
        if phase == "review":
            state["reviews"] += 1
            verdict = "fail" if state["reviews"] == 1 else "pass"
            return review_reply(verdict, acceptance, cost(200, 30),
                                reason="布局不符" if verdict == "fail" else "证据充分")
        if phase == "repair":
            state["repairs"] += 1
            return product_reply(payload, cost(250, 50), html=fixed_html)
        pytest.fail(f"未预期阶段 {phase}")

    model = FakeModel(handler).install(monkeypatch)
    browser_state = install_rows(
        monkeypatch,
        lambda round_no, cases: uniform_rows(cases, trace_bytes=120),
    )
    recorder = Recorder()
    payload = payload_for(
        recorder, instruction="增加复位", context=copy.deepcopy(context),
        preferences=preferences, previous=copy.deepcopy(previous), mode="edit",
        source=source,
    )
    result = asyncio.run(pipeline.generate(payload))
    assert result and result[0]["artifact"]["html"] == fixed_html
    calls = model.calls
    assert [item["phase"] for item in calls] == ["plan", "compose", "review", "repair", "review"]
    by_phase = {item["phase"]: item["payload"] for item in calls}
    plan_payload = by_phase["plan"]
    compose_payload = by_phase["compose"]
    repair_payload = by_phase["repair"]
    reviews = [item["payload"] for item in calls if item["phase"] == "review"]
    for item in calls:
        assert item["payload"]["source"] == {"kind": "diagnosis"}
    assert plan_payload["previous"] == {"title": "旧实验"}
    assert compose_payload["previous"]["artifact"]["html"] == previous["artifact"]["html"]
    assert compose_payload["previous"]["state"] == previous["state"]
    assert repair_payload["previous"]["state"] == previous["state"]
    assert "artifact" not in repair_payload["previous"]
    assert "preferences" not in repair_payload["context"]
    assert "previous_requirements" in repair_payload["context"]

    first_review = reviews[0]
    second_review = reviews[1]
    assert "previous" not in first_review
    assert "preferences" not in first_review["context"]
    assert "evidence_index" not in first_review["context"]
    assert "previous_requirements" not in first_review["context"]
    assert "evidence_refs" not in first_review["slot"]
    assert "evidence_refs" in compose_payload["slot"]
    assert first_review["artifact"]["html"] == first_html
    assert second_review["artifact"]["html"] == fixed_html
    assert first_review["observations"]["cases"] == second_review["observations"]["cases"]
    assert len(first_review["observations"]["runs"]) == 4
    assert first_review["observations"]["runs"][0]["trace"]

    legacy = copy.deepcopy(first_review)
    legacy["previous"] = {"title": "旧实验", "state": previous["state"]}
    legacy["context"] = copy.deepcopy(first_review["context"])
    for key in ("preferences", "evidence_index", "previous_requirements"):
        legacy["context"][key] = copy.deepcopy(plan_payload["context"][key])
    legacy["slot"] = {**copy.deepcopy(first_review["slot"]), "evidence_refs": ["evidence"]}
    legacy["source"] = copy.deepcopy(source)
    assert compact_bytes(first_review) < compact_bytes(legacy)
    assert compact_bytes(first_review) < compact_bytes(legacy) - 1500
    assert first_review["observations"] == legacy["observations"]
    assert first_review["artifact"] == legacy["artifact"]


def test_budget_callback_failure_keeps_budget_exception_attributes(monkeypatch, clock):
    async def hook(event):
        raise RuntimeError("回调失败")

    async def call(self, path, payload, **kwargs):
        pytest.fail("额度不足时不得发送请求")

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    payload = payload_for(usage=dict(calls=1, tokens=99000, repairs=0), on_budget=hook)
    with pytest.raises(pipeline.BudgetExceeded, match="调用预算耗尽") as caught:
        asyncio.run(pipeline.generate(payload))
    assert caught.value.reason == "tokens_insufficient"
    assert caught.value.phase == "plan"
