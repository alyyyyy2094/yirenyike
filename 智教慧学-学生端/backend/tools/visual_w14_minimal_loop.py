"""W14 最小闭环原型：用共享 TeachingSpec + 确定性浏览器用例替换旧多阶段模型测试链。

路径：一次 compose（可选一次 repair）→ 确定性控件协议用例 → 浏览器观测 → W14-A/B 仲裁。
零付费 replay 只用固定模型替身与合成浏览器，不调用真实模型、网络或容器。
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from app.services.visual_experiment_contract import validate_experiment_contract
from tools import visual_w14_paid_manifest as manifest_tool
from tools import visual_w14_topics as topics

SCHEMA = "visual_w14_minimal_loop.v1"
SMOKE_SCHEMA = "visual_w14_minimal_smoke_manifest.v1"
SMOKE_RUN_SCHEMA = "visual_w14_minimal_smoke_run.v1"
SMOKE_PATH = manifest_tool.FIXTURE_PATH.with_name("minimal_loop_smoke_manifest.json")
CONTROL_PROTOCOL = "w14_controls_v1"
REPAIR_LIMIT = 1
SMOKE_TASK_BUDGET = {"calls": 2, "tokens": 60000, "repairs": 1}
SMOKE_BATCH_BUDGET = {"tasks": 4, "calls": 8, "tokens": 240000}


def _plan_hash(plan: dict[str, Any]) -> str:
    raw = json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _compose_request(topic: dict[str, Any], contract: dict[str, Any], student_id: int) -> dict[str, Any]:
    intent = {
        "goal": topic["topic"], "required": ["实现冻结题面与可观察快照"],
        "excluded": [], "data_policy": "exact", "givens": [],
        "convention": "按冻结题面与 W14 控件协议", "assumptions": [], "supersedes": [],
    }
    slot = {
        "id": "w14_slot", "section_id": "main", "delivery": "canvas",
        "form": topic["topic"], "required_actions": ["按控件协议执行语义动作"],
        "acceptance": [{"id": "w14_accept", "check": "满足冻结规格与语义用例"}],
        "evidence_refs": [], "state_schema": "custom", "risk": "low",
    }
    plan = {"needed": True, "dominance": "ui", "slots": [slot], "clarification": ""}
    return {
        "student_id": str(student_id),
        "instruction": topic["prompt"],
        "source": {"kind": "workspace"},
        "mode": "explicit",
        "context": {
            "original": topic["prompt"],
            "experiment_contract": copy.deepcopy(contract),
            "experiment_control_protocol": CONTROL_PROTOCOL,
        },
        "intent": intent,
        "slot": slot,
        "plan_hash": _plan_hash(plan),
    }


def build_browser_cases(topic: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    """从冻结语义动作生成固定 #w14_* 控件用例；期望由 TeachingSpec 独立计算。"""
    from app.services import visual_teaching_spec

    spec = topic["spec"]
    fixture_cases = {item["name"]: item for item in topic["semantic_cases"]}
    action_specs = {item["name"]: item for item in spec["actions"]}
    allowed = set(contract["allowed_expected_fields"])
    names = [item["name"] for item in contract["semantic_cases"]]
    cases: list[dict[str, Any]] = []
    for name in names:
        frozen = fixture_cases[name]
        actions = copy.deepcopy(frozen["actions"])
        steps: list[dict[str, Any]] = []
        for action in actions:
            action_name = action["action"]
            if action_name not in action_specs:
                raise ValueError("语义动作未在规格声明")
            for param in action_specs[action_name]["params"]:
                cost = param["name"]
                if cost in action.get("args", {}):
                    steps.append({
                        "action": "fill",
                        "selector": f"#w14_{action_name}_{cost}",
                        "value": str(action["args"][cost]),
                    })
            steps.append({"action": "click", "selector": f"#w14_{action_name}"})
        if not 1 <= len(steps) <= 16:
            raise ValueError("最小闭环浏览器步数超限")
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
        terminal = trace["terminal_state"]
        expected = {
            key: copy.deepcopy(terminal[key])
            for key in frozen["expected"]
            if key in allowed and key in terminal
        }
        if not expected:
            raise ValueError("语义用例无可断言字段")
        cases.append({"name": name, "steps": steps, "expected": expected})
    return cases


def _rows_pass(rows: Any, cases: list[dict[str, Any]]) -> bool:
    if type(rows) is not list or len(rows) != 4 * len(cases):
        return False
    by_name = {case["name"] for case in cases}
    for row in rows:
        if type(row) is not dict:
            return False
        if row.get("name") not in by_name:
            return False
        if row.get("ok") is not True or row.get("matched") is False:
            return False
        if row.get("mismatches"):
            return False
    return True


def _first_failure(rows: Any, cases: list[dict[str, Any]]) -> dict[str, Any]:
    case_map = {case["name"]: case for case in cases}
    for row in rows if isinstance(rows, list) else []:
        if type(row) is dict and (row.get("ok") is not True or row.get("matched") is False
                                  or row.get("mismatches")):
            case = case_map.get(row.get("name"))
            return {
                "first_failure": {
                    "name": row.get("name"),
                    "width": row.get("width"),
                    "mismatches": copy.deepcopy(row.get("mismatches") or [])[:3],
                },
                "cases": copy.deepcopy(cases) if case else [],
            }
    return {"first_failure": {"stage": "browser"}, "cases": copy.deepcopy(cases)}


async def run_c_task(
    topic: dict[str, Any],
    contract: dict[str, Any],
    *,
    student_id: int,
    agent_post: Any,
    browser: Any,
) -> dict[str, Any]:
    """最小 C 闭环：一次生成、确定性浏览器用例、仲裁，必要时一次修复。"""
    os.environ.setdefault("DEBUG", "true")
    os.environ.setdefault("AI_SERVICE_URL", "http://127.0.0.1:8001")
    os.environ.setdefault("AI_SERVICE_TOKEN", "w14minimal-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("SERVICE_TOKEN", "w14minimal-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("JWT_SECRET_KEY", "w14minimal-jwt-0123456789abcdef0123456789abcdef")
    from app.services import visual_experiment_routes as routes

    request = _compose_request(topic, contract, student_id)
    cases = build_browser_cases(topic, contract)
    semantic_cases = {
        name: {"actions": copy.deepcopy(next(
            case["actions"] for case in topic["semantic_cases"] if case["name"] == name
        ))} for name in [item["name"] for item in contract["semantic_cases"]]
    }
    calls = 0
    tokens = 0
    repairs = 0
    phases: list[str] = []
    decision: dict[str, Any] | None = None
    try:
        product = await agent_post("/visual-apps/compose", request)
        calls += 1
        tokens += sum(int((product.get("usage") or {}).get(key, 0) or 0)
                      for key in ("prompt_tokens", "completion_tokens"))
        phases.append("compose")
        rows = await browser(product.get("html", ""), cases)
        if not _rows_pass(rows, cases):
            observation = routes.c_observation(
                topic["spec"], semantic_cases, cases, rows,
            )
            if observation is None:
                return {
                    "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
                    "failure_code": "evidence_incomplete", "calls": calls,
                    "tokens": tokens, "repairs": repairs, "phases": phases,
                    "arbitration": None,
                }
            decision = routes.c_arbitrate(observation)
            if decision["action"] != "repair_page":
                return {
                    "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
                    "failure_code": "arbitration_stop", "calls": calls,
                    "tokens": tokens, "repairs": repairs, "phases": phases,
                    "arbitration": {"fault": decision["fault"], "action": decision["action"]},
                }
            if repairs >= REPAIR_LIMIT:
                return {
                    "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
                    "failure_code": "repair_limit", "calls": calls,
                    "tokens": tokens, "repairs": repairs, "phases": phases,
                    "arbitration": {"fault": decision["fault"], "action": decision["action"]},
                }
            repair_request = copy.deepcopy(request)
            repair_request.update(
                artifact=copy.deepcopy(product),
                issues=_first_failure(rows, cases),
            )
            product = await agent_post("/visual-apps/repair", repair_request)
            repairs += 1
            calls += 1
            tokens += sum(int((product.get("usage") or {}).get(key, 0) or 0)
                          for key in ("prompt_tokens", "completion_tokens"))
            phases.append("repair")
            rows = await browser(product.get("html", ""), cases)
            if not _rows_pass(rows, cases):
                return {
                    "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
                    "failure_code": "repair_insufficient", "calls": calls,
                    "tokens": tokens, "repairs": repairs, "phases": phases,
                    "arbitration": {"fault": decision["fault"], "action": decision["action"]},
                }
        return {
            "schema": SCHEMA, "topic_id": topic["id"], "status": "ready",
            "failure_code": None, "calls": calls, "tokens": tokens,
            "repairs": repairs, "phases": phases,
            "arbitration": ({
                "fault": decision["fault"], "action": decision["action"],
            } if decision else None),
            "case_names": [case["name"] for case in cases],
            "snapshot_fields": list(contract["snapshot_fields"]),
        }
    except Exception as exc:
        from tools import visual_w14_paid_run as paid_run

        return {
            "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
            "failure_code": paid_run._failure_code(exc, type(exc).__name__.lower()[:64]),
            "calls": calls, "tokens": tokens, "repairs": repairs, "phases": phases,
            "arbitration": None,
        }


def _fixture_topics() -> dict[str, dict[str, Any]]:
    fixture = topics._read_json(topics.FIXTURE_PATH)
    return {item["id"]: item for item in fixture["topics"]}


async def replay_minimal_loop(manifest_path: Path = manifest_tool.DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    """用冻结清单中的 4 个 C 请求做零付费最小闭环回放。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixture = _fixture_topics()
    tasks = [task for task in manifest["tasks"] if task["route"] == "c"]
    results = []
    all_composed = 0
    all_repairs = 0
    for index, task in enumerate(tasks):
        topic = fixture[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]
        should_fail_once = index < 2
        record = {"phases": []}

        async def fake_agent(path: str, payload: dict[str, Any]) -> dict[str, Any]:
            phase = path.rsplit("/", 1)[-1]
            record["phases"].append(phase)
            fixed = len([item for item in record["phases"] if item == "repair"]) > 0
            return {
                "slot_id": "w14_slot",
                "title": topic["topic"],
                "plan_hash": payload.get("plan_hash", ""),
                "state_schema": "custom",
                "runtime_version": "2",
                "html": ("<div data-fixed='1'></div>" if fixed or not should_fail_once
                         else "<div data-first='1'></div>"),
                "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }

        async def fake_browser(html: str, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
            fixed = "data-fixed" in html
            rows = []
            for width in (960, 360, 390, 768):
                for case in cases:
                    if fixed or not should_fail_once:
                        rows.append({
                            "name": case["name"], "width": width, "ok": True,
                            "matched": True, "after": "b" * 64, "layout": {},
                            "mismatches": [],
                        })
                    else:
                        key = next(iter(case["expected"]))
                        rows.append({
                            "name": case["name"], "width": width, "ok": False,
                            "matched": False, "after": "a" * 64, "layout": {},
                            "mismatches": [{
                                "index": 1, "key": key,
                                "expected": json.dumps(case["expected"][key], ensure_ascii=False),
                                "actual": json.dumps("__wrong__"),
                            }],
                        })
            return rows

        result = await run_c_task(
            topic, contract, student_id=task["request"]["stu_id"],
            agent_post=fake_agent, browser=fake_browser,
        )
        result["task_id"] = task["task_id"]
        all_composed += result["phases"].count("compose")
        all_repairs += result["phases"].count("repair")
        results.append(result)
    return {
        "schema": SCHEMA,
        "mode": "replay",
        "candidate_sha": manifest["candidate"]["sha"],
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "task_count": len(results),
        "ready": sum(1 for item in results if item["status"] == "ready"),
        "all_ready": all(item["status"] == "ready" for item in results),
        "synthetic_model_calls": sum(item["calls"] for item in results),
        "compose_calls": all_composed,
        "repair_calls": all_repairs,
        "tokens": sum(item["tokens"] for item in results),
        "real_model_calls": 0,
        "network_calls": 0,
        "browser_containers": 0,
        "legacy_phases_removed": ["plan", "plan_check", "tests", "review", "reference", "recount"],
        "tasks": results,
    }


def build_smoke_manifest(candidate_sha: str | None = None, image_id: str | None = None) -> dict[str, Any]:
    """从冻结四题 C 任务生成 C-only 最小闭环付费 smoke 清单。"""
    if topics.check_topics().get("all_ok") is not True:
        raise ValueError("冻结主题夹具校验未通过")
    paid = json.loads(manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    c_tasks = [task for task in paid["tasks"] if task["route"] == "c"]
    if len(c_tasks) != 4:
        raise ValueError("C 任务数量必须为 4")
    fixture_sha = manifest_tool._sha256_bytes(manifest_tool.FIXTURE_PATH.read_bytes())
    if paid["fixture"]["sha256"] != fixture_sha:
        raise ValueError("冻结夹具摘要不一致")
    head = manifest_tool._git(["rev-parse", "HEAD"])
    sha = candidate_sha or head
    resolved = manifest_tool._git(["rev-parse", "--verify", f"{sha}^{{commit}}"])
    if resolved != sha or len(sha) != 40 or head != sha:
        raise ValueError("候选 SHA 必须为干净工作区的 HEAD")
    if manifest_tool._git(["status", "--porcelain", "--untracked-files=all"]):
        raise ValueError("生成 smoke 清单前工作区必须干净")
    image = image_id or manifest_tool._image_id()
    fixture_topics = {item["id"]: item for item in topics._read_json(manifest_tool.FIXTURE_PATH)["topics"]}
    tasks = []
    for index, source in enumerate(c_tasks, 1):
        topic = fixture_topics[source["topic_id"]]
        task = copy.deepcopy(source)
        task["order"] = index
        task["task_id"] = f"w14-min-{index:02d}-{source['topic_id']}-c"
        task["request"]["stu_id"] = 9950 + index
        task["budget"] = copy.deepcopy(SMOKE_TASK_BUDGET)
        task["env"] = {"PLANNING_AGENT_ENABLED": "true", "DEEPSEEK_MODEL": manifest_tool.MODEL_NAME}
        contract = task["request"]["context"]["experiment_contract"]
        validate_experiment_contract(contract)
        if task["prompt_sha256"] != manifest_tool._sha256_text(topic["prompt"]):
            raise ValueError("题面摘要不一致")
        tasks.append(task)
    return {
        "schema": SMOKE_SCHEMA, "version": 1, "created": "2026-12-23",
        "status": "awaiting_user_confirmation",
        "scope": "W14 C-only 最小闭环付费 smoke：4 个代表主题各 1 次；最多 8 次调用；不是 12 任务 A/B/C 矩阵，不是正式 80 题。",
        "candidate": {
            "sha": sha, "branch": manifest_tool._git(["branch", "--show-current"]),
            "code_digest": manifest_tool.runtime_code_digest(),
        },
        "fixture": {"path": str(manifest_tool.FIXTURE_PATH.relative_to(manifest_tool.REPO_ROOT)).replace("\\", "/"),
                    "sha256": fixture_sha},
        "model": copy.deepcopy(paid["model"]),
        "environment": {
            "browser": {**copy.deepcopy(paid["environment"]["browser"]), "image_id": image},
            "agent": {
                "required_env": {"PLANNING_AGENT_ENABLED": "true", "DEEPSEEK_MODEL": manifest_tool.MODEL_NAME},
                "config_source": "工程外 planning.env；密钥不入库",
            },
            "isolation": {
                "synthetic_student_ids": [9951, 9952, 9953, 9954],
                "fresh_session_per_task": True,
                "logs_whitelist_only": True,
            },
        },
        "budget": {
            "per_task": copy.deepcopy(SMOKE_TASK_BUDGET),
            "whole_batch": copy.deepcopy(SMOKE_BATCH_BUDGET),
            "unknown_token_policy": "未知令牌保持未知，不按 0 计算",
        },
        "pricing": copy.deepcopy(paid["pricing"]),
        "stop_conditions": [
            {"id": "per_task_budget", "rule": "单题达到 2 次调用、60,000 令牌或 1 次修复后停止，不重跑。"},
            {"id": "whole_batch_budget", "rule": "全批达到 8 次调用或 240,000 令牌立即停止。"},
            {"id": "safety_stop", "rule": "错误发布、越权修改或严重教学错误立即停止。"},
            {"id": "infrastructure_event", "rule": "503/超时/连接中断留痕，不伪造用量、不自动补跑。"},
            {"id": "user_pause", "rule": "用户暂停或撤回确认立即停止。"},
            {"id": "c_binding_mismatch", "rule": "控件协议或语义用例不一致立即停止该任务。"},
        ],
        "confirmation": {
            "required": True, "status": "awaiting_user_confirmation", "confirmed": False,
            "pricing_confirmed": False, "execution_allowed": False,
        },
        "tasks": tasks,
    }


def validate_smoke_manifest(manifest: Any) -> list[str]:
    errors: list[str] = []
    if type(manifest) is not dict or manifest.get("schema") != SMOKE_SCHEMA or manifest.get("version") != 1:
        return ["smoke 清单版本非法"]
    if manifest.get("status") != "awaiting_user_confirmation":
        errors.append("smoke 清单必须等待用户确认")
    tasks = manifest.get("tasks")
    if type(tasks) is not list or len(tasks) != 4:
        return errors + ["smoke 任务数量必须为 4"]
    fixture_sha = manifest_tool._sha256_bytes(manifest_tool.FIXTURE_PATH.read_bytes())
    if manifest.get("fixture", {}).get("sha256") != fixture_sha:
        errors.append("smoke 夹具摘要不一致")
    if topics.check_topics().get("all_ok") is not True:
        errors.append("冻结主题夹具失效")
    fixture = {item["id"]: item for item in topics._read_json(manifest_tool.FIXTURE_PATH)["topics"]}
    seen_topics = set()
    for index, task in enumerate(tasks, 1):
        if type(task) is not dict or task.get("order") != index or task.get("route") != "c":
            errors.append(f"smoke 第 {index} 个任务顺序/路线非法")
            continue
        topic = fixture.get(task.get("topic_id"))
        if topic is None or task.get("topic_id") in seen_topics:
            errors.append(f"smoke 第 {index} 个任务主题非法")
            continue
        seen_topics.add(task["topic_id"])
        if task.get("budget") != SMOKE_TASK_BUDGET:
            errors.append(f"smoke 第 {index} 个任务预算非法")
        if task.get("prompt_sha256") != manifest_tool._sha256_text(topic["prompt"]):
            errors.append(f"smoke 第 {index} 个任务题面摘要不一致")
        request = task.get("request")
        if type(request) is not dict or type(request.get("stu_id")) is not int:
            errors.append(f"smoke 第 {index} 个任务请求非法")
            continue
        contract = request.get("context", {}).get("experiment_contract")
        try:
            validate_experiment_contract(contract)
        except ValueError:
            errors.append(f"smoke 第 {index} 个任务契约非法")
            continue
        if request.get("experiment_spec") != topic["spec"]:
            errors.append(f"smoke 第 {index} 个任务规格不一致")
        if list(request.get("experiment_semantic_cases") or {}) != [
            item["name"] for item in contract["semantic_cases"]
        ]:
            errors.append(f"smoke 第 {index} 个任务语义用例绑定不一致")
    if seen_topics != set(fixture):
        errors.append("smoke 主题集合不完整")
    if manifest.get("budget", {}).get("per_task") != SMOKE_TASK_BUDGET \
            or manifest.get("budget", {}).get("whole_batch") != SMOKE_BATCH_BUDGET:
        errors.append("smoke 预算口径不一致")
    pricing = manifest.get("pricing")
    if (type(pricing) is not dict or pricing.get("status") != "awaiting_user_confirmation"
            or pricing.get("unit_prices") != {
                "input_per_million_tokens": None, "output_per_million_tokens": None,
                "cache_hit_input_per_million_tokens": None, "per_call": None,
            }):
        errors.append("smoke 计价口径非法")
    confirmation = manifest.get("confirmation")
    if (type(confirmation) is not dict or confirmation.get("execution_allowed") is not False
            or confirmation.get("confirmed") is not False
            or confirmation.get("pricing_confirmed") is not False):
        errors.append("smoke 确认门必须未通过")
    if [item.get("id") for item in manifest.get("stop_conditions", [])] != [
        "per_task_budget", "whole_batch_budget", "safety_stop",
        "infrastructure_event", "user_pause", "c_binding_mismatch",
    ]:
        errors.append("smoke 停止条件不一致")
    candidate = manifest.get("candidate")
    if (type(candidate) is not dict or type(candidate.get("sha")) is not str
            or len(candidate["sha"]) != 40 or candidate.get("code_digest") != manifest_tool.runtime_code_digest()):
        errors.append("smoke 候选摘要不一致")
    else:
        try:
            resolved = manifest_tool._git(["rev-parse", "--verify", f"{candidate['sha']}^{{commit}}"])
            if resolved != candidate["sha"]:
                errors.append("smoke 候选 SHA 非法")
            manifest_tool._git(["merge-base", "--is-ancestor", candidate["sha"], "HEAD"])
            changed = manifest_tool._git(["diff", "--name-only", candidate["sha"], "HEAD"])
            for path in changed.splitlines():
                relative = path.removeprefix("智教慧学-学生端/")
                if manifest_tool._is_runtime_path(relative):
                    errors.append(f"smoke 候选后运行时代码变化：{relative}")
        except ValueError:
            errors.append("smoke 候选 SHA 不在历史中")
    if manifest.get("environment", {}).get("agent", {}).get("required_env", {}).get("DEEPSEEK_MODEL") != manifest_tool.MODEL_NAME:
        errors.append("smoke 模型环境非法")
    return errors


def check_smoke_manifest(path: Path = SMOKE_PATH, *, check_environment: bool = False) -> dict[str, Any]:
    raw = path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    errors = validate_smoke_manifest(manifest)
    image_matches = None
    if check_environment:
        try:
            image_matches = manifest_tool._image_id() == manifest["environment"]["browser"]["image_id"]
        except ValueError:
            errors.append("本机隔离镜像不可用")
        else:
            if not image_matches:
                errors.append("本机隔离镜像摘要不一致")
    return {
        "schema": "visual_w14_minimal_smoke_check.v1",
        "manifest_sha256": manifest_tool._sha256_bytes(raw),
        "candidate_sha": manifest.get("candidate", {}).get("sha"),
        "code_digest": manifest.get("candidate", {}).get("code_digest"),
        "image_matches_local": image_matches,
        "task_count": len(manifest.get("tasks", [])) if type(manifest.get("tasks")) is list else 0,
        "manifest_valid": not errors,
        "execution_allowed": False,
        "blocking_reasons": ["等待用户确认 C-only 最小闭环付费 smoke", "等待用户确认计价口径、单价与费用上限"],
        "errors": errors,
    }


async def run_smoke(
    manifest_path: Path = SMOKE_PATH, *, env_file: Path, agent_port: int, output_dir: Path,
    pricing_note: str, execute: bool, confirm_paid_smoke: bool, accept_unknown_rmb_cost: bool,
) -> dict[str, Any]:
    from dotenv import dotenv_values
    from app.services import visual_pipeline
    from app.services import visual_w14_contracts as contracts
    from tools import visual_w14_paid_run as paid_run

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = validate_smoke_manifest(manifest)
    if errors:
        raise ValueError("smoke 清单校验未通过")
    if not execute:
        raise ValueError("未提供 --execute，拒绝真实模型调用")
    if not confirm_paid_smoke:
        raise ValueError("未确认 C-only 最小闭环付费 smoke，拒绝真实模型调用")
    if not pricing_note.strip():
        raise ValueError("缺少计价口径确认说明")
    if not accept_unknown_rmb_cost:
        raise ValueError("smoke 单价为空，需显式确认人民币费用未知口径")
    check = check_smoke_manifest(manifest_path, check_environment=True)
    if not check["manifest_valid"] or not check["image_matches_local"]:
        raise ValueError("smoke 清单或镜像预检未通过")
    env_info = paid_run._configure_paid_env(env_file, agent_port)
    token = str(dotenv_values(env_file, interpolate=False).get("PLANNING_SERVICE_TOKEN") or "")
    try:
        health = paid_run._agent_get(agent_port, "/health", token)
        version = paid_run._agent_get(agent_port, "/version", token)
    except Exception:
        raise ValueError("Agent 健康或版本预检失败") from None
    if not health:
        raise ValueError("Agent 未返回健康信息")
    fixture = _fixture_topics()
    tasks = manifest["tasks"]
    results, logs = [], []
    totals = {"calls": 0, "tokens": 0, "repairs": 0, "unknown_tokens": 0}
    stop_events, not_started = [], []
    batch_stop = False
    for task in tasks:
        if batch_stop:
            not_started.append(task["task_id"])
            continue
        topic = fixture[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]

        async def agent_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
            from app.services.planning_client import PlanningClient
            client = PlanningClient()
            return await client._post(
                path, payload, student=payload["student_id"], timeout=150,
                max_bytes=240000, label="W14最小闭环",
            )

        async def browser(html: str, cases: list[dict[str, Any]]):
            return await visual_pipeline.inspect_browser(html, cases)

        result = await run_c_task(
            topic, contract, student_id=task["request"]["stu_id"],
            agent_post=agent_post, browser=browser,
        )
        result.update({
            "task_id": task["task_id"], "order": task["order"],
            "topic_id": task["topic_id"], "route": "c",
            "spec_digest": task["spec_digest"],
        })
        if result["tokens"] > SMOKE_TASK_BUDGET["tokens"] or result["calls"] > SMOKE_TASK_BUDGET["calls"]:
            stop_events.append({"stop_id": "per_task_budget", "task_id": task["task_id"]})
            result["status"] = "failed"
            result["failure_code"] = result.get("failure_code") or "per_task_budget"
        results.append(result)
        for key in ("calls", "tokens", "repairs"):
            totals[key] += result[key]
        log = {
            "schema": "visual_w14_experiment_task.v1",
            "batch_id": f"w14-min-{manifest['candidate']['sha'][:12]}",
            "suite": "minimal_smoke",
            "candidate_sha": manifest["candidate"]["sha"],
            "source": "workspace",
            "topic": task["topic_id"],
            "task_id": task["task_id"],
            "status": result["status"],
            "failure_class": result.get("failure_code"),
            "message_code": result.get("failure_code"),
            "calls": result["calls"], "tokens": result["tokens"],
            "repairs": result["repairs"], "supplements": 0,
            "elapsed_ms": 0,
            "spec_digest": task["spec_digest"],
            "evidence_kinds": result["phases"],
        }
        log = {key: value for key, value in log.items() if value is not None}
        contracts.validate_log_record(log)
        logs.append(log)
        if totals["calls"] >= SMOKE_BATCH_BUDGET["calls"] or totals["tokens"] >= SMOKE_BATCH_BUDGET["tokens"]:
            batch_stop = True
            stop_events.append({"stop_id": "whole_batch_budget", "task_id": task["task_id"]})
    summary = {
        "schema": SMOKE_RUN_SCHEMA, "mode": "paid",
        "manifest_sha256": manifest_tool._sha256_bytes(manifest_path.read_bytes()),
        "candidate_sha": manifest["candidate"]["sha"], "fixture_sha256": manifest["fixture"]["sha256"],
        "task_count": len(tasks), "started": len(results), "not_started": not_started,
        "ready": sum(1 for item in results if item["status"] == "ready"),
        "all_ready": len(results) == len(tasks) and all(item["status"] == "ready" for item in results),
        "totals": totals, "stop_events": stop_events,
        "pricing_note": pricing_note, "accept_unknown_rmb_cost": accept_unknown_rmb_cost,
        "env": env_info, "agent_version": {key: version.get(key) for key in ("service", "build") if key in version},
        "tasks": results, "logs": logs,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "logs.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in logs) + "\n", encoding="utf-8")
    (output_dir / "results.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in results) + "\n", encoding="utf-8")
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    replay = sub.add_parser("replay")
    replay.add_argument("--manifest", type=Path, default=manifest_tool.DEFAULT_MANIFEST_PATH)
    build = sub.add_parser("build-smoke")
    build.add_argument("--candidate-sha")
    build.add_argument("--image-id")
    build.add_argument("--output", type=Path, default=SMOKE_PATH)
    check = sub.add_parser("check-smoke")
    check.add_argument("--manifest", type=Path, default=SMOKE_PATH)
    check.add_argument("--preflight", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--manifest", type=Path, default=SMOKE_PATH)
    run.add_argument("--env-file", type=Path, required=True)
    run.add_argument("--agent-port", type=int, default=18081)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--pricing-note", default="")
    run.add_argument("--execute", action="store_true")
    run.add_argument("--confirm-paid-smoke", action="store_true")
    run.add_argument("--accept-unknown-rmb-cost", action="store_true")
    args = parser.parse_args(argv)
    if args.command in (None, "replay"):
        manifest = args.manifest if args.command == "replay" else manifest_tool.DEFAULT_MANIFEST_PATH
        report = asyncio.run(replay_minimal_loop(manifest))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["all_ready"] else 1
    if args.command == "build-smoke":
        manifest = build_smoke_manifest(args.candidate_sha, args.image_id)
        args.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "written": str(args.output), "candidate_sha": manifest["candidate"]["sha"],
            "code_digest": manifest["candidate"]["code_digest"], "task_count": len(manifest["tasks"]),
            "execution_allowed": False,
        }, ensure_ascii=False, indent=2))
        return 0
    if args.command == "check-smoke":
        report = check_smoke_manifest(args.manifest, check_environment=args.preflight)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["manifest_valid"] else 1
    report = asyncio.run(run_smoke(
        args.manifest, env_file=args.env_file, agent_port=args.agent_port,
        output_dir=args.output_dir, pricing_note=args.pricing_note,
        execute=args.execute, confirm_paid_smoke=args.confirm_paid_smoke,
        accept_unknown_rmb_cost=args.accept_unknown_rmb_cost,
    ))
    print(json.dumps({
        "summary_path": str(args.output_dir / "summary.json"),
        "started": report["started"], "ready": report["ready"],
        "totals": report["totals"], "stop_events": report["stop_events"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["all_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
