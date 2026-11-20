"""P2 场景宿主运行器：对指定候选跑完 24 例冻结场景并输出汇总。

只用于实验和验收，不接默认路由，不写业务库。
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from app.services.teaching_runtime.p2.langgraph_candidate import LangGraphCandidate
from app.services.teaching_runtime.p2.pydantic_ai_candidate import PydanticAICandidate
from app.services.teaching_runtime.scenario_host import ScenarioHost, load_scenarios


def build(candidate: str, directory: Path) -> Any:
    if candidate == "langgraph":
        return LangGraphCandidate(directory)
    if candidate == "pydantic_ai":
        return PydanticAICandidate(directory)
    raise SystemExit(f"未知候选：{candidate}")


async def run(candidate: str, directory: Path) -> dict[str, Any]:
    host = ScenarioHost()
    instance = build(candidate, directory)
    results = []
    for scenario in load_scenarios():
        run_result = await host.run(scenario, instance)
        results.append({
            "id": scenario.id,
            "group": scenario.group,
            "completed": run_result.completed,
            "error": run_result.error,
            "steps": len(run_result.steps),
            "final_status": (
                run_result.steps[-1].result.get("status")
                if run_result.steps and isinstance(run_result.steps[-1].result, dict)
                else None
            ),
        })
    return {
        "candidate": candidate,
        "total": len(results),
        "completed": sum(1 for item in results if item["completed"]),
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", choices=("langgraph", "pydantic_ai"), required=True)
    parser.add_argument("--dir", required=True)
    args = parser.parse_args()
    summary = asyncio.run(run(args.candidate, Path(args.dir)))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["completed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
