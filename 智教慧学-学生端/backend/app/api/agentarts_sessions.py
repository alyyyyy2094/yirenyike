"""AgentArts 高代码运行时的会话接口；只由服务令牌调用。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from app.core.deps import verify_service_token
from app.services.agentarts_session_store import get_session, put_session

router = APIRouter()


class AgentArtsMessage(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    role: Literal["user", "assistant", "system"]
    content: str = Field(min_length=1, max_length=8000)


class AgentArtsSessionPayload(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    history: list[AgentArtsMessage] = Field(default_factory=list, max_length=40)
    last_tutor_id: str | None = Field(default=None, min_length=8, max_length=100)
    last_section_uid: str | None = Field(default=None, min_length=1, max_length=160)


class AgentArtsSessionRead(AgentArtsSessionPayload):
    session_id: str
    updated_at: str


@router.get(
    "/sessions/{session_id}",
    response_model=AgentArtsSessionRead,
    dependencies=[Depends(verify_service_token)],
)
async def read_session(
    session_id: str = Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
):
    value = await get_session(session_id)
    if value is None:
        raise HTTPException(404, "会话不存在或已过期")
    return {"session_id": session_id, **value}


@router.put(
    "/sessions/{session_id}",
    response_model=AgentArtsSessionRead,
    dependencies=[Depends(verify_service_token)],
)
async def write_session(
    data: AgentArtsSessionPayload,
    session_id: str = Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
):
    value = data.model_dump()
    value["updated_at"] = datetime.now(timezone.utc).isoformat()
    await put_session(session_id, value)
    return {"session_id": session_id, **value}
