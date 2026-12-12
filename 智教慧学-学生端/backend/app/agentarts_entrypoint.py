"""以 AgentArts 入站协议托管原工作台 FastAPI 应用。"""
import json
from datetime import timedelta

from jose import JWTError, jwt
from pydantic import ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

from app.core.agentarts_workspace import (
    REQUEST_LIMIT, WORKSPACE_API, WORKSPACE_AUDIENCE, WorkspaceInvocation, bounded_body,
)
from app.core.config import settings
from app.core.security import create_access_token
from app.main import app as backend


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        await backend(scope, receive, send)
        return
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    if scope["type"] != "http":
        return

    if scope["path"] == "/ping" and scope["method"] == "GET":
        await JSONResponse({"status": "Healthy"})(scope, receive, send)
        return
    if scope["path"] != "/invocations" or scope["method"] != "POST":
        await JSONResponse({"detail": "接口不存在"}, status_code=404)(scope, receive, send)
        return

    request = Request(scope, receive)
    try:
        raw = await bounded_body(request, 2 * REQUEST_LIMIT)
        invocation = WorkspaceInvocation.model_validate_json(raw)
    except ClientDisconnect:
        return
    except OverflowError:
        await JSONResponse({"detail": "工作台请求内容过长"}, status_code=413)(scope, receive, send)
        return
    except ValidationError:
        await JSONResponse({"detail": "工作台请求格式无效"}, status_code=400)(scope, receive, send)
        return

    try:
        principal = jwt.decode(
            invocation.credential, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
            audience=WORKSPACE_AUDIENCE, options={"require_exp": True, "require_sub": True, "require_aud": True},
        )
        if principal.get("user_type") != "student" or not 0 < int(principal["sub"]) < 2**63:
            raise ValueError()
    except (JWTError, TypeError, ValueError):
        await JSONResponse({"detail": "无效的工作台委托"}, status_code=401)(scope, receive, send)
        return

    token = create_access_token(
        {"sub": principal["sub"], "user_type": "student"}, expires_delta=timedelta(seconds=60),
    )
    body = json.dumps(invocation.body, ensure_ascii=False).encode("utf-8") if invocation.body is not None else b""
    headers = [
        (name, value) for name, value in scope["headers"]
        if name in {b"accept", b"traceparent", b"x-request-id"}
    ]
    headers.extend([
        (b"authorization", f"Bearer {token}".encode("ascii")),
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ])
    if invocation.last_event_id is not None:
        headers.append((b"last-event-id", invocation.last_event_id.encode("ascii")))
    path = f"{WORKSPACE_API}/{invocation.path}"
    native_scope = {
        **scope, "method": invocation.method, "path": path, "raw_path": path.encode("ascii"),
        "query_string": invocation.query.encode("ascii"), "headers": headers,
    }

    delivered = False

    async def native_receive():
        nonlocal delivered
        if delivered:
            return await receive()
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def native_send(message):
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message["headers"], (b"x-workbench-response", b"1")]}
        await send(message)

    await backend(native_scope, native_receive, native_send)
