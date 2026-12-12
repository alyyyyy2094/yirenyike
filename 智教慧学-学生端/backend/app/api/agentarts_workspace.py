"""竞赛入口的工作台协议转发。"""
import json
from datetime import timedelta

import httpx
from anyio import CancelScope
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.responses import Response, StreamingResponse

from app.core.agentarts_workspace import ACTION_PATH, WORKSPACE_AUDIENCE, WorkspaceInvocation, bounded_body, workspace_session
from app.core.config import settings
from app.core.deps import get_current_user
from app.core.observability import request_id_headers, trace_headers
from app.core.security import create_access_token

router = APIRouter()


@router.api_route(
    "/workspace/runtime/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def workspace_runtime(request: Request, path: str, user=Depends(get_current_user)):
    if path.startswith("actions/") and (
        request.method != "POST" or not ACTION_PATH.fullmatch(path.removeprefix("actions/"))
    ):
        raise HTTPException(404, "任务接口不在允许范围")
    if path.startswith("_"):
        raise HTTPException(404, "接口不存在")
    if not settings.AGENTARTS_DEMO_ENABLED:
        raise HTTPException(404, "AgentArts 竞赛入口未开启")
    url = settings.AGENTARTS_WORKSPACE_INVOKE_URL.strip()
    key = settings.AGENTARTS_WORKSPACE_API_KEY.get_secret_value().strip()
    if not url or not key:
        raise HTTPException(503, "AgentArts 工作台运行时未配置")

    try:
        raw = await bounded_body(request)
        invocation = WorkspaceInvocation(
            method=request.method,
            path=path,
            query=request.scope["query_string"].decode("ascii"),
            body=json.loads(raw) if raw else None,
            last_event_id=request.headers.get("Last-Event-ID"),
            credential=create_access_token(
                {"sub": str(user["id"]), "user_type": "student", "aud": WORKSPACE_AUDIENCE},
                expires_delta=timedelta(seconds=90),
            ),
        )
    except OverflowError:
        raise HTTPException(413, "工作台请求内容过长") from None
    except (ValidationError, ValueError):
        raise HTTPException(400, "工作台请求格式无效") from None

    headers = {
        "Authorization": f"Bearer {key}",
        "X-Hw-Agentarts-Session-Id": workspace_session(user['id']),
        "Accept": request.headers.get("Accept", "application/json"),
        **request_id_headers(),
        **trace_headers(),
    }
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.AGENTARTS_TIMEOUT_SECONDS, connect=5.0),
        trust_env=False, follow_redirects=False,
    )
    streaming = False
    try:
        response = await client.send(
            client.build_request("POST", url, json=invocation.model_dump(), headers=headers),
            stream=True,
        )
        content_type = response.headers.get("Content-Type", "application/json")
        response_headers = {"Content-Type": content_type, "Cache-Control": "private, no-store"}
        if response.is_success and content_type.split(";", 1)[0] == "text/event-stream":
            async def events():
                try:
                    async for chunk in response.aiter_bytes():
                        yield chunk
                finally:
                    with CancelScope(shield=True):
                        await client.aclose()

            streaming = True
            return StreamingResponse(
                events(), status_code=response.status_code,
                headers={**response_headers, "X-Accel-Buffering": "no"},
            )

        data = await response.aread()
        if response.is_error and response.headers.get("X-Workbench-Response") != "1":
            raise HTTPException(502, "AgentArts 网关未能执行工作台请求")
        return Response(data, status_code=response.status_code, headers=response_headers)
    except httpx.TimeoutException:
        raise HTTPException(504, "AgentArts 工作台响应超时") from None
    except httpx.HTTPError:
        raise HTTPException(502, "AgentArts 工作台暂不可达") from None
    finally:
        if not streaming:
            await client.aclose()
