"""AgentArts 与原工作台之间的传输合同。"""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

from app.core.config import settings

WORKSPACE_API = "/api/learning/workspace/runtime"
WORKSPACE_AUDIENCE = "agentarts-workspace"
REQUEST_LIMIT = 1024 * 1024


def workspace_session(student):
    # 同一学生的前台与恢复委托共用沙箱；发新镜像时切换前缀强制新沙箱。
    return f"{settings.AGENTARTS_WORKSPACE_SESSION_PREFIX}{student}"


# 只代理工作台任务区已经开放的学生写操作，仍走原学生鉴权与命令校验。
ACTION_PATH = re.compile(
    r"(?:goals/(?:resolve|understand|sessions(?:/[\w-]+/(?:messages|confirmation))?)"
    r"|targets/resolve|chapters/summary|courses/route|sections/(?:diagnose|ask|tutor)|examples/resolve"
    r"|runs(?:/[\w-]+/(?:commands|source/resolve|adjustments/[\w-]+/[\w-]+))?"
    r"|activities/[\w-]+/(?:enter|acknowledge|warmup-check|tutor)"
    r"|attempts/[\w-]+/(?:help|submit|replace|retry-practice|explain|recover|tutor|diagnose|workspace-coaching)"
    r"|diagnoses/[\w-]+/checks)"
)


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
