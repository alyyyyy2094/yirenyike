# -*- coding: utf-8 -*-
"""调用 AgentArts 高代码运行时（AGENTARTS_INVOKE_URL + AGENTARTS_API_KEY）。"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
import uuid


def main() -> int:
    url = os.environ.get("AGENTARTS_INVOKE_URL", "").strip()
    key = os.environ.get("AGENTARTS_API_KEY", "").strip()
    if not url or not key:
        print("请先设置 AGENTARTS_INVOKE_URL 和 AGENTARTS_API_KEY", file=sys.stderr)
        return 2
    message = " ".join(sys.argv[1:]).strip() or "读取我 6.3 图的遍历 的学习证据"
    session_id = os.environ.get("AGENTARTS_SESSION_ID") or uuid.uuid4().hex
    body = json.dumps({"message": message}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("Authorization", f"Bearer {key}")
    request.add_header("X-Hw-Agentarts-Session-Id", session_id[:64])
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = json.loads(response.read().decode("utf-8"))
    print(payload.get("response") or json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
