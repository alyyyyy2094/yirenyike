"""Agent 分层压测脚本。

默认只压 ``/health``，不调用模型、不产生费用。压业务端点时需显式传
``--payload``，并确认测试账号、服务令牌和模型预算。

示例（agents/learning_agent 目录）：
  python tools/load_test_service.py --requests 200 --concurrency 20
  python tools/load_test_service.py --method POST --path /route-capability \
      --payload tools/fixtures/route_practice.json --token ... --student-id 900
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from learning_agent.signing import signature_headers  # noqa: E402


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return ordered[index]


async def run(args) -> dict:
    headers = {}
    if args.token:
        headers["X-Service-Token"] = args.token
    if args.student_id:
        headers["X-Student-ID"] = args.student_id
    payload = None
    body = None
    if args.payload:
        payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"

    semaphore = asyncio.Semaphore(args.concurrency)
    latencies: list[float] = []
    statuses: dict[str, int] = {}
    errors: list[str] = []

    async with httpx.AsyncClient(
        base_url=args.base_url,
        timeout=args.timeout,
        limits=httpx.Limits(max_connections=args.concurrency,
                            max_keepalive_connections=args.concurrency),
    ) as client:
        async def one() -> None:
            async with semaphore:
                started = time.perf_counter()
                request_headers = dict(headers)
                if body is not None:
                    # 每个请求必须使用新 nonce；复用同一签名会被防重放拒绝。
                    request_headers.update(signature_headers(
                        args.signing_secret, args.method, args.path, body,
                    ))
                try:
                    response = await client.request(
                        args.method, args.path, headers=request_headers,
                        content=body if body is not None else None,
                    )
                    statuses[str(response.status_code)] = statuses.get(str(response.status_code), 0) + 1
                    if response.status_code >= 400:
                        errors.append(f"HTTP {response.status_code}: {response.text[:200]}")
                except Exception as exc:  # noqa: BLE001 - 压测需要记录任意连接错误
                    errors.append(f"{type(exc).__name__}: {exc}")
                finally:
                    latencies.append((time.perf_counter() - started) * 1000)

        started = time.perf_counter()
        await asyncio.gather(*(one() for _ in range(args.requests)))
        elapsed = max(0.001, time.perf_counter() - started)

    report = {
        "base_url": args.base_url,
        "method": args.method,
        "path": args.path,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "elapsed_seconds": round(elapsed, 3),
        "requests_per_second": round(args.requests / elapsed, 2),
        "status_counts": statuses,
        "error_count": len(errors),
        "errors": errors[:20],
        "latency_ms": {
            "mean": round(statistics.fmean(latencies), 2) if latencies else 0,
            "p50": round(_percentile(latencies, 0.50), 2),
            "p95": round(_percentile(latencies, 0.95), 2),
            "p99": round(_percentile(latencies, 0.99), 2),
            "max": round(max(latencies), 2) if latencies else 0,
        },
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent 分层压测（默认不调用模型）")
    parser.add_argument("--base-url", default="http://127.0.0.1:8081")
    parser.add_argument("--method", choices=("GET", "POST"), default="GET")
    parser.add_argument("--path", default="/health")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--token", default="")
    parser.add_argument("--student-id", default="")
    parser.add_argument("--signing-secret", default=os.environ.get("PLANNING_SIGNING_SECRET", ""),
                        help="可选请求签名密钥；留空只发服务令牌")
    parser.add_argument("--payload", type=Path, default=None,
                        help="POST JSON 文件；不传则只压不调用模型的端点")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--fail-on-error", action="store_true",
                        help="出现 HTTP 5xx 或连接错误时返回非零退出码")
    args = parser.parse_args()
    if args.method == "POST" and args.payload is None:
        parser.error("POST 压测必须提供 --payload")
    if args.requests < 1 or args.concurrency < 1:
        parser.error("--requests 与 --concurrency 必须大于 0")

    report = asyncio.run(run(args))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text + "\n", encoding="utf-8")
    if args.fail_on_error and report["error_count"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
