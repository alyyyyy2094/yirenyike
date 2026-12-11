# -*- coding: utf-8 -*-
"""AgentArts 正式任务桥客户端：只调用 backend 内部接口，不直连数据库。"""
from __future__ import annotations

import uuid
from typing import Any

import httpx


class WorkbenchError(RuntimeError):
    """正式任务桥返回显式错误。"""


class WorkbenchClient:
    def __init__(self, url: str, token: str, student_id: int) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.student_id = student_id
        self._client = httpx.AsyncClient(timeout=90.0, trust_env=False)

    def _headers(self) -> dict[str, str]:
        return {
            "X-Service-Token": self.token,
            "X-Student-ID": str(self.student_id),
            "Content-Type": "application/json",
        }

    async def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        response = await self._client.request(
            method, self.url + path, headers=self._headers(), json=payload,
        )
        try:
            data = response.json()
        except (TypeError, ValueError):
            data = {}
        if response.status_code != 200:
            detail = data.get("detail") if isinstance(data, dict) else ""
            raise WorkbenchError(str(detail or f"正式任务桥返回 HTTP {response.status_code}"))
        if not isinstance(data, dict):
            raise WorkbenchError("正式任务桥返回格式异常")
        return data

    async def start_task(
        self, *, course_id: int, section_uid: str, goal: str, minutes: int = 20,
    ) -> dict[str, Any]:
        return await self._call("POST", "/runs", {
            "request_id": f"agentarts-{uuid.uuid4().hex[:24]}",
            "course_id": course_id,
            "goal": goal[:400],
            "scope": f"node:{section_uid}",
            "scope_confirmed": True,
            "minutes": max(10, min(int(minutes or 20), 120)),
        })

    async def read_task(self, run_id: str) -> dict[str, Any]:
        return await self._call("GET", f"/runs/{run_id}")

    async def close(self) -> None:
        await self._client.aclose()
