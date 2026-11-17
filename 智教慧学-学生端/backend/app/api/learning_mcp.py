"""学习工作台只读 MCP Streamable HTTP 入口。"""
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.account_scope import account_scope
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_tool_registry import REGISTRY, execute_tool

router = APIRouter()
REGISTERED_TOOLS = REGISTRY
VERSION = "2025-11-25"
SUPPORTED_VERSIONS = {"2025-03-26", "2025-06-18", VERSION}


def _check_origin(request: Request):
    origin = request.headers.get("origin")
    host = request.url.netloc
    if origin and origin not in {
        f"{request.url.scheme}://{host}", *settings.CORS_ORIGINS,
        "http://localhost:8008", "http://127.0.0.1:8008", "http://[::1]:8008",
    }:
        raise HTTPException(403, "不允许此来源调用学习工具。")


@router.get("/mcp")
async def no_stream(request: Request, _user=Depends(get_current_user)):
    _check_origin(request)
    return Response(status_code=405, headers={"Allow": "POST"})


@router.post("/mcp")
async def learning_mcp(request: Request, user=Depends(get_current_user), db=Depends(get_db), _scope=Depends(account_scope)):
    return await serve_mcp(request, db, user["id"])


async def serve_mcp(request, db, student, binding=None):
    _check_origin(request)
    if request.headers.get("mcp-protocol-version", VERSION) not in SUPPORTED_VERSIONS:
        raise HTTPException(400, "不支持此 MCP 版本。")
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "需要 JSON 请求。")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 8192:
            raise HTTPException(413, "学习工具输入太长。")
        data.extend(chunk)

    request_id = None

    def error(code, message):
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    try:
        message = json.loads(data)
    except (ValueError, RecursionError):
        return error(-32700, "无效的 JSON。")
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return error(-32600, "无效的 JSON-RPC 请求。")
    if "id" not in message:
        return Response(status_code=202)
    if type(message["id"]) not in (int, str):
        return error(-32600, "无效的请求编号。")
    request_id = message["id"]
    method, params = message["method"], message.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "参数应为对象。")
    if method == "initialize":
        version = params.get("protocolVersion")
        if not isinstance(version, str) or not isinstance(params.get("clientInfo"), dict) or not isinstance(params.get("capabilities"), dict):
            return error(-32602, "需要协议版本、客户端信息和能力声明。")
        result = {"protocolVersion": version if version in SUPPORTED_VERSIONS else VERSION,
                  "serverInfo": {"name": "learning-workbench", "version": "0.1.0"}, "capabilities": {"tools": {}}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [tool.manifest(assistant=binding is not None, binding=binding) for tool in REGISTRY.values()]}
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in REGISTERED_TOOLS:
            return error(-32602, "找不到此学习工具。")
        if name == "simulate_example":
            await require_answer_tool_access(db, student)
        try:
            value = await execute_tool(name, params.get("arguments", {}), db, student, binding)
            result = {"structuredContent": value, "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
        except ValidationError:
            result = {"isError": True, "content": [{"type": "text", "text": "输入格式不符合要求，请检查工具参数。"}]}
        except HTTPException as exc:
            result = {"isError": True, "structuredContent": {"error": {"code": exc.status_code, "message": str(exc.detail)}},
                      "content": [{"type": "text", "text": str(exc.detail)}]}
        except ValueError as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    else:
        return error(-32601, "不支持此方法。")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}
