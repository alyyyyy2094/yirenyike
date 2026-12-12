# -*- coding: utf-8 -*-
"""AgentArts 高代码运行时入口：/ping + /invocations。"""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from agent import TeachingAgent, build_agent

_agent: TeachingAgent | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _agent
    _agent = build_agent()
    try:
        yield
    finally:
        if _agent is not None:
            await _agent.close()


app = FastAPI(title="yirenyike-highcode-agent", lifespan=lifespan)


@app.get("/ping")
async def ping() -> dict[str, str]:
    return {"status": "Healthy"}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "Healthy"}


@app.post("/invocations")
async def invocations(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {"message": str(payload)}

    message = (
        payload.get("message")
        or payload.get("query")
        or payload.get("input")
        or payload.get("prompt")
        or ""
    )
    if not isinstance(message, str):
        message = json.dumps(message, ensure_ascii=False)
    session_id = (
        request.headers.get("x-hw-agentarts-session-id")
        or str(payload.get("session_id") or "")
        or uuid.uuid4().hex
    )[:128]

    if _agent is None:
        return JSONResponse(
            {"response": "Agent 尚未初始化，请稍后重试。", "status": "error"},
            status_code=200,
        )
    try:
        result = await _agent.run(message, session_id=session_id)
        return JSONResponse(
            {
                "response": result.text,
                "status": result.status,
                "tool_calls": result.tool_calls,
                "session_id": result.session_id or session_id,
                "actions": result.actions,
                "visual": result.visual,
                "visual_frames": result.visual_frames,
            },
            status_code=200,
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            {
                "response": f"Agent 执行失败：{type(exc).__name__}",
                "status": "error",
            },
            status_code=200,
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8080)
