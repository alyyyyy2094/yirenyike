# -*- coding: utf-8 -*-
"""课程小节目录：优先从 backend 拉 47 节，失败时退回演示 5 节。"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class SectionInfo:
    code: str
    title: str
    uid: str

    @property
    def name(self) -> str:
        return f"{self.code} {self.title}".strip()


DEFAULT_SECTIONS = (
    SectionInfo("2.3", "单链表", "5c073032-3889-4352-8f94-90a84c917944"),
    SectionInfo("3.2", "栈的应用", "3664747b-efe9-4c5d-b63f-054e458eb594"),
    SectionInfo("6.3", "图的遍历", "9e5f790b-c596-4bab-83ea-9b390b12ebba"),
    SectionInfo("6.4", "最小生成树", "7f09579b-0823-4e7a-99a8-eab89ebe830e"),
    SectionInfo("7.2", "线性表上的查找", "a912f931-f026-44f5-9a39-5edccea9b750"),
)


class SectionDirectory:
    def __init__(
        self,
        section_url: str = "",
        backend_url: str = "",
        backend_token: str = "",
        course_id: int = 1,
        ttl_seconds: int = 3600,
    ) -> None:
        self.section_url = section_url.rstrip("/")
        self.backend_url = backend_url.rstrip("/")
        self.backend_token = backend_token
        self.course_id = course_id
        self.ttl_seconds = ttl_seconds
        self._sections: tuple[SectionInfo, ...] = DEFAULT_SECTIONS
        self._loaded_at = 0.0
        self._client = httpx.AsyncClient(timeout=15.0, trust_env=False)
        self._source = "fallback"

    @property
    def source(self) -> str:
        return self._source

    async def ensure(self) -> tuple[SectionInfo, ...]:
        if self._loaded_at and time.monotonic() - self._loaded_at < self.ttl_seconds:
            return self._sections
        await self.refresh()
        return self._sections

    async def refresh(self) -> None:
        url = self.section_url
        headers: dict[str, str] = {}
        if not url and self.backend_url:
            url = f"{self.backend_url}/api/learning/sections/directory"
            if self.backend_token:
                headers["Authorization"] = f"Bearer {self.backend_token}"
        if not url:
            self._loaded_at = time.monotonic()
            return
        try:
            response = await self._client.get(url, params={"course_id": self.course_id}, headers=headers)
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("sections") if isinstance(payload, dict) else None
            sections = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("code") or "").strip()
                title = str(row.get("title") or "").strip()
                uid = str(row.get("uid") or "").strip()
                if code and uid:
                    sections.append(SectionInfo(code, title, uid))
            if sections:
                self._sections = tuple(sections)
                self._source = "backend"
        except Exception:  # noqa: BLE001
            # 目录失败不阻断工具调用；保留演示 5 节作为降级路径。
            pass
        finally:
            self._loaded_at = time.monotonic()

    def resolve(self, text: str) -> SectionInfo | None:
        match = re.search(r"(?<!\d)(\d{1,2}\.\d{1,2})(?!\d)", text)
        if match:
            for section in self._sections:
                if section.code == match.group(1):
                    return section
        for section in sorted(self._sections, key=lambda item: len(item.title), reverse=True):
            if section.title and section.title in text:
                return section
        return None

    def by_code(self, code: str) -> SectionInfo | None:
        return next((section for section in self._sections if section.code == code), None)

    def by_uid(self, uid: str) -> SectionInfo | None:
        return next((section for section in self._sections if section.uid == uid), None)

    def all(self) -> tuple[SectionInfo, ...]:
        return self._sections

    async def close(self) -> None:
        await self._client.aclose()
