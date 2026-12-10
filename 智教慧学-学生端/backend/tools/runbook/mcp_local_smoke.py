# -*- coding: utf-8 -*-
"""本地 MCP 只读冒烟：用演示学生 JWT 调 tools/list / tools/call。

不打印 JWT，不写业务库。默认读取工程外 .env 的 JWT_SECRET_KEY 生成 24h 演示 token。
用法（backend 目录）：
    python tools/runbook/mcp_local_smoke.py --env-file G:\...\.env
    python tools/runbook/mcp_local_smoke.py --env-file ... --call read_learning_evidence --args '{"course_id":1,"section_uid":"...","limit":5}'
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from jose import jwt


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def make_token(secret: str, algorithm: str, student_id: int, hours: int) -> str:
    return jwt.encode(
        {"sub": str(student_id), "user_type": "student",
         "exp": datetime.now(timezone.utc) + timedelta(hours=hours)},
        secret,
        algorithm=algorithm,
    )


def rpc(url: str, token: str, body: dict[str, object]) -> tuple[int, dict[str, object]]:
    response = httpx.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "MCP-Protocol-Version": "2025-11-25",
        },
        json=body,
        timeout=30,
    )
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {"text": response.text[:1000]}


def main() -> int:
    parser = argparse.ArgumentParser(description="本地 MCP 只读冒烟")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--student-id", type=int, default=66)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--url", default="http://127.0.0.1:8006/api/learning/mcp")
    parser.add_argument("--call", default="", help="可选：tools/call 的工具名")
    parser.add_argument("--args", default="{}", help="tools/call 的参数 JSON")
    parser.add_argument("--args-file", type=Path, default=None, help="从文件读取 tools/call 参数 JSON")
    args = parser.parse_args()

    env = load_env(args.env_file)
    secret = env.get("JWT_SECRET_KEY", "")
    algorithm = env.get("JWT_ALGORITHM", "HS256")
    if not secret:
        print("JWT_SECRET_KEY 缺失")
        return 2

    token = make_token(secret, algorithm, args.student_id, args.hours)
    status, data = rpc(args.url, token, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    print("tools/list status:", status)
    tools = data.get("result", {}).get("tools", []) if isinstance(data, dict) else []
    print("tools:", [item.get("name") for item in tools])

    if args.call:
        try:
            raw_args = args.args_file.read_text(encoding="utf-8") if args.args_file else args.args
            call_args = json.loads(raw_args)
        except (json.JSONDecodeError, OSError):
            print("--args/--args-file 不是合法 JSON")
            return 2
        status, data = rpc(args.url, token, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": args.call, "arguments": call_args},
        })
        print("tools/call status:", status)
        result = data.get("result", {}) if isinstance(data, dict) else {}
        print(json.dumps(result, ensure_ascii=False)[:2000])
    return 0 if status == 200 and tools else 2


if __name__ == "__main__":
    raise SystemExit(main())
