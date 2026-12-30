"""W14 12 任务付费筛选执行器与零付费清单回放。

`replay` 用固定模型替身、合成浏览器和真实 visual_pipeline.generate 消费冻结清单，
零真实模型/网络/容器调用；`run --execute --confirm-paid-screen` 才进入真实执行，
每任务按清单选择路由与请求，严格按单题/每组/整批预算与停止条件留痕。
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools import visual_w14_paid_manifest as manifest_tool

REPLAY_SCHEMA = "visual_w14_experiment_replay.v1"
RUN_SCHEMA = "visual_w14_experiment_run.v1"
LOG_SCHEMA = "visual_w14_experiment_task.v1"
MODEL_PHASES = ("plan", "plan_check", "compose", "tests", "reference", "recount", "review", "repair")
TASK_CALL_CAP = 16
TASK_TOKEN_CAP = 100000
TASK_REPAIR_CAP = 2
GROUP_CALL_CAP = 64
GROUP_TOKEN_CAP = 400000
BATCH_CALL_CAP = 192
BATCH_TOKEN_CAP = 1200000


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _safe_int(value: Any, default: int = 0) -> int:
    if type(value) is int and value >= 0:
        return value
    return default


def _failure_code(exc: Exception, base: str) -> str:
    for attr in ("reason", "category", "contract_detail"):
        detail = getattr(exc, attr, None)
        if (isinstance(detail, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,32}", detail)
                and detail not in {"unknown", "none"}):
            return f"{base}:{detail}"
    return base


async def observe_model_call(complete, save_receipt, /, *args, **kwargs):
    """供隔离 Agent 的独立计数旁路使用。异常照常抛出，不重试、不保存正文。"""
    from learning_agent.llm_planning import ModelOutputRejected

    def record(source, status):
        counts = {}
        for key in ("prompt_tokens", "completion_tokens"):
            n = getattr(source, key, None)
            counts[key] = n if type(n) is int and 0 <= n <= 2**53 - 1 else None
        total = None if None in counts.values() else sum(counts.values()) or None
        save_receipt(dict(status=status, total=total, **counts))

    try:
        result = await complete(*args, **kwargs)
    except ModelOutputRejected as exc:
        code = exc.code if exc.code in (
            "MODEL_INCOMPLETE", "MODEL_EMPTY_OUTPUT", "MODEL_RESPONSE_INVALID"
        ) else "MODEL_REJECTED"
        record(exc, code)
        raise
    except (Exception, asyncio.CancelledError):
        record(None, "UNKNOWN")
        raise
    record(result, "RETURNED")
    return result


def _normalise_usage(usage: Any) -> dict[str, int | None]:
    if type(usage) is not dict:
        usage = {}
    unknown = usage.get("unknown_tokens", usage.get("uncertain_tokens"))
    if type(unknown) is not int or unknown < 0:
        unknown = None
    return {
        "calls": _safe_int(usage.get("calls")),
        "tokens": _safe_int(usage.get("tokens")),
        "repairs": _safe_int(usage.get("repairs")),
        "supplements": _safe_int(usage.get("supplements")),
        "unknown_tokens": unknown,
    }


def _empty_outcome() -> dict[str, Any]:
    return {
        "status": "failed",
        "failure_class": "unknown",
        "stage": None,
        "message_code": None,
        "fault": None,
        "action": None,
        "calls": 0,
        "tokens": 0,
        "repairs": 0,
        "supplements": 0,
        "unknown_tokens": None,
        "elapsed_ms": 0,
        "digest": None,
        "evidence_kinds": [],
        "reference_coverage": None,
        "arbitration_actions": [],
        "stop_route": None,
    }


def _make_task_log(manifest: dict[str, Any], task: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    log = {
        "schema": LOG_SCHEMA,
        "batch_id": f"w14-paid-{manifest['candidate']['sha'][:12]}",
        "suite": "paid_screening",
        "candidate_sha": manifest["candidate"]["sha"],
        "source": task["request"]["source"]["kind"],
        "topic": task["topic_id"],
        "task_id": task["task_id"],
        "status": outcome["status"],
        "failure_class": outcome.get("failure_class"),
        "fault": outcome.get("fault"),
        "action": outcome.get("action"),
        "stage": outcome.get("stage"),
        "message_code": outcome.get("message_code"),
        "calls": outcome["calls"],
        "tokens": outcome["tokens"],
        "unknown_tokens": outcome.get("unknown_tokens"),
        "repairs": outcome["repairs"],
        "supplements": outcome["supplements"],
        "elapsed_ms": outcome["elapsed_ms"],
        "digest": outcome.get("digest"),
        "spec_digest": task.get("spec_digest"),
        "evidence_kinds": list(outcome.get("evidence_kinds") or []),
    }
    log = {key: value for key, value in log.items() if value is not None}
    return log


def _audit_counts(event):
    """仅保留独立参考范围与浏览器计数，不记录题面、页面或快照。"""
    from app.services.visual_mismatch_audit import REFERENCE_BASES, REFERENCE_STATUSES

    audit = event.get("mismatch_audit")
    if not isinstance(audit, dict) or not isinstance(audit.get("reference"), dict):
        return None
    ref = audit["reference"]
    counts = {key: audit.get(key) for key in (
        "round", "case_count", "run_count", "failed_runs", "difference_count")}
    counts["verified_case_count"] = ref.get("verified_case_count")
    if (any(type(n) is not int or n < 0 for n in counts.values())
            or ref.get("status") not in REFERENCE_STATUSES or ref.get("basis") not in REFERENCE_BASES
            or type(audit.get("truncated")) is not bool):
        return None
    return dict(counts, status=ref["status"], basis=ref["basis"], truncated=audit["truncated"])


def _make_task_result(task: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": task["task_id"],
        "order": task["order"],
        "topic_id": task["topic_id"],
        "route": task["route"],
        "status": outcome["status"],
        # 自动执行只能证明页面就绪，完整成功由独立判分另行确认。
        "first_ready": outcome["status"] == "ready" and outcome["repairs"] == 0,
        "first_success": False,
        "complete_success": False,
        "grading_pending": outcome["status"] == "ready",
        "audit_rounds": outcome.get("audit_rounds", []),
        "phase_usage": outcome.get("phase_usage", {}),
        "failure_stage": outcome.get("stage"),
        "failure_category": outcome.get("failure_class"),
        "attribution": outcome.get("fault") or outcome.get("action"),
        "misreject": bool(outcome.get("misreject", False)),
        "wrong_release": bool(outcome.get("wrong_release", False)),
        "unknown": bool(outcome.get("unknown", False)),
        "repairs": outcome["repairs"],
        "calls": outcome["calls"],
        "tokens": outcome["tokens"],
        "unknown_tokens": outcome.get("unknown_tokens"),
        "seconds": round(outcome["elapsed_ms"] / 1000, 3),
        "reference_coverage": outcome.get("reference_coverage"),
        "w14_arbitration_actions": list(outcome.get("arbitration_actions") or []),
    }


def _route_totals() -> dict[str, dict[str, int]]:
    return {route: {"tasks": 0, "ready": 0, "calls": 0, "tokens": 0, "repairs": 0}
            for route in ("a", "b", "c")}


async def execute_manifest(manifest: dict[str, Any], worker: Any, *, mode: str) -> dict[str, Any]:
    """按清单顺序执行任务；共享预算/停止条件/白名单日志，worker 只返回固定字段。"""
    # 运行时延迟导入契约校验，避免工具导入阶段加载配置。
    from app.services import visual_w14_contracts as contracts

    started_at = datetime.now(timezone.utc).isoformat()
    totals: dict[str, Any] = {"calls": 0, "tokens": 0, "repairs": 0, "unknown_tokens": 0}
    unknown_token_seen = False
    groups = _route_totals()
    results: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    stop_events: list[dict[str, Any]] = []
    not_started: list[str] = []
    stopped_routes: set[str] = set()
    batch_stop: str | None = None
    tasks = manifest["tasks"]
    for task in tasks:
        route = task["route"]
        if batch_stop is not None:
            not_started.append(task["task_id"])
            continue
        if route in stopped_routes:
            not_started.append(task["task_id"])
            continue
        if groups[route]["calls"] >= GROUP_CALL_CAP or groups[route]["tokens"] >= GROUP_TOKEN_CAP:
            stopped_routes.add(route)
            stop_events.append({"stop_id": "per_group_budget", "route": route,
                                "task_id": None, "order": len(results) + 1})
            not_started.append(task["task_id"])
            continue
        outcome = await worker(task, manifest)
        usage = _normalise_usage({
            "calls": outcome.get("calls"),
            "tokens": outcome.get("tokens"),
            "repairs": outcome.get("repairs"),
            "supplements": outcome.get("supplements"),
            "unknown_tokens": outcome.get("unknown_tokens"),
        })
        outcome = {**_empty_outcome(), **outcome, **usage}
        if outcome.get("failure_class") == "infrastructure_error":
            outcome["status"] = "infrastructure_event"
        result = _make_task_result(task, outcome)
        if mode == "paid":
            result.update(inflight=outcome.get("inflight", 0), unknown_calls=outcome.get("unknown_calls", 0))
            if outcome["status"] == "infrastructure_event":
                batch_stop = "infrastructure_event"
            elif outcome["unknown_tokens"] is None or result["unknown"] or result["inflight"] or result["unknown_calls"]:
                batch_stop = "unknown_partial"
            elif outcome.get("message_code") in ("model_incomplete", "model_empty_output", "model_response_invalid"):
                batch_stop = "model_response_rejected"
            elif outcome["failure_class"] == "budget_exhausted":
                batch_stop = "per_task_budget"
            elif outcome["repairs"] and outcome["status"] == "failed":
                batch_stop = "no_retry_replacement"
            if batch_stop:
                stop_events.append({"stop_id": batch_stop, "route": route,
                                    "task_id": task["task_id"], "order": task["order"]})
        results.append(result)
        log = _make_task_log(manifest, task, outcome)
        contracts.validate_log_record(log)
        logs.append(log)
        groups[route]["tasks"] += 1
        if outcome["status"] == "ready":
            groups[route]["ready"] += 1
        for key in ("calls", "tokens", "repairs"):
            totals[key] += outcome[key]
            groups[route][key] += outcome[key]
        if type(outcome["unknown_tokens"]) is int:
            totals["unknown_tokens"] += outcome["unknown_tokens"]
        else:
            unknown_token_seen = True
        if outcome.get("stop_route"):
            stopped_routes.add(outcome["stop_route"])
            stop_events.append({"stop_id": "c_binding_mismatch", "route": outcome["stop_route"],
                                "task_id": task["task_id"], "order": task["order"]})
        if outcome["failure_class"] == "safety_stop":
            stopped_routes.add(route)
            stop_events.append({"stop_id": "safety_stop", "route": route,
                                "task_id": task["task_id"], "order": task["order"]})
        if groups[route]["calls"] >= GROUP_CALL_CAP or groups[route]["tokens"] >= GROUP_TOKEN_CAP:
            stopped_routes.add(route)
            stop_events.append({"stop_id": "per_group_budget", "route": route,
                                "task_id": task["task_id"], "order": task["order"]})
        if totals["calls"] >= BATCH_CALL_CAP or totals["tokens"] >= BATCH_TOKEN_CAP:
            batch_stop = "whole_batch_budget"
            stop_events.append({"stop_id": "whole_batch_budget", "route": None,
                                "task_id": task["task_id"], "order": task["order"]})
    if unknown_token_seen:
        totals["unknown_tokens"] = None
    ready_count = sum(1 for item in results if item["status"] == "ready")
    summary = {
        "schema": REPLAY_SCHEMA if mode == "replay" else RUN_SCHEMA,
        "mode": mode,
        "started_at": started_at,
        "manifest_sha256": _sha256_bytes(manifest_tool.DEFAULT_MANIFEST_PATH.read_bytes()),
        "candidate_sha": manifest["candidate"]["sha"],
        "fixture_sha256": manifest["fixture"]["sha256"],
        "task_count": len(tasks),
        "started": len(results),
        "not_started": not_started,
        "ready": ready_count,
        "all_ready": len(results) == len(tasks) and ready_count == len(tasks),
        "route_groups": groups,
        "totals": totals,
        "stop_events": stop_events,
        "batch_stop": batch_stop,
        "tasks": results,
        "logs": logs,
    }
    if mode == "replay":
        summary.update({
            "real_model_calls": 0,
            "network_calls": 0,
            "browser_containers": 0,
            "synthetic_model_steps": sum(item["calls"] for item in results),
        })
    return summary


def _ensure_replay_env() -> None:
    os.environ.setdefault("DEBUG", "true")
    os.environ.setdefault("AI_SERVICE_URL", "http://127.0.0.1:8001")
    os.environ.setdefault("AI_SERVICE_TOKEN", "w14replay-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("SERVICE_TOKEN", "w14replay-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("JWT_SECRET_KEY", "w14replay-jwt-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("PLANNING_AGENT_URL", "http://127.0.0.1:18081")


def _fake_feedback(payload: dict[str, Any]) -> dict[str, Any]:
    from app.services import visual_w14_contracts as contracts

    observation = payload.get("observation") or {}
    attempts = payload.get("attempts") if isinstance(payload.get("attempts"), list) else []
    budget = payload.get("budget") if isinstance(payload.get("budget"), dict) else {}
    value = {
        "schema": contracts.AGENT_FEEDBACK_SCHEMA,
        "step_index": observation.get("step_index"),
        "code": observation.get("code", "unknown_error"),
        "stage": observation.get("stage", "review"),
        "first_divergence": observation.get("first_divergence", True),
        "snapshot_consistent": observation.get("snapshot_consistent"),
        "previous_fingerprint_changed": None,
        "fingerprint_changed": observation.get("fingerprint_changed"),
        "repeated_diagnostic_count": len(attempts),
        "attempt_count": len(attempts),
        "remaining": {
            "calls": budget.get("calls_left", 0),
            "tokens": budget.get("tokens_left", 0),
            "repairs": budget.get("repairs_left", 0),
        },
        "stop": False,
        "reason_code": "continue",
    }
    contracts.validate_agent_feedback(value)
    return value


async def _replay_worker(task: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    _ensure_replay_env()
    from app.core.config import settings
    from app.services import visual_pipeline as pipeline
    from app.services import visual_w14_contracts as contracts

    route = task["route"]
    request = copy.deepcopy(task["request"])
    context = request.get("context") or {}
    contract = context.get("experiment_contract") if isinstance(context, dict) else None
    if route == "c":
        if not isinstance(contract, dict):
            raise ValueError("C 回放请求缺少实验契约")
        initial = copy.deepcopy(contract["initial_snapshot"])
        product_fields = copy.deepcopy(contract["snapshot_fields"])
    else:
        initial = {"items": [], "size": 0}
        product_fields = {
            "items": {"kind": "array", "item_kind": "string", "meaning": "当前元素"},
            "size": {"kind": "number", "meaning": "当前长度"},
        }
    html_first = "<div><button id='go'>点击</button></div>"
    html_fixed = "<div data-fixed='1'><button id='go'>点击</button></div>"
    state: dict[str, Any] = {"contexts": {}, "usage": {}, "events": []}

    def product(payload: dict[str, Any], html: str) -> dict[str, Any]:
        return {
            "slot_id": payload["slot"]["id"],
            "title": task["topic"],
            "plan_hash": payload.get("plan_hash", ""),
            "state_schema": "custom",
            "runtime_version": "2",
            "html": html,
            "snapshot_fields": copy.deepcopy(product_fields),
            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
        }

    async def fake_post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        if path.startswith("/visual-apps/"):
            state["contexts"][phase] = copy.deepcopy(payload.get("context"))
        if phase == "plan":
            return {
                "intent": {
                    "goal": task["topic"], "required": ["基本操作"], "excluded": [],
                    "data_policy": "exact", "givens": [], "convention": "按题设约定",
                    "assumptions": [], "supersedes": [],
                },
                "plan": {"slots": [{
                    "id": "s1", "section_id": "main", "delivery": "canvas",
                    "form": task["topic"], "required_actions": ["点击"],
                    "acceptance": [{"id": "a", "check": "检查实验状态"}],
                    "evidence_refs": [], "state_schema": "custom", "risk": "low",
                }]},
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }
        if phase == "compose":
            return product(payload, html_first)
        if phase == "tests":
            if route == "c":
                raise AssertionError("固定规格不应调用模型编写测试")
            expected = {"items": copy.deepcopy(initial.get("items", [])), "size": 0}
            cases = [{
                "name": "basic-case",
                "steps": [{"action": "click", "selector": "#go", "value": ""}],
                "expected": expected,
            }]
            return {"cases": cases, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
        if phase == "loop-feedback":
            return _fake_feedback(payload)
        if phase == "repair":
            return product(payload, html_fixed)
        if phase == "review":
            return {
                "verdict": "pass",
                "checks": [{"id": item["id"], "status": "pass", "reason": "回放一致"}
                           for item in payload["slot"]["acceptance"]],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }
        raise ValueError("回放遇到未知阶段")

    def diagnostic() -> dict[str, Any]:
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
        contracts.validate_browser_diagnostic(value)
        return value

    async def fake_browser(html: str, cases: Any):
        if cases is None:
            return {"controls": [{"id": "go"}], "initial": copy.deepcopy(initial)}
        fixed = "data-fixed" in html
        rows = []
        for width in (960, 360, 390, 768):
            for case in cases:
                name = case["name"]
                expected = case["expected"]
                if route == "a" or fixed:
                    rows.append({
                        "name": name, "width": width, "ok": True, "matched": True,
                        "after": "b" * 64, "layout": {}, "mismatches": [],
                    })
                else:
                    key = next(iter(expected))
                    expected_text = json.dumps(expected[key], ensure_ascii=False)
                    rows.append({
                        "name": name, "width": width, "ok": False, "matched": False,
                        "after": "a" * 64, "layout": {},
                        "mismatches": [{
                            "index": len(case["steps"]), "key": key, "expected": expected_text,
                            "actual": json.dumps("__wrong__"),
                        }],
                        "diagnostic": diagnostic(),
                    })
        return rows

    async def record_usage(current, delta):
        if isinstance(current, dict):
            state["usage"] = copy.deepcopy(current)

    async def capture_evidence(slot_id, event):
        if isinstance(event, dict):
            summary = event.get("summary") if isinstance(event.get("summary"), dict) else {}
            arbitration = event.get("w14_arbitration") if isinstance(event.get("w14_arbitration"), dict) else None
            state["events"].append({
                "audit": _audit_counts(event),
                "stop_reason": summary.get("stop_reason"),
                "arbitration": copy.deepcopy(arbitration) if arbitration else None,
            })

    async def on_discovery(slot_id, event):
        state["discovery"] = copy.deepcopy(event)

    async def on_budget(event):
        state["budget"] = copy.deepcopy(event)

    original_post = pipeline.PlanningClient._post
    original_browser = pipeline.inspect_browser
    original_route = settings.VISUAL_EXPERIMENT_ROUTE
    started = time.monotonic()
    outcome = _empty_outcome()
    try:
        settings.VISUAL_EXPERIMENT_ROUTE = route
        pipeline.PlanningClient._post = fake_post
        pipeline.inspect_browser = fake_browser
        payload = copy.deepcopy(request)
        payload.update(
            record_usage=record_usage, on_evidence=capture_evidence,
            on_discovery=on_discovery, on_budget=on_budget,
        )
        rows = await asyncio.wait_for(pipeline.generate(payload), 620)
        status = "ready" if rows and all(isinstance(row, dict) and row.get("status", "ready") == "ready" for row in rows) else "degraded"
        verification = rows[0].get("verification", {}) if rows and isinstance(rows[0], dict) else {}
        usage = _normalise_usage(verification.get("usage") or state["usage"])
        w14 = verification.get("w14_experiment") if isinstance(verification.get("w14_experiment"), dict) else None
        arbitrations = w14.get("arbitrations", []) if w14 else []
        actions = [item.get("action") for item in arbitrations if isinstance(item, dict)]
        faults = [item.get("fault") for item in arbitrations if isinstance(item, dict)]
        contexts = state["contexts"]
        if route == "c":
            if set(contexts) != {"compose", "repair", "review"}:
                raise AssertionError("固定规格回放阶段不一致")
            for phase in ("compose", "repair"):
                if contexts[phase].get("experiment_contract") != contract:
                    raise AssertionError("C 契约未进入阶段上下文")
            if "experiment_contract" in (contexts.get("review") or {}):
                raise AssertionError("review 不应携带实验契约")
            if w14 is None or not w14.get("all_hold") or not actions:
                raise AssertionError("C 回放未产生仲裁审计")
        else:
            if any("experiment_contract" in (phase_context or {}) for phase_context in contexts.values()
                   if isinstance(phase_context, dict)):
                raise AssertionError("A/B 不应携带实验契约")
        outcome.update({
            "status": status,
            "failure_class": None,
            "calls": usage["calls"],
            "tokens": usage["tokens"],
            "repairs": usage["repairs"],
            "supplements": usage["supplements"],
            "unknown_tokens": usage["unknown_tokens"],
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "digest": verification.get("digest"),
            "spec_digest": task["spec_digest"],
            "evidence_kinds": ["browser", "review", "w14_contract"] if route == "c" else ["browser", "review"],
            "reference_coverage": (verification.get("reference_coverage") or {}).get("status")
            if isinstance(verification.get("reference_coverage"), dict) else None,
            "arbitration_actions": actions,
            "expected_arbitration": ({"actions": actions, "faults": faults, "all_hold": w14.get("all_hold")}
                                     if w14 else None),
        })
    except asyncio.TimeoutError:
        outcome.update({"status": "failed", "failure_class": "infrastructure_error",
                        "message_code": "timeout",
                        "elapsed_ms": int((time.monotonic() - started) * 1000)})
    except Exception as exc:
        usage = _normalise_usage(state.get("usage"))
        cls = type(exc).__name__
        message = str(exc)
        failure_class = "unknown"
        message_code = cls.lower()[:64]
        stop_route = None
        if cls == "BudgetExceeded":
            failure_class = "budget_exhausted"
            message_code = getattr(exc, "reason", "budget_insufficient")
        elif cls == "EvidenceIncomplete":
            failure_class = "evidence_incomplete"
            if "W14 仲裁动作" in message:
                failure_class = "arbitration_stop"
            elif "语义用例绑定不完整" in message:
                failure_class = "c_binding_mismatch"
                stop_route = "c"
            message_code = failure_class
        elif cls in {"VerificationUnavailable", "TimeoutError", "ConnectError", "HTTPException"}:
            failure_class = "infrastructure_error"
            message_code = "verification_unavailable" if cls == "VerificationUnavailable" else "infrastructure_error"
        elif cls in {"RegressionBlocked", "OracleConflict", "ReferenceConflict", "RepeatedArtifact",
                     "ActionFailure", "InvalidVisualOutput", "ValueError"}:
            failure_class = "invalid_output" if cls == "InvalidVisualOutput" else "pipeline_stop"
            message_code = _failure_code(exc, cls.lower()[:64])
        last_arb = None
        for event in reversed(state["events"]):
            if event.get("arbitration"):
                last_arb = event["arbitration"]
                break
        outcome.update({
            "status": "infrastructure_event" if failure_class == "infrastructure_error" else "failed",
            "failure_class": failure_class,
            "stage": getattr(exc, "phase", None),
            "message_code": message_code,
            "fault": last_arb.get("fault") if last_arb else None,
            "action": last_arb.get("action") if last_arb else None,
            "calls": usage["calls"],
            "tokens": usage["tokens"],
            "repairs": usage["repairs"],
            "supplements": usage["supplements"],
            "unknown_tokens": usage["unknown_tokens"],
            "unknown": failure_class == "infrastructure_error",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "spec_digest": task["spec_digest"],
            "evidence_kinds": ["browser", "review"] if state["contexts"] else [],
            "arbitration_actions": [last_arb.get("action")] if last_arb and last_arb.get("action") else [],
            "stop_route": stop_route,
        })
    finally:
        pipeline.PlanningClient._post = original_post
        pipeline.inspect_browser = original_browser
        settings.VISUAL_EXPERIMENT_ROUTE = original_route
    outcome["audit_rounds"] = [e["audit"] for e in state["events"] if e.get("audit")]
    return outcome


async def replay_manifest(manifest_path: Path = manifest_tool.DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    _ensure_replay_env()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = manifest_tool.validate_manifest(manifest)
    if errors:
        raise ValueError("清单校验未通过：" + ",".join(errors[:5]))
    summary = await execute_manifest(manifest, _replay_worker, mode="replay")
    summary["manifest_path"] = str(manifest_path)
    return summary


def _configure_paid_env(env_file: Path, agent_port: int) -> dict[str, str]:
    if not env_file.is_file():
        raise ValueError("Agent 配置文件不存在")
    try:
        from dotenv import dotenv_values
    except ImportError:
        raise ValueError("缺少 dotenv 依赖") from None
    values = dotenv_values(env_file, interpolate=False)
    token = values.get("PLANNING_SERVICE_TOKEN")
    if not isinstance(token, str) or len(token) < 8:
        raise ValueError("Agent 服务令牌缺失")
    os.environ.update(
        DEBUG="true",
        AI_SERVICE_URL=os.environ.get("AI_SERVICE_URL", "http://127.0.0.1:8001"),
        AI_SERVICE_TOKEN=token,
        SERVICE_TOKEN=token,
        PLANNING_AGENT_URL=f"http://127.0.0.1:{agent_port}",
        JWT_SECRET_KEY=os.environ.get("JWT_SECRET_KEY", "local-w14-paid-jwt-secret-key-32chars"),
    )
    model = str(values.get("DEEPSEEK_MODEL") or "deepseek-flash")
    if model != manifest_tool.MODEL_NAME:
        raise ValueError("Agent 实际模型与清单不一致")
    return {"model": model, "agent_port": str(agent_port)}


async def _paid_worker(task: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    from app.core.config import settings
    from app.services import visual_pipeline as pipeline
    from app.services import visual_w14_contracts as contracts

    route = task["route"]
    started = time.monotonic()
    usage_holder: dict[str, Any] = {}
    state: dict[str, Any] = {"events": [], "discovery": None, "budget": None}

    async def record_usage(current, delta):
        if isinstance(current, dict):
            inflight = usage_holder.get("inflight", 0) + delta
            usage_holder.clear()
            usage_holder.update(copy.deepcopy(current))
            usage_holder["inflight"] = inflight
            state.pop("failure_stage", None)

    async def record_failure_usage(current, delta, detail):
        await record_usage(current, delta)
        if detail.get("phase") in MODEL_PHASES:
            state["failure_stage"] = detail["phase"]

    async def capture_evidence(slot_id, event):
        if isinstance(event, dict):
            summary = event.get("summary") if isinstance(event.get("summary"), dict) else {}
            arbitration = event.get("w14_arbitration") if isinstance(event.get("w14_arbitration"), dict) else None
            compact = {
                "audit": _audit_counts(event),
                "stop_reason": summary.get("stop_reason"),
                "arbitration": ({key: arbitration.get(key) for key in ("fault", "action", "reason_code")}
                                if arbitration else None),
            }
            state["events"].append(compact)

    async def on_discovery(slot_id, event):
        if isinstance(event, dict):
            state["discovery"] = {"status": event.get("status")}

    async def on_budget(event):
        state["budget"] = copy.deepcopy(event)

    payload = copy.deepcopy(task["request"])
    payload.update(
        record_failure_usage=record_failure_usage,
        record_usage=record_usage, on_evidence=capture_evidence,
        on_discovery=on_discovery, on_budget=on_budget,
    )
    original_route = settings.VISUAL_EXPERIMENT_ROUTE
    outcome = _empty_outcome()
    try:
        settings.VISUAL_EXPERIMENT_ROUTE = route
        rows = await asyncio.wait_for(pipeline.generate(payload, strict_experiment=True), 620)
        verification = rows[0].get("verification", {}) if rows and isinstance(rows[0], dict) else {}
        usage = _normalise_usage(verification.get("usage") or usage_holder)
        status = "ready" if rows and all(isinstance(row, dict) and row.get("status", "ready") == "ready" for row in rows) else "degraded"
        w14 = verification.get("w14_experiment") if isinstance(verification.get("w14_experiment"), dict) else None
        actions = [item.get("action") for item in (w14 or {}).get("arbitrations", [])
                   if isinstance(item, dict)]
        coverage = verification.get("reference_coverage")
        outcome.update({
            "status": status,
            "failure_class": None,
            "calls": usage["calls"],
            "tokens": usage["tokens"],
            "repairs": usage["repairs"],
            "supplements": usage["supplements"],
            "unknown_tokens": usage["unknown_tokens"],
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "digest": verification.get("digest"),
            "spec_digest": task["spec_digest"],
            "evidence_kinds": ["browser", "review", "w14_contract"] if route == "c" else ["browser", "review"],
            "reference_coverage": coverage.get("status") if isinstance(coverage, dict) else None,
            "arbitration_actions": actions,
        })
    except asyncio.TimeoutError:
        usage = _normalise_usage(usage_holder)
        outcome.update({
            "status": "infrastructure_event", "failure_class": "infrastructure_error",
            "message_code": "timeout", "calls": usage["calls"], "tokens": usage["tokens"],
            "repairs": usage["repairs"], "supplements": usage["supplements"],
            "unknown_tokens": usage["unknown_tokens"], "unknown": True,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "spec_digest": task["spec_digest"], "evidence_kinds": [],
        })
    except Exception as exc:
        usage = _normalise_usage(usage_holder)
        cls = type(exc).__name__
        message = str(exc)
        failure_class = "pipeline_stop"
        message_code = cls.lower()[:64]
        stop_route = None
        infra = False
        if cls == "BudgetExceeded":
            failure_class = "budget_exhausted"
            message_code = getattr(exc, "reason", "budget_insufficient")
        elif cls == "EvidenceIncomplete":
            failure_class = "evidence_incomplete"
            if "W14 仲裁动作" in message:
                failure_class = "arbitration_stop"
            elif "语义用例绑定不完整" in message:
                failure_class = "c_binding_mismatch"
                stop_route = "c"
            message_code = failure_class
        elif cls in {"VerificationUnavailable", "TimeoutError", "ConnectError", "HTTPException"}:
            failure_class = "infrastructure_error"
            infra = True
            message_code = "verification_unavailable" if cls == "VerificationUnavailable" else "infrastructure_error"
            detail = getattr(exc, "visual_failure", None)
            category = detail.get("category") if isinstance(detail, dict) else None
            if cls == "HTTPException" and category in (
                "MODEL_INCOMPLETE", "MODEL_EMPTY_OUTPUT", "MODEL_RESPONSE_INVALID"
            ):
                # 模型拒收回执也可能带完整用量。保留停批，不将其误标为网络故障。
                failure_class = "invalid_output"
                message_code = category.lower()
                infra = False
            elif category == "MODEL_TIMEOUT":
                stage = detail.get("timeout_stage")
                message_code = "model_timeout" + ("_" + stage if stage in ("connect", "write", "read", "pool") else "")
        elif cls in {"RegressionBlocked", "OracleConflict", "ReferenceConflict", "RepeatedArtifact",
                     "ActionFailure", "InvalidVisualOutput", "ValueError"}:
            failure_class = "invalid_output" if cls == "InvalidVisualOutput" else "pipeline_stop"
            message_code = _failure_code(exc, cls.lower()[:64])
        last_arb = None
        for event in reversed(state["events"]):
            if event.get("arbitration"):
                last_arb = event["arbitration"]
                break
        outcome.update({
            "status": "infrastructure_event" if infra else "failed",
            "failure_class": failure_class,
            "stage": getattr(exc, "phase", None),
            "message_code": message_code,
            "fault": last_arb.get("fault") if last_arb else None,
            "action": last_arb.get("action") if last_arb else None,
            "calls": usage["calls"], "tokens": usage["tokens"], "repairs": usage["repairs"],
            "supplements": usage["supplements"], "unknown_tokens": usage["unknown_tokens"],
            "unknown": infra,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "spec_digest": task["spec_digest"], "evidence_kinds": [],
            "arbitration_actions": [last_arb.get("action")] if last_arb and last_arb.get("action") else [],
            "stop_route": stop_route,
        })
    finally:
        settings.VISUAL_EXPERIMENT_ROUTE = original_route
    outcome["audit_rounds"] = [e["audit"] for e in state["events"] if e.get("audit")]
    if outcome["status"] != "ready" and not outcome.get("stage"):
        outcome["stage"] = state.get("failure_stage")
    # 使用管线已结算的分阶段累计值，拒收回执同样入账。未知调用只列已知部分。
    outcome["phase_usage"] = {
        phase: {
            "calls": usage_holder[phase + "_calls"],
            "known_prompt_tokens": usage_holder.get(phase + "_prompt_tokens"),
            "known_completion_tokens": usage_holder.get(phase + "_completion_tokens"),
            "unknown_calls": usage_holder.get(phase + "_unknown_calls", 0),
        }
        for phase in MODEL_PHASES if usage_holder.get(phase + "_calls")
    }
    outcome["inflight"] = usage_holder.get("inflight", 0)
    outcome["unknown_calls"] = usage_holder.get("unknown_calls", 0)
    if outcome["inflight"] or outcome["unknown_calls"]:
        outcome["unknown"] = True
        outcome["unknown_tokens"] = None
    elif usage_holder.get("calls"):
        outcome["unknown_tokens"] = 0
    return outcome


def _agent_get(port: int, path: str, token: str) -> dict[str, Any]:
    import urllib.request

    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", headers={"X-Service-Token": token},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        data = response.read(20000)
    if len(data) > 20000:
        raise ValueError("Agent 版本响应过大")
    value = json.loads(data.decode("utf-8"))
    return value if isinstance(value, dict) else {}


async def run_paid_manifest(
    manifest_path: Path,
    *,
    env_file: Path,
    agent_port: int,
    output_dir: Path,
    pricing_note: str,
    execute: bool,
    confirm_paid_screen: bool,
    accept_unknown_rmb_cost: bool,
) -> dict[str, Any]:
    """真实付费执行入口：所有前置门通过且显式确认后才逐题调用模型。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = manifest_tool.validate_manifest(manifest)
    if errors:
        raise ValueError("清单校验未通过")
    if not execute:
        raise ValueError("未提供 --execute，拒绝真实模型调用")
    if not confirm_paid_screen:
        raise ValueError("未确认付费筛选，拒绝真实模型调用")
    if not pricing_note.strip():
        raise ValueError("缺少计价口径确认说明")
    if not accept_unknown_rmb_cost and manifest["pricing"]["unit_prices"] == {
        "input_per_million_tokens": None,
        "output_per_million_tokens": None,
        "cache_hit_input_per_million_tokens": None,
        "per_call": None,
    }:
        raise ValueError("清单单价为空，需显式确认人民币费用未知口径")
    # 付费执行前再次核验本机镜像摘要。
    check = manifest_tool.check_manifest(manifest_path, check_environment=True)
    if not check["manifest_valid"] or not check["image_matches_local"]:
        raise ValueError("清单或镜像预检未通过")
    env_info = _configure_paid_env(env_file, agent_port)
    # 禁用 Agent 路由缓存，避免跨任务复用；实验反馈端点必须已开启。
    os.environ["PLANNING_ROUTE_CACHE_TTL_SECONDS"] = "0"
    from dotenv import dotenv_values
    token = str(dotenv_values(env_file, interpolate=False).get("PLANNING_SERVICE_TOKEN") or "")
    try:
        health = _agent_get(agent_port, "/health", token)
        version = _agent_get(agent_port, "/version", token)
    except Exception as exc:
        raise ValueError("Agent 健康或版本预检失败") from None
    if not health:
        raise ValueError("Agent 未返回健康信息")
    summary = await execute_manifest(manifest, _paid_worker, mode="paid")
    summary.update({
        "pricing_note": pricing_note,
        "accept_unknown_rmb_cost": accept_unknown_rmb_cost,
        "env": env_info,
        "agent_health_ok": True,
        "agent_version": {key: version.get(key) for key in ("version", "build", "model", "status")
                          if key in version},
        "output_dir": str(output_dir),
    })
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "logs.jsonl"
    result_path = output_dir / "results.jsonl"
    summary_path = output_dir / "summary.json"
    log_path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in summary["logs"]) + "\n",
                        encoding="utf-8")
    result_path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in summary["tasks"]) + "\n",
                           encoding="utf-8")
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    replay = sub.add_parser("replay")
    replay.add_argument("--manifest", type=Path, default=manifest_tool.DEFAULT_MANIFEST_PATH)
    run = sub.add_parser("run")
    run.add_argument("--manifest", type=Path, default=manifest_tool.DEFAULT_MANIFEST_PATH)
    run.add_argument("--env-file", type=Path, required=True)
    run.add_argument("--agent-port", type=int, default=18081)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--pricing-note", default="")
    run.add_argument("--execute", action="store_true")
    run.add_argument("--confirm-paid-screen", action="store_true")
    run.add_argument("--accept-unknown-rmb-cost", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "replay":
        report = asyncio.run(replay_manifest(args.manifest))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("all_ready") and report.get("started") == args_manifest_task_count(args.manifest) else 1
    if args.command == "run":
        report = asyncio.run(run_paid_manifest(
            args.manifest, env_file=args.env_file, agent_port=args.agent_port,
            output_dir=args.output_dir, pricing_note=args.pricing_note,
            execute=args.execute, confirm_paid_screen=args.confirm_paid_screen,
            accept_unknown_rmb_cost=args.accept_unknown_rmb_cost,
        ))
        print(json.dumps({
            "summary_path": str(args.output_dir / "summary.json"),
            "started": report.get("started"), "ready": report.get("ready"),
            "totals": report.get("totals"), "stop_events": report.get("stop_events"),
        }, ensure_ascii=False, indent=2))
        return 0 if report.get("all_ready") else 1
    parser.print_help()
    return 2


def args_manifest_task_count(path: Path) -> int:
    return len(json.loads(path.read_text(encoding="utf-8")).get("tasks", []))


if __name__ == "__main__":
    raise SystemExit(main())
