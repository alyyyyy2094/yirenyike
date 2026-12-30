"""W14 12 任务执行器与零付费清单回放测试；零真实模型/网络/容器。"""
import asyncio
import copy
import json

import pytest

from app.services import visual_w14_contracts as contracts
from tools import visual_w14_paid_manifest as manifest_tool
from tools import visual_w14_paid_run as paid_run


def _manifest():
    return json.loads(manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))


def _small_manifest(tasks):
    return {
        "candidate": {"sha": "a" * 40},
        "fixture": {"sha256": "b" * 64},
        "tasks": copy.deepcopy(tasks),
    }


def test_replay_manifest_consumes_all_twelve_tasks_zero_paid():
    report = asyncio.run(paid_run.replay_manifest())
    assert report["all_ready"] is True
    assert report["started"] == 12 and report["ready"] == 12
    assert report["task_count"] == 12 and report["not_started"] == []
    assert report["real_model_calls"] == 0
    assert report["network_calls"] == 0
    assert report["browser_containers"] == 0
    assert report["totals"]["tokens"] == 0
    assert report["route_groups"]["a"]["ready"] == 4
    assert report["route_groups"]["b"]["ready"] == 4
    assert report["route_groups"]["c"]["ready"] == 4
    assert report["totals"]["unknown_tokens"] is None
    assert all("complete_success" in item and item["complete_success"] is False
               for item in report["tasks"])
    assert all(item["unknown"] is False for item in report["tasks"])
    assert len(report["logs"]) == 12
    for log in report["logs"]:
        contracts.validate_log_record(log)
        assert "html" not in log and "prompt" not in log and "code" not in log
    by_task = {item["task_id"]: item for item in report["tasks"]}
    for task in _manifest()["tasks"]:
        result = by_task[task["task_id"]]
        assert result["status"] == "ready" and result["grading_pending"]
        assert not result["first_success"] and not result["complete_success"]
        if task["route"] == "a":
            assert result["repairs"] == 0 and result["first_ready"] is True
        else:
            assert result["repairs"] == 1 and result["first_ready"] is False
        if task["route"] == "c":
            assert result["w14_arbitration_actions"] == ["repair_page"]
            assert result["calls"] == 3
    assert any(item["route"] == "b" for item in report["tasks"])
    assert report["stop_events"] == []


def test_execute_manifest_enforces_group_and_batch_caps():
    manifest = _manifest()
    group_tasks = [manifest["tasks"][1], next(
        task for task in manifest["tasks"]
        if task["route"] == "b" and task["task_id"] != manifest["tasks"][1]["task_id"]
    )]
    calls = []

    async def group_worker(task, current):
        calls.append(task["task_id"])
        return {"status": "ready", "failure_class": None, "calls": 1, "tokens": 400000,
                "repairs": 0, "supplements": 0, "unknown_tokens": 0,
                "elapsed_ms": 1, "spec_digest": task["spec_digest"],
                "evidence_kinds": ["browser", "review"], "complete_success": True}

    report = asyncio.run(paid_run.execute_manifest(_small_manifest(group_tasks), group_worker, mode="paid"))
    assert report["started"] == 1
    assert len(calls) == 1
    assert report["not_started"] == [group_tasks[1]["task_id"]]
    assert any(event["stop_id"] == "per_group_budget" for event in report["stop_events"])
    for log in report["logs"]:
        contracts.validate_log_record(log)

    batch_tasks = manifest["tasks"][:3]
    batch_calls = []

    async def batch_worker(task, current):
        batch_calls.append(task["task_id"])
        return {"status": "ready", "failure_class": None, "calls": 1, "tokens": 700000,
                "repairs": 0, "supplements": 0, "unknown_tokens": 0,
                "elapsed_ms": 1, "spec_digest": task["spec_digest"],
                "evidence_kinds": ["browser", "review"], "complete_success": True}

    report = asyncio.run(paid_run.execute_manifest(_small_manifest(batch_tasks), batch_worker, mode="paid"))
    assert report["started"] == 2 and len(batch_calls) == 2
    assert report["batch_stop"] == "whole_batch_budget"
    assert report["not_started"] == [batch_tasks[2]["task_id"]]
    assert any(event["stop_id"] == "whole_batch_budget" for event in report["stop_events"])


def test_execute_manifest_stops_c_route_on_binding_mismatch():
    manifest = _manifest()
    c_tasks = [task for task in manifest["tasks"] if task["route"] == "c"][:2]
    tasks = [c_tasks[0], manifest["tasks"][3], c_tasks[1]]
    calls = []

    async def worker(task, current):
        calls.append(task["task_id"])
        if task["route"] == "c":
            return {"status": "failed", "failure_class": "c_binding_mismatch",
                    "stop_route": "c", "calls": 1, "tokens": 10, "repairs": 0,
                    "supplements": 0, "unknown_tokens": 0, "elapsed_ms": 1,
                    "spec_digest": task["spec_digest"], "evidence_kinds": []}
        return {"status": "ready", "failure_class": None, "calls": 1, "tokens": 10,
                "repairs": 0, "supplements": 0, "unknown_tokens": 0, "elapsed_ms": 1,
                "spec_digest": task["spec_digest"], "evidence_kinds": ["browser", "review"],
                "complete_success": True}

    report = asyncio.run(paid_run.execute_manifest(_small_manifest(tasks), worker, mode="paid"))
    assert calls == [tasks[0]["task_id"], tasks[1]["task_id"]]
    assert report["started"] == 2
    assert report["not_started"] == [tasks[2]["task_id"]]
    assert any(event["stop_id"] == "c_binding_mismatch" for event in report["stop_events"])


def test_paid_run_requires_explicit_confirmation_and_pricing_basis():
    async def attempt(**overrides):
        kwargs = {
            "env_file": manifest_tool.DEFAULT_MANIFEST_PATH.with_name("not-used.env"),
            "agent_port": 18081,
            "output_dir": manifest_tool.DEFAULT_MANIFEST_PATH.with_name("unused-output"),
            "pricing_note": "", "execute": False, "confirm_paid_screen": False,
            "accept_unknown_rmb_cost": False,
        }
        kwargs.update(overrides)
        await paid_run.run_paid_manifest(manifest_tool.DEFAULT_MANIFEST_PATH, **kwargs)

    with pytest.raises(ValueError, match="未提供 --execute"):
        asyncio.run(attempt())
    with pytest.raises(ValueError, match="未确认付费筛选"):
        asyncio.run(attempt(execute=True))
    with pytest.raises(ValueError, match="缺少计价口径"):
        asyncio.run(attempt(execute=True, confirm_paid_screen=True))
    with pytest.raises(ValueError, match="人民币费用未知"):
        asyncio.run(attempt(execute=True, confirm_paid_screen=True, pricing_note="按清单公式"))


def test_unsettled_task_stops_next_route():
    tasks = _manifest()["tasks"][:2]

    async def worker(task, manifest):
        return dict(status="failed", failure_class="budget_exhausted", calls=1, tokens=88,
                    unknown=True, unknown_calls=1, inflight=1, unknown_tokens=None)

    report = asyncio.run(paid_run.execute_manifest(_small_manifest(tasks), worker, mode="paid"))
    assert report["started"] == 1 and report["not_started"] == [tasks[1]["task_id"]]
    assert report["batch_stop"] == "unknown_partial"
    assert report["tasks"][0]["inflight"] == report["tasks"][0]["unknown_calls"] == 1
    assert report["totals"]["tokens"] == 88 and report["totals"]["unknown_tokens"] is None


def test_paid_ready_preserves_only_audit_counts_pending_independent_grading(monkeypatch):
    from app.services import visual_pipeline as pipeline
    from app.services.visual_mismatch_audit import build_round_audit

    task = _manifest()["tasks"][0]
    usage = dict(calls=1, tokens=82, repairs=0, supplements=0)

    async def generate(payload, **kwargs):
        await payload["record_usage"](usage, 0)
        for number in (1, 2):
            audit = build_round_audit({}, round_number=number, reference_status="verified",
                                      reference_basis="dynamic_crosscheck", reference_checked=number)
            audit["html"] = "禁止外传"
            await payload["on_evidence"]("slot", {"mismatch_audit": audit})
        return [{"status": "ready", "verification": {"usage": usage}}]

    monkeypatch.setattr(pipeline, "generate", generate)
    report = asyncio.run(paid_run.execute_manifest(_small_manifest([task]), paid_run._paid_worker, mode="paid"))
    result = report["tasks"][0]
    assert result["first_ready"] and result["grading_pending"]
    assert not result["first_success"] and not result["complete_success"]
    assert [item["verified_case_count"] for item in result["audit_rounds"]] == [1, 2]
    assert "禁止外传" not in json.dumps(report, ensure_ascii=False)
    assert paid_run._audit_counts({"mismatch_audit": {"reference": {}}}) is None


@pytest.mark.parametrize("category,unknown,stop", [
    ("MODEL_INCOMPLETE", 0, "model_response_rejected"),
    ("MODEL_EMPTY_OUTPUT", 0, "model_response_rejected"),
    ("MODEL_RESPONSE_INVALID", 1, "unknown_partial"),
    ("MODEL_TIMEOUT", 1, "infrastructure_event"),
])
def test_paid_failure_receipt_keeps_cost_and_stops(monkeypatch, category, unknown, stop):
    from fastapi import HTTPException
    from app.services import visual_pipeline as pipeline

    async def generate(payload, **kwargs):
        usage = dict(calls=3, tokens=40303, repairs=0, supplements=0, unknown_calls=unknown)
        await payload["record_usage"](dict(calls=3, tokens=11545), 1)
        detail = dict(category=category, timeout_stage="read", private="不可外传")
        await payload["record_failure_usage"](usage, -1, dict(phase="compose", **detail))
        exc = HTTPException(503, "不可外传")
        exc.visual_failure = detail
        raise exc

    monkeypatch.setattr(pipeline, "generate", generate)
    report = asyncio.run(paid_run.execute_manifest(
        _small_manifest(_manifest()["tasks"][:2]), paid_run._paid_worker, mode="paid"))
    assert report["started"] == 1 and report["batch_stop"] == stop
    assert report["totals"]["tokens"] == 40303
    assert report["totals"]["unknown_tokens"] == (None if unknown else 0)
    assert report["tasks"][0]["failure_stage"] == "compose"
    assert report["tasks"][0]["inflight"] == 0
    assert report["logs"][0]["message_code"] == ("model_timeout_read" if category == "MODEL_TIMEOUT" else category.lower())
    assert "不可外传" not in json.dumps(report, ensure_ascii=False)


@pytest.mark.parametrize("finish,content,output,code", [
    ("length", "", 24576, "model_incomplete"),
    ("stop", "", 24576, "model_empty_output"),
    ("stop", "{}", 24576, "model_response_invalid"),
    ("length", "", None, "model_incomplete"),
])
def test_model_receipt_path(monkeypatch, finish, content, output, code):
    """模拟供应商回包，跨 Agent、后端与付费执行器核对同额不同因和部分用量。"""
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import httpx
    from pydantic import SecretStr
    from app.services import planning_client

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agents" / "learning_agent"))
    from learning_agent.llm_planning import DeepSeekTransport, SharedModelClient
    from learning_agent.service import create_app
    from learning_agent.settings import ModelSettings

    receipts = []
    original = DeepSeekTransport.complete

    async def observed(*args, **kwargs):
        return await paid_run.observe_model_call(original, receipts.append, *args, **kwargs)

    monkeypatch.setattr(DeepSeekTransport, "complete", observed)
    token = SecretStr("offline-only")
    monkeypatch.setattr(planning_client, "settings", SimpleNamespace(
        AGENTARTS_WORKSPACE_RUNTIME=False, PLANNING_AGENT_URL="http://offline-agent",
        AI_SERVICE_TOKEN=token.get_secret_value(), PLANNING_AGENT_SIGNING_SECRET=SecretStr(""),
        PLANNING_AGENT_CONNECT_TIMEOUT_SECONDS=1))
    calls = []

    def provider(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=dict(
            choices=[dict(finish_reason=finish, message=dict(content=content))],
            usage=dict(prompt_tokens=4182, completion_tokens=output)))

    async def run():
        app = create_app(ModelSettings(api_key=SecretStr("offline")), token)
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream, (
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app))
        ) as client:
            monkeypatch.setattr(SharedModelClient, "get", AsyncMock(return_value=upstream))
            monkeypatch.setattr(planning_client, "_shared_client", client)
            return await paid_run.execute_manifest(
                _small_manifest(_manifest()["tasks"][:2]), paid_run._paid_worker, mode="paid")

    report = asyncio.run(run())
    assert len(calls) == report["started"] == 1
    assert receipts == [dict(status=code.upper(), prompt_tokens=4182, completion_tokens=output,
                             total=None if output is None else 28758)]
    assert report["logs"][0]["message_code"] == code
    task = report["tasks"][0]
    assert task["failure_stage"] == "plan"
    assert task["phase_usage"] == {"plan": dict(
        calls=1, known_prompt_tokens=4182, known_completion_tokens=output or 0,
        unknown_calls=int(output is None))}
    assert task["tokens"] == report["totals"]["tokens"] == 4182 + (output or 0)
    assert report["batch_stop"] == ("unknown_partial" if output is None else "model_response_rejected")


def test_model_receipt_normal_return_and_interruption():
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch
    import sys

    receipts = []
    result = SimpleNamespace(prompt_tokens=3, completion_tokens=5, content="正文")
    root = Path(__file__).resolve().parents[2] / "agents" / "learning_agent"
    with patch.object(sys, "path", [str(root), *sys.path]):
        assert asyncio.run(paid_run.observe_model_call(AsyncMock(return_value=result), receipts.append)) is result
        for error in (TimeoutError, asyncio.CancelledError):
            with pytest.raises(error):
                asyncio.run(paid_run.observe_model_call(AsyncMock(side_effect=error), receipts.append))
    assert receipts[0] == dict(status="RETURNED", prompt_tokens=3, completion_tokens=5, total=8)
    assert receipts[1:] == [dict(status="UNKNOWN", prompt_tokens=None, completion_tokens=None, total=None)] * 2
