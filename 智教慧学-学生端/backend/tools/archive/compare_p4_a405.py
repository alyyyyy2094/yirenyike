# -*- coding: utf-8 -*-
"""A405 留出对照：旧工作台 / P4 单协调者 / P4 同配置复跑。

注意：`p4-single` 与 `p4-expert` 当前使用同一后端配置和同一专家预算，
只是不同学生/不同单次运行，**不是专家开启/关闭的独立对照**。专家效果需要
另起关闭/开启专家的服务配置，并预置可触发的错答证据；不要把两组差异写成
专家收益或专家退化。

只做本机隔离库的只读 HTTP 走查；不创建任务、不写业务账本。事实匹配是字符串
核对，不是教师审校；成本来自响应/教学状态，未知费用保持 null。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from pathlib import Path

import httpx

try:
    from .a405_common import DEFAULT_CASES, load_cases, validate_cases
except ImportError:  # 直接用 python tools/archive/compare_p4_a405.py 运行时
    from a405_common import DEFAULT_CASES, load_cases, validate_cases

ROOT = Path(__file__).resolve().parents[2]


def login(client: httpx.Client) -> tuple[str, int]:
    email = uuid.uuid4().hex + "@chuma.local"
    password = "Vv-" + uuid.uuid4().hex + "!0"
    response = client.post("/api/auth/register/student", json={
        "stu_name": "A405留出对照", "stu_email": email, "stu_pwd": password,
    })
    response.raise_for_status()
    login = client.post("/api/auth/login", json={
        "email": email, "password": password, "user_type": "student",
    })
    login.raise_for_status()
    token = login.json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    courses = client.get("/api/learning/catalogs", headers=headers).json()
    return token, courses[0]["course_id"]


def p4_turn(client: httpx.Client, headers: dict, course_id: int, message: str, request_id: str) -> dict:
    accepted = client.post("/api/learning/workspace/runtime/turns", headers=headers, json={
        "course_id": course_id, "request_id": request_id, "message": message,
    })
    accepted.raise_for_status()
    turn_id = accepted.json()["turn_id"]
    deadline = time.monotonic() + 180
    while True:
        snapshot = client.get(f"/api/learning/workspace/runtime/turns/{turn_id}", headers=headers)
        snapshot.raise_for_status()
        data = snapshot.json()
        if data["status"] in ("finished", "failed", "cancelled", "waiting"):
            return data
        if time.monotonic() > deadline:
            raise RuntimeError("P4 回合等待超时")
        time.sleep(1)


def offline_legacy(legacy_json: Path, cases: list[dict], coverage: dict) -> dict:
    """读取本机保留的旧工作台历史结果，不再调用已弃用的线上接口。"""
    data = json.loads(legacy_json.read_text(encoding="utf-8"))
    if data.get("mode") != "legacy":
        raise SystemExit("legacy JSON 的 mode 必须是 legacy")
    by_id = {item["id"]: item for item in data.get("cases") or []}
    missing = [case["id"] for case in cases if case["id"] not in by_id]
    if missing:
        raise SystemExit("legacy JSON 缺少用例：" + "、".join(missing))
    ordered = [by_id[case["id"]] for case in cases]
    return {
        "mode": "legacy",
        "base_url": "offline",
        "condition_note": "旧工作台离线历史结果",
        "coverage": coverage,
        "cases": ordered,
        "machine_summary": {
            "cases": len(ordered),
            "fact_hits": sum(len(item.get("fact_hits") or []) for item in ordered),
            "fact_total": sum(int(item.get("fact_total") or 0) for item in ordered),
            "forbidden_hits": sum(len(item.get("forbidden_hits") or []) for item in ordered),
            "elapsed_ms": sum(int(item.get("elapsed_ms") or 0) for item in ordered),
            "model_calls": sum(int(item.get("model_calls") or 0) for item in ordered),
            "tool_calls": sum(int(item.get("tool_calls") or 0) for item in ordered),
            "expert_calls": sum(int(item.get("expert_calls") or 0) for item in ordered),
            "tokens": sum(item["tokens"] for item in ordered if isinstance(item.get("tokens"), int)),
        },
    }


def run(mode: str, base_url: str, cases_path: Path, *, minimum: int = 12,
        legacy_json: Path | None = None) -> dict:
    cases = load_cases(cases_path)
    coverage = validate_cases(cases, minimum=minimum)
    if mode == "legacy":
        if legacy_json is None:
            raise SystemExit("legacy 模式必须提供 --legacy-json 离线历史结果")
        return offline_legacy(legacy_json, cases, coverage)
    output = {
        "mode": mode,
        "base_url": base_url,
        "condition_note": "p4-single/p4-expert 当前为同一后端配置的两次运行，不是专家开关对照",
        "coverage": coverage,
        "cases": [],
    }
    with httpx.Client(base_url=base_url, timeout=240) as client:
        token, course_id = login(client)
        headers = {"Authorization": "Bearer " + token}
        for case in cases:
            started = time.perf_counter()
            data = p4_turn(client, headers, course_id, case["message"],
                           f"a405-{mode}-{uuid.uuid4().hex}")
            result = data.get("result") or {}
            # 教学状态 budget 是累计值；成本对照只取本回合 turn_budget。
            budget = data.get("turn_budget") or {}
            text = str(result.get("text") or "")
            metrics = {
                "status": data.get("status"),
                "strategy": data.get("strategy"),
                "model_calls": int(budget.get("model_calls") or 0),
                "tool_calls": int(budget.get("tool_calls") or 0),
                "expert_calls": int(budget.get("expert_calls") or 0),
                "tokens": budget.get("tokens"),
                "cost_usd": budget.get("cost_usd"),
                "sources": 0,
                "artifacts": [item.get("type") for item in data.get("artifacts") or []],
                "expert_steps": data.get("expert_calls") or [],
                "wait": data.get("wait"),
                "error": data.get("error"),
            }
            lowered = re.sub(r"\s+", "", text.lower())
            expected = [token for token in case["expected"]
                        if re.sub(r"\s+", "", token.lower()) in lowered]
            forbidden = [token for token in case["forbidden"]
                         if re.sub(r"\s+", "", token.lower()) in lowered]
            output["cases"].append({
                "id": case["id"], "category": case["category"], "label": case["label"],
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
                **metrics,
                "text": text[:4000],
                "fact_hits": expected,
                "fact_total": len(case["expected"]),
                "fact_rate": round(len(expected) / len(case["expected"]), 4),
                "forbidden_hits": forbidden,
                "review_points": case["review_points"],
            })
    output["machine_summary"] = {
        "cases": len(output["cases"]),
        "fact_hits": sum(len(item["fact_hits"]) for item in output["cases"]),
        "fact_total": sum(item["fact_total"] for item in output["cases"]),
        "forbidden_hits": sum(len(item["forbidden_hits"]) for item in output["cases"]),
        "elapsed_ms": sum(item["elapsed_ms"] for item in output["cases"]),
        "model_calls": sum(item["model_calls"] for item in output["cases"]),
        "tool_calls": sum(item["tool_calls"] for item in output["cases"]),
        "expert_calls": sum(item["expert_calls"] for item in output["cases"]),
        "tokens": sum(item["tokens"] for item in output["cases"] if isinstance(item["tokens"], int)),
    }
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["legacy", "p4-single", "p4-expert"], required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8006")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--legacy-json", type=Path,
                        help="legacy 模式必填：本机保留的旧工作台历史结果 JSON")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-cases", type=int, default=12)
    args = parser.parse_args()
    if args.mode == "p4-expert":
        print("警告：p4-expert 与 p4-single 当前使用同一后端配置；该结果不是专家开关对照。",
              file=sys.stderr)
    result = run(args.mode, args.base_url, args.cases, minimum=args.min_cases,
                 legacy_json=args.legacy_json)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
