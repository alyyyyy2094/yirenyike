"""W14 实验路由 pipeline 零付费回归：默认 a 不变、c fail-closed、b 消费反馈并停止。"""
import asyncio

import pytest

from app.core.config import settings
from app.services import visual_pipeline as pipeline
from app.services import visual_w14_contracts as contracts


def _diagnostic(**overrides):
    value = {
        "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
        "code": "control_disabled",
        "stage": "action",
        "step_index": 1,
        "control_index": 0,
        "action": "click",
        "first_divergence": True,
        "snapshot_consistent": True,
        "retryable": True,
    }
    value.update(overrides)
    contracts.validate_browser_diagnostic(value)
    return value


def _feedback(payload, *, stop=False, reason="continue", code=None):
    observation = payload["observation"]
    value = {
        "schema": contracts.AGENT_FEEDBACK_SCHEMA,
        "step_index": observation.get("step_index"),
        "code": code or observation.get("code", "unknown_error"),
        "stage": observation.get("stage", "review"),
        "first_divergence": observation.get("first_divergence", True),
        "snapshot_consistent": observation.get("snapshot_consistent"),
        "previous_fingerprint_changed": None,
        "fingerprint_changed": observation.get("fingerprint_changed"),
        "repeated_diagnostic_count": len(payload["attempts"]),
        "attempt_count": len(payload["attempts"]),
        "remaining": {
            "calls": payload["budget"]["calls_left"],
            "tokens": payload["budget"]["tokens_left"],
            "repairs": payload["budget"]["repairs_left"],
        },
        "stop": stop,
        "reason_code": reason,
    }
    contracts.validate_agent_feedback(value)
    return value


def _static_slot():
    return {
        "id": "s", "state_schema": "v1", "delivery": "static",
        "required_actions": [], "acceptance": [{"id": "a"}],
    }


def _successful_review():
    return {"verdict": "pass", "checks": [{"id": "a", "status": "pass", "reason": "证据一致"}]}


def test_route_c_fails_closed_before_any_model_or_browser_call(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "c")

    async def forbidden(*args, **kwargs):
        pytest.fail("未接线的 C 路由不得调用模型或浏览器")

    monkeypatch.setattr(pipeline.PlanningClient, "_post", forbidden)
    monkeypatch.setattr(pipeline, "inspect_browser", forbidden)
    with pytest.raises(ValueError, match="尚未接线"):
        asyncio.run(pipeline.generate(dict(stu_id=1, instruction="实验", context={})))


def test_route_b_unknown_diagnostic_stops_without_repair_and_records_event(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "b")
    phases, feedback_payloads, events = [], [], []
    browser_calls = []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [_static_slot()]})
        if phase == "compose":
            return dict(html="<div>第一版</div>", runtime_version="2", title="实验",
                        slot_id="s", state_schema="v1", plan_hash=payload["plan_hash"])
        if phase == "loop-feedback":
            feedback_payloads.append(payload)
            return _feedback(payload, stop=True, reason="unknown_evidence", code="unknown_error")
        pytest.fail(f"不应调用阶段 {phase}")

    async def browser(html, cases):
        browser_calls.append(cases)
        return [dict(
            ok=False, matched=False, after="hash", layout={},
            mismatches=[{"key": "x", "expected": 1, "actual": 2}],
        )]

    async def capture(_, event):
        events.append(event)

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.EvidenceIncomplete):
        asyncio.run(pipeline.generate(dict(
            stu_id=1, instruction="实验", context={}, on_evidence=capture,
        )))
    assert phases == ["plan", "compose", "loop-feedback"]
    assert len(browser_calls) == 1
    assert len(feedback_payloads) == 1
    payload = feedback_payloads[0]
    assert payload["attempts"] == []
    assert payload["observation"]["code"] == "unknown_error"
    assert set(payload["budget"]) == {"calls_left", "tokens_left", "repairs_left"}
    assert events[-1]["summary"]["stop_reason"] == "unknown_error"
    assert "loop_feedback" not in str(events[-1]["summary"])


def test_route_b_continues_once_with_feedback_then_stops_on_repeat(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "b")
    phases, feedback_payloads, repair_issues, usage_events = [], [], [], []
    browser_calls = []

    async def account(usage, delta):
        usage_events.append((dict(usage), delta))

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [_static_slot()]},
                        usage={"prompt_tokens": 10, "completion_tokens": 5})
        if phase == "compose":
            return dict(html="<div>第一版</div>", runtime_version="2", title="实验",
                        slot_id="s", state_schema="v1", plan_hash=payload["plan_hash"],
                        usage={"prompt_tokens": 10, "completion_tokens": 5})
        if phase == "loop-feedback":
            feedback_payloads.append(payload)
            if len(feedback_payloads) == 1:
                return _feedback(payload)
            return _feedback(payload, stop=True, reason="repeated_diagnostic")
        if phase == "repair":
            repair_issues.append(payload["issues"])
            return dict(html="<div>第二版已修改</div>", runtime_version="2", title="实验",
                        slot_id="s", state_schema="v1", plan_hash=payload["plan_hash"],
                        usage={"prompt_tokens": 10, "completion_tokens": 5})
        if phase == "review":
            return dict(_successful_review(), usage={"prompt_tokens": 10, "completion_tokens": 5})
        pytest.fail(f"未知阶段 {phase}")

    async def browser(html, cases):
        browser_calls.append((html, cases))
        return [dict(
            ok=False, matched=False, after="hash", layout={},
            mismatches=[{"key": "x", "expected": 1, "actual": 2}],
            diagnostic=_diagnostic(),
        )]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    with pytest.raises(pipeline.EvidenceIncomplete, match="repeated_diagnostic"):
        asyncio.run(pipeline.generate(dict(
            stu_id=1, instruction="实验", context={}, record_usage=account,
        )))
    assert phases == ["plan", "compose", "loop-feedback", "repair", "loop-feedback"]
    assert len(repair_issues) == 1
    attached = repair_issues[0]["loop_feedback"]
    contracts.validate_agent_feedback(attached)
    assert attached["stop"] is False and attached["reason_code"] == "continue"
    assert len(feedback_payloads) == 2
    assert feedback_payloads[0]["attempts"] == []
    assert feedback_payloads[1]["attempts"][0]["diagnostic_code"] == "control_disabled"
    assert feedback_payloads[1]["attempts"][0]["patch_effect"] == "repair"
    assert feedback_payloads[1]["attempts"][0]["fingerprint_changed"] is True
    assert feedback_payloads[1]["observation"]["code"] == "control_disabled"
    assert feedback_payloads[1]["observation"]["fingerprint_changed"] is True
    assert feedback_payloads[1]["budget"]["repairs_left"] == 1
    assert len(browser_calls) == 2
    assert usage_events[-1][0]["repairs"] == 1


def test_route_a_does_not_call_loop_feedback(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "a")
    phases = []

    async def call(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        if phase == "plan":
            return dict(intent={"data_policy": "exact"}, plan={"slots": [_static_slot()]},
                        usage={"prompt_tokens": 10, "completion_tokens": 5})
        if phase == "review":
            return dict(_successful_review(), usage={"prompt_tokens": 10, "completion_tokens": 5})
        if phase == "loop-feedback":
            pytest.fail("默认 A 路径不得调用 W14 反馈端点")
        return dict(html=f"<div>{phase}</div>", runtime_version="2", title="实验",
                    slot_id="s", state_schema="v1", plan_hash=payload["plan_hash"],
                    usage={"prompt_tokens": 10, "completion_tokens": 5})

    async def browser(html, cases):
        return [dict(ok=True, after="hash", layout={})]

    monkeypatch.setattr(pipeline.PlanningClient, "_post", call)
    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    result = asyncio.run(pipeline.generate(dict(stu_id=1, instruction="实验", context={})))
    assert result[0]["slot_id"] == "s"
    assert phases == ["plan", "compose", "review"]
