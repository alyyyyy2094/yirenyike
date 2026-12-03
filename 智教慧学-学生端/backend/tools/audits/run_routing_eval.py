"""路由评测脚本：离线评分或调用 Agent `/route-capability`。

用法：
  python tools/audits/run_routing_eval.py --predictions routes.json
  python tools/audits/run_routing_eval.py --agent-url http://127.0.0.1:8081 --token ...

离线模式不调用模型；实时模式只调用一次路由端点，不执行工具、不写账本。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.agent_signing import signature_headers  # noqa: E402
from app.services.learning_routing_eval import (  # noqa: E402
    RoutingEvalSet,
    evaluate,
    load_eval_set,
)

DEFAULT_CASES = ROOT / "tests" / "fixtures" / "routing_eval_2026-11-26.json"


def _load_predictions(path: str | Path) -> dict:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("routes"), dict):
        return dict(raw["routes"])
    if not isinstance(raw, dict):
        raise ValueError("预测文件必须是 JSON 对象")
    return dict(raw)


async def _live_predictions(eval_set: RoutingEvalSet, agent_url: str, token: str,
                            student_id: str, retries: int = 2,
                            signing_secret: str = "") -> dict:
    import asyncio

    import httpx

    path = "/route-capability"
    url = agent_url.rstrip("/") + path
    predictions = {}
    transient = {429, 500, 502, 503, 504}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=90) as client:
        for case in eval_set.cases:
            payload = {
                "schema_version": "capability-route/1.0.0",
                "student_id": student_id,
                "course_id": case.input.course_id,
                "message": case.input.message,
                "current": case.input.current,
                "has_task": case.input.has_task,
                "history": case.input.history,
                "current_example": case.input.current_example,
            }
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "X-Service-Token": token,
                "X-Student-ID": student_id,
                **signature_headers(signing_secret, "POST", path, body),
            }
            for attempt in range(retries + 1):
                response = await client.post(url, content=body, headers=headers)
                if response.status_code == 200:
                    break
                if response.status_code in transient and attempt < retries:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(f"{case.id} 路由请求失败：HTTP {response.status_code}")
            predictions[case.id] = response.json()
    return predictions


def main() -> int:
    parser = argparse.ArgumentParser(description="能力路由离线/实时评测")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="场景集 JSON")
    parser.add_argument("--predictions", help="离线预测 JSON，id -> route")
    parser.add_argument("--agent-url", help="实时 Agent 地址，例如 http://127.0.0.1:8081")
    parser.add_argument("--token", default=os.environ.get("PLANNING_SERVICE_TOKEN", ""),
                        help="实时模式的服务令牌；默认读 PLANNING_SERVICE_TOKEN")
    parser.add_argument("--student-id", default="900", help="实时模式的学生 ID")
    parser.add_argument("--signing-secret", default=os.environ.get("PLANNING_AGENT_SIGNING_SECRET", ""),
                        help="可选请求签名密钥；留空只发服务令牌")
    parser.add_argument("--retries", type=int, default=2, choices=range(0, 6),
                        help="实时模式对 429/5xx 的重试次数，默认 2")
    parser.add_argument("--output", help="把汇总写到指定 JSON 文件")
    args = parser.parse_args()

    if bool(args.predictions) == bool(args.agent_url):
        parser.error("--predictions 与 --agent-url 必须二选一")
    eval_set = load_eval_set(args.cases)
    if args.predictions:
        predictions = _load_predictions(args.predictions)
    else:
        if not args.token:
            parser.error("实时模式需要 --token 或 PLANNING_SERVICE_TOKEN")
        predictions = asyncio.run(_live_predictions(
            eval_set, args.agent_url, args.token, args.student_id, retries=args.retries,
            signing_secret=args.signing_secret,
        ))
    summary = evaluate(eval_set, predictions)
    payload = summary.model_dump(mode="json")
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
