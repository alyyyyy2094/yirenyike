# -*- coding: utf-8 -*-
"""最小 MCP Streamable HTTP 客户端：只调用学习工作台的只读工具。"""
from __future__ import annotations

import json
from typing import Any

import httpx


class MCPError(RuntimeError):
    """MCP 返回显式错误。"""


class MCPClient:
    def __init__(self, url: str, token: str = "", protocol: str = "2025-06-18") -> None:
        self.url = url
        self.token = token
        self.protocol = protocol
        self._request_id = 0
        self._client = httpx.AsyncClient(timeout=30.0, trust_env=False)

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "MCP-Protocol-Version": self.protocol,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _post(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._request_id += 1
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": self._request_id, "method": method}
        if params is not None:
            body["params"] = params
        response = await self._client.post(self.url, json=body, headers=self._headers())
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            error = data["error"] or {}
            raise MCPError(str(error.get("message") or error))
        return data.get("result") or {}

    async def initialize(self) -> None:
        try:
            await self._post(
                "initialize",
                {
                    "protocolVersion": self.protocol,
                    "clientInfo": {"name": "yirenyike-highcode-agent", "version": "0.1.0"},
                    "capabilities": {},
                },
            )
        except Exception:
            # 部分只读入口不要求 initialize；失败时继续尝试 tools/list。
            pass

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._post("tools/list")
        tools = result.get("tools") or []
        return [tool for tool in tools if isinstance(tool, dict)]

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self._post("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            structured = result.get("structuredContent") or {}
            error = structured.get("error") if isinstance(structured, dict) else None
            message = (error or {}).get("message") if isinstance(error, dict) else ""
            raise MCPError(message or "学习工具返回错误")
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        content = result.get("content") or []
        if content and isinstance(content, list):
            text = content[0].get("text") if isinstance(content[0], dict) else ""
            try:
                return json.loads(text)
            except (TypeError, ValueError):
                return {"text": text}
        return result

    async def close(self) -> None:
        await self._client.aclose()
