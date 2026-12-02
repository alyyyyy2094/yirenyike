r"""目标环境发布前预检：服务、TLS、数据库、灰度与回退前置条件。

默认只读；不会修改环境变量、不会发正式写命令、不会调用真实模型。
`/rollout` 需要学生 JWT，沿用 `check_phase3_target.py` 的登录方式：

  python -B tools/check_release_target.py \
    --backend-url https://target-a.example --backend-url https://target-b.example \
    --agent-url https://agent.example --ai-url https://ai.example \
    --frontend-url https://target.example \
    --database-url postgresql://readonly@db.example/chuma \
    --email $env:RELEASE_PREFLIGHT_EMAIL --course-id 1 --expect-head 058 \
    --previous-frontend-build D:\release\frontend-previous \
    --check-tls --json-out ..\_dbbackup\release-preflight.json --strict

目标库必须使用只读账号或独立预检账号；不要把密码写进命令历史或文档。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import ssl
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TOOLS))

from check_phase3_target import auth_headers, consistency, database_report, probe_instance  # noqa: E402
from teaching_runtime_rollout import verify as rollback_verify  # noqa: E402


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tls_report(url: str, timeout: float) -> dict:
    """按 SNI 建链并返回证书到期天数；失败即阻断。"""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return {"url": url, "checked": False, "reason": "非 HTTPS"}
    host, port = parsed.hostname, parsed.port or 443
    if not host:
        return {"url": url, "checked": False, "error": "URL 缺少主机名"}
    try:
        context = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                cert = tls.getpeercert() or {}
                expires = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(
                    tzinfo=timezone.utc
                )
        remaining = expires - datetime.now(timezone.utc)
        return {
            "url": url, "checked": True, "host": host, "port": port,
            "not_after": expires.isoformat(), "days_remaining": remaining.total_seconds() / 86400,
        }
    except Exception as exc:  # noqa: BLE001 - 预检需要把网络/TLS 错误转成报告
        return {"url": url, "checked": False, "error": f"{type(exc).__name__}: {exc}"}


def previous_build_report(path: str | None) -> dict:
    if not path:
        return {"checked": False, "reason": "未提供 --previous-frontend-build"}
    target = Path(path)
    return {
        "checked": True,
        "path": str(target.resolve()),
        "exists": target.exists(),
        "is_dir": target.is_dir(),
        "index_exists": (target / "index.html").exists(),
    }


async def probe_backend(client: httpx.AsyncClient, base_url: str, headers: dict,
                        course_id: int) -> dict:
    report = await probe_instance(client, base_url, headers, course_id)
    for key in ("health", "ready"):
        response = report[key]
        if isinstance(response.get("body"), str):
            response["body"] = response["body"][:300]
    return report


async def probe_simple(client: httpx.AsyncClient, url: str, expect_html: bool = False) -> dict:
    try:
        response = await client.get(url)
        body = response.text or ""
        item = {"url": url, "status": response.status_code, "content_type": response.headers.get("content-type", "")}
        if expect_html:
            item["html_ok"] = "<div id=\"app\"" in body or "<html" in body.lower()
        else:
            item["body"] = body[:300]
        return item
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "status": None, "error": f"{type(exc).__name__}: {exc}"}


async def main() -> None:
    parser = argparse.ArgumentParser(description="目标环境发布前预检")
    parser.add_argument("--backend-url", action="append", default=[])
    parser.add_argument("--agent-url", action="append", default=[])
    parser.add_argument("--ai-url", action="append", default=[])
    parser.add_argument("--frontend-url", action="append", default=[])
    parser.add_argument("--database-url")
    parser.add_argument("--course-id", type=int, default=1)
    parser.add_argument("--student-id", type=int)
    parser.add_argument("--email")
    parser.add_argument("--password")
    parser.add_argument("--token")
    parser.add_argument("--expect-head")
    parser.add_argument("--previous-frontend-build")
    parser.add_argument("--check-tls", action="store_true")
    parser.add_argument("--tls-warn-days", type=float, default=30)
    parser.add_argument("--tls-block-days", type=float, default=7)
    parser.add_argument("--json-out")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--timeout", type=float, default=20)
    args = parser.parse_args()
    args.backend_url = args.backend_url or ["http://127.0.0.1:8006"]

    blockers: list[str] = []
    warnings: list[str] = []
    report: dict = {
        "generated_at": now(),
        "backend_urls": args.backend_url,
        "agent_urls": args.agent_url,
        "ai_urls": args.ai_url,
        "frontend_urls": args.frontend_url,
    }

    try:
        headers, auth = await auth_headers(args, args.backend_url[0])
        report["auth"] = auth
        async with httpx.AsyncClient(trust_env=False, timeout=args.timeout) as client:
            instances = await asyncio.gather(
                *(probe_backend(client, base_url, headers, args.course_id)
                  for base_url in args.backend_url)
            )
            report["backends"] = instances
            for item in instances:
                if item["health"]["status"] != 200:
                    blockers.append(f"{item['base_url']} /health 非 200")
                if item["ready"]["status"] != 200:
                    blockers.append(f"{item['base_url']} /ready 非 200")
                if item["rollout"]["status"] != 200:
                    blockers.append(f"{item['base_url']} rollout 非 200")
            consistency_report, consistency_blockers, consistency_warnings = consistency(instances)
            report["rollout_consistency"] = consistency_report
            blockers.extend(consistency_blockers)
            warnings.extend(consistency_warnings)

            agent, ai, frontend = await asyncio.gather(
                asyncio.gather(*(probe_simple(client, f"{url.rstrip('/')}/health") for url in args.agent_url)),
                asyncio.gather(*(probe_simple(client, f"{url.rstrip('/')}/health") for url in args.ai_url)),
                asyncio.gather(*(probe_simple(client, url, expect_html=True) for url in args.frontend_url)),
            )
            report["agents"] = agent
            report["ai_services"] = ai
            report["frontends"] = frontend
            for item in agent:
                if item.get("status") != 200:
                    blockers.append(f"Agent /health 非 200：{item['url']}")
            for item in ai:
                if item.get("status") != 200:
                    blockers.append(f"AI /health 非 200：{item['url']}")
            for item in frontend:
                if item.get("status") != 200:
                    blockers.append(f"前端页面非 200：{item['url']}")
                elif not item.get("html_ok"):
                    warnings.append(f"前端页面未识别到应用挂载点：{item['url']}")

            report["database"] = await database_report(
                args.database_url, expect_head=args.expect_head, student_id=args.student_id or auth.get("student_id"),
            )
            if report["database"].get("checked"):
                db = report["database"]
                if db.get("head_match") is False:
                    blockers.append(f"迁移 head {db['alembic_version']} 与期望 {db['expected_head']} 不一致")
                missing = [name for name, ok in db["tables"].items() if not ok]
                if missing:
                    blockers.append(f"缺少运行时表：{missing}")
                if db.get("unknown_effects"):
                    blockers.append(f"存在 {db['unknown_effects']} 条 unknown 效果，需人工核对")
                if db.get("duplicate_event_seq"):
                    blockers.append("存在重复事件 seq")

                rollback = await rollback_verify(args.database_url)
                report["rollback"] = rollback
                if not rollback["rollback_safe_to_read"]:
                    blockers.append("旧任务/回执表不可读，不能声明回退安全")
                if rollback["unknown_effects"]:
                    blockers.append("回退核对仍有 unknown 效果")
            else:
                warnings.append("未提供 --database-url，未核对迁移 head、运行时表与回退账本")

            report["previous_frontend_build"] = previous_build_report(args.previous_frontend_build)
            if report["previous_frontend_build"].get("checked"):
                build = report["previous_frontend_build"]
                if not build["exists"] or not build["index_exists"]:
                    blockers.append("上一版前端构建缺失，无法按计划回滚旧界面")
            else:
                warnings.append("未提供上一版前端构建路径；旧工作台回退只能依赖发布系统保留的产物")

            if args.check_tls:
                urls = [*args.backend_url, *args.agent_url, *args.ai_url, *args.frontend_url]
                unique = sorted({url for url in urls if url.startswith("https://")})
                tls = await asyncio.gather(*(asyncio.to_thread(tls_report, url, args.timeout) for url in unique))
                report["tls"] = tls
                for item in tls:
                    if not item.get("checked"):
                        blockers.append(f"TLS 检查失败：{item['url']} {item.get('error') or item.get('reason')}")
                    elif item["days_remaining"] < args.tls_block_days:
                        blockers.append(f"TLS 证书剩余 {item['days_remaining']:.1f} 天：{item['url']}")
                    elif item["days_remaining"] < args.tls_warn_days:
                        warnings.append(f"TLS 证书剩余 {item['days_remaining']:.1f} 天：{item['url']}")
            else:
                warnings.append("未启用 --check-tls，未核对证书有效期")
    except Exception as exc:  # noqa: BLE001
        blockers.append(f"预检执行失败：{type(exc).__name__}: {exc}")

    report["blockers"] = blockers
    report["warnings"] = warnings
    report["ready"] = not blockers
    output = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(output)
    if args.json_out:
        Path(args.json_out).write_text(output + "\n", encoding="utf-8")
    if args.strict and blockers:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
