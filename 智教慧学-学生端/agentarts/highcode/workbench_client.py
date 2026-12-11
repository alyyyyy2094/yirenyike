# -*- coding: utf-8 -*-
"""AgentArts 正式任务桥客户端：只调用 backend 内部接口，不直连数据库。

2026-12-12 起覆盖完整正式任务生命周期。所有写操作仍由 backend
`LearningWriteEntry` 执行；本客户端只传递受控命令并读取投影结果。
"""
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

    async def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        response = await self._client.request(
            method, self.url + path, headers=self._headers(), json=payload,
        )
        try:
            data = response.json()
        except (TypeError, ValueError):
            data = {}
        if response.status_code != 200:
            detail: Any = data.get("detail") if isinstance(data, dict) else ""
            if isinstance(detail, dict):
                detail = detail.get("message") or detail.get("code") or ""
            raise WorkbenchError(str(detail or f"正式任务桥返回 HTTP {response.status_code}"))
        return data

    @staticmethod
    def _request(prefix: str) -> str:
        return f"agentarts-{prefix}-{uuid.uuid4().hex[:24]}"

    # ------------------------------------------------------------------ 任务

    async def list_tasks(self, *, limit: int = 10, resumable: bool = False) -> dict[str, Any]:
        data = await self._call(
            "GET", f"/runs?limit={max(1, min(int(limit or 10), 50))}&resumable={'true' if resumable else 'false'}",
        )
        return {"runs": data if isinstance(data, list) else []}

    async def current_task(self) -> dict[str, Any]:
        return await self._call("GET", "/current")

    async def start_task(
        self, *, course_id: int, section_uid: str, goal: str, minutes: int = 20,
    ) -> dict[str, Any]:
        return await self._call("POST", "/runs", {
            "request_id": self._request("start"),
            "course_id": course_id,
            "goal": goal[:400],
            "scope": f"node:{section_uid}",
            "scope_confirmed": True,
            "minutes": max(10, min(int(minutes or 20), 120)),
        })

    async def read_task(self, run_id: str) -> dict[str, Any]:
        return await self._call("GET", f"/runs/{run_id}")

    async def command(self, action: str) -> dict[str, Any]:
        return await self._call("POST", "/current/commands", {
            "request_id": self._request("command"),
            "expected_version": (await self.current_task())["version"],
            "action": action,
        })

    async def delete_task(self, run_id: str) -> dict[str, Any]:
        return await self._call("DELETE", f"/runs/{run_id}")

    # ------------------------------------------------------------------ 活动与作答

    async def enter(self) -> dict[str, Any]:
        return await self._call("POST", "/current/enter", {})

    async def acknowledge(self) -> dict[str, Any]:
        return await self._call("POST", "/current/acknowledge", {})

    async def answer(self, answer: str) -> dict[str, Any]:
        return await self._call("POST", "/current/answer", {"answer": answer[:2000]})

    async def warmup(self, answer: str) -> dict[str, Any]:
        return await self._call("POST", "/current/warmup", {"answer": answer[:200]})

    async def hint(self) -> dict[str, Any]:
        return await self._call("POST", "/current/hint", {})

    async def tutor(
        self, question: str, *, request_kind: str = "explanation", related_sources: bool = True,
    ) -> dict[str, Any]:
        return await self._call("POST", "/current/tutor", {
            "question": question[:1000],
            "request_kind": "hint" if request_kind == "hint" else "explanation",
            "related_sources": bool(related_sources),
        })

    async def diagnose(self) -> dict[str, Any]:
        return await self._call("POST", "/current/diagnose", {})

    async def retry_practice(self) -> dict[str, Any]:
        return await self._call("POST", "/current/retry-practice", {})

    async def replace(self) -> dict[str, Any]:
        return await self._call("POST", "/current/replace", {})

    async def recover(self) -> dict[str, Any]:
        return await self._call("POST", "/current/recover", {})

    async def attempt_result(self, attempt_id: str) -> dict[str, Any]:
        return await self._call("GET", f"/attempts/{attempt_id}/result")

    async def attempt_diagnosis(self, attempt_id: str) -> list[dict[str, Any]]:
        data = await self._call("GET", f"/attempts/{attempt_id}/diagnosis")
        return data if isinstance(data, list) else []

    async def submit_checks(self, run_id: str, diagnosis_id: str, answers: dict[str, str]) -> dict[str, Any]:
        return await self._call("POST", f"/diagnoses/{diagnosis_id}/checks", {
            "run_id": run_id,
            "answers": answers,
        })

    async def close(self) -> None:
        await self._client.aclose()
