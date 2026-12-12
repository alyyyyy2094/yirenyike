"""AgentArts 与原工作台之间的传输合同。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

WORKSPACE_API = "/api/learning/workspace/runtime"
WORKSPACE_AUDIENCE = "agentarts-workspace"
REQUEST_LIMIT = 1024 * 1024


class WorkspaceInvocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["GET", "POST", "PATCH", "DELETE"]
    path: str = Field(max_length=256, pattern=r"^[A-Za-z0-9_:-]+(/[A-Za-z0-9_:-]+)*$")
    query: str = Field(default="", max_length=8192, pattern=r"^[ -~]*$")
    credential: str = Field(repr=False, min_length=1, max_length=4096)
    body: dict | None = None
    last_event_id: str | None = Field(default=None, max_length=20, pattern=r"^[0-9]+$")


async def bounded_body(request: Request, limit: int = REQUEST_LIMIT) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise OverflowError("请求内容过长")
        data.extend(chunk)
    return bytes(data)
