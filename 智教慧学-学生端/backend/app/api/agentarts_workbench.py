"""AgentArts 高代码运行时的正式任务内部桥。

只允许服务令牌 + 指定演示学生调用；正式写入复用 `LearningWriteEntry`，
不复制判分、掌握度、SM-2 或任务状态机。highcode 不直接连接业务数据库。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.core.deps import verify_service_token
from app.core.database import get_db
from app.schemas.learning_run import ControlRun, CreateRun
from app.services.learning_run_service import LearningRunService
from app.services.learning_write_entry import LearningWriteEntry

router = APIRouter(dependencies=[Depends(verify_service_token)])


class AgentArtsWorkbenchActivity(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    mode: str
    status: str


class AgentArtsWorkbenchRun(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    course_id: int
    goal: str
    scope: str
    minutes: int
    version: int
    status: str
    phase: str
    current_activity_id: str | None = None
    section_uid: str | None = None
    activities: list[AgentArtsWorkbenchActivity] = Field(default_factory=list)


def _project_run(value: dict) -> dict:
    """只返回任务身份、进度和步骤标题；不返回题目、答案、辅导或诊断正文。"""
    return {
        "id": value["id"],
        "course_id": value["course_id"],
        "goal": value["goal"],
        "scope": value["scope"],
        "minutes": value["minutes"],
        "version": value["version"],
        "status": value["status"],
        "phase": value["phase"],
        "current_activity_id": value.get("current_activity_id"),
        "section_uid": value.get("section_uid"),
        "activities": [
            {
                "id": item["id"],
                "title": item["title"],
                "mode": item["mode"],
                "status": item["status"],
            }
            for item in value.get("activities") or []
        ],
    }


async def _demo_student(x_student_id: str = Header(default="")) -> int:
    if not settings.AGENTARTS_WORKBENCH_ENABLED:
        raise HTTPException(404, "AgentArts 正式任务桥未开启。")
    if settings.AGENTARTS_DEMO_STUDENT_ID <= 0:
        raise HTTPException(503, "AgentArts 正式任务桥未配置演示学生。")
    try:
        student = int(x_student_id)
    except (TypeError, ValueError):
        raise HTTPException(401, "缺少有效的学生身份。") from None
    if student != settings.AGENTARTS_DEMO_STUDENT_ID:
        raise HTTPException(403, "该学生不在 AgentArts 演示白名单内。")
    return student


@router.post("/runs", response_model=AgentArtsWorkbenchRun)
async def create_learning_run(
    data: CreateRun,
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    result = await LearningWriteEntry(db).create_run(student, data)
    return _project_run(result)


@router.get("/runs/{run_id}", response_model=AgentArtsWorkbenchRun)
async def read_learning_run(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    result = await LearningRunService().read(db, student, run_id)
    return _project_run(result)


@router.post("/runs/{run_id}/commands", response_model=AgentArtsWorkbenchRun)
async def control_learning_run(
    data: ControlRun,
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    result = await LearningWriteEntry(db).control_run(student, run_id, data)
    return _project_run(result)
