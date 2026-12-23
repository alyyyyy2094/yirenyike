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

from tools import visual_w14_paid_manifest as manifest_tool
from tools import visual_w14_topics as topics

SCHEMA = "visual_w14_minimal_loop.v1"
CONTROL_PROTOCOL = "w14_controls_v1"
REPAIR_LIMIT = 1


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
        return {
            "schema": SCHEMA, "topic_id": topic["id"], "status": "failed",
            "failure_code": type(exc).__name__.lower()[:64], "calls": calls,
            "tokens": tokens, "repairs": repairs, "phases": phases,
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=manifest_tool.DEFAULT_MANIFEST_PATH)
    args = parser.parse_args(argv)
    report = asyncio.run(replay_minimal_loop(args.manifest))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
