# -*- coding: utf-8 -*-
"""高代码会话持久化：优先 backend 会话接口，失败时退回进程内。"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx


@dataclass
class SessionState:
    history: list[dict[str, Any]] = field(default_factory=list)
    last_tutor_id: str = ""
    last_section_uid: str = ""
    updated_at: float = 0.0

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "SessionState":
        value = value or {}
        history = value.get("history")
        return cls(
            history=[item for item in history if isinstance(item, dict)][-20:] if isinstance(history, list) else [],
            last_tutor_id=str(value.get("last_tutor_id") or ""),
            last_section_uid=str(value.get("last_section_uid") or ""),
            updated_at=float(value.get("updated_at") or 0.0),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "history": self.history[-20:],
            "last_tutor_id": self.last_tutor_id,
            "last_section_uid": self.last_section_uid,
            "updated_at": self.updated_at or time.time(),
        }


class MemorySessionStore:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}

    async def load(self, session_id: str) -> SessionState:
        return SessionState.from_dict(copy.deepcopy(self._data.get(session_id)))

    async def save(self, session_id: str, state: SessionState) -> None:
        self._data[session_id] = copy.deepcopy(state.to_dict())


class HttpSessionStore:
    """通过 backend `/api/agentarts/sessions/{id}` 持久化；失败时内存兜底。"""

    def __init__(self, base_url: str, service_token: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self._fallback = MemorySessionStore()
        self._client = httpx.AsyncClient(timeout=15.0, trust_env=False)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.service_token:
            headers["X-Service-Token"] = self.service_token
        return headers

    async def load(self, session_id: str) -> SessionState:
        if not self.base_url:
            return await self._fallback.load(session_id)
        try:
            response = await self._client.get(
                f"{self.base_url}/{quote(session_id, safe='')}", headers=self._headers()
            )
            if response.status_code == 404:
                return SessionState()
            response.raise_for_status()
            return SessionState.from_dict(response.json())
        except Exception:  # noqa: BLE001
            return await self._fallback.load(session_id)

    async def save(self, session_id: str, state: SessionState) -> None:
        await self._fallback.save(session_id, state)
        if not self.base_url:
            return
        try:
            response = await self._client.put(
                f"{self.base_url}/{quote(session_id, safe='')}",
                headers=self._headers(),
                json={
                    "history": state.history[-20:],
                    "last_tutor_id": state.last_tutor_id or None,
                    "last_section_uid": state.last_section_uid or None,
                },
            )
            response.raise_for_status()
        except Exception:  # noqa: BLE001
            # 内存兜底已写入；不阻断本轮回答。
            pass

    async def close(self) -> None:
        await self._client.aclose()


def build_session_store(session_url: str, backend_url: str, service_token: str = ""):
    if session_url:
        return HttpSessionStore(session_url, service_token)
    if backend_url:
        return HttpSessionStore(f"{backend_url}/api/agentarts/sessions", service_token)
    return MemorySessionStore()
