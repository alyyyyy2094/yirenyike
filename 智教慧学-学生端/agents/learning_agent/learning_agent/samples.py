"""只加载白名单内的合成样例；不会读取业务库或任意客户端文件路径。"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .contracts import CompletionPolicy, PlanningInput, TrustedContext
from .planner import PlanningAgent, PlanningRejected

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_NAMES = (
    "normal", "cold_start", "assisted_then_new", "resource_shortage",
    "needs_clarification", "time_constraint", "cross_account", "stale_version",
)


def load_sample(name: str) -> tuple[PlanningInput, TrustedContext, dict]:
    if name not in SAMPLE_NAMES:
        raise ValueError("未知样例，请使用已公布的样例名称")
    data = json.loads((ROOT / "samples" / f"{name}.json").read_text(encoding="utf-8"))
    if data.get("synthetic") is not True:
        raise ValueError("本地入口仅接受明确标注的合成样例")
    context = dict(data["trusted_context"])
    context["completion_policy"] = CompletionPolicy.model_validate(context["completion_policy"])
    return PlanningInput.model_validate(data["input"]), TrustedContext(**context), data["expected"]


def run_sample(name: str) -> dict:
    try:
        request, context, _ = load_sample(name)
        proposal = PlanningAgent().plan(request, context)
        return {
            "success": True, "mode": "local_fixture", "sample_id": name,
            "proposal": proposal.model_dump(mode="json"),
        }
    except PlanningRejected as error:
        return {
            "success": False, "mode": "local_fixture", "sample_id": name,
            "error": {"code": error.code, "message": error.message},
        }


def check_samples() -> int:
    failures = 0
    for name in SAMPLE_NAMES:
        try:
            _, _, expected = load_sample(name)
            result = run_sample(name)
            actual = (
                {"status": result["proposal"]["status"]} if result["success"]
                else {"error_code": result["error"]["code"]}
            )
            matched = actual == expected
        except (ValidationError, ValueError):
            matched = False
        print(f"{'通过' if matched else '失败'}：{name}")
        failures += not matched
    return failures
