"""学习记忆保留清理内部接口：计划、审批执行与监控。

只供服务令牌调用；学生接口不暴露清理候选或审批能力。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import verify_service_token
from app.schemas.learning_gateway_out import DynamicJSON
from app.services.learning_memory_maintenance import (
    ApprovalInvalid,
    LearningMemoryMaintenanceService,
    PlanChanged,
    public_plan,
)

router = APIRouter()


class MaintenancePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: int | None = Field(default=None, gt=0)
    course_id: int | None = Field(default=None, gt=0)
    evidence_retention_days: int = Field(default=365, ge=1, le=3650)
    max_evidence_per_anchor: int = Field(default=20, ge=1, le=200)
    deleted_retention_days: int = Field(default=90, ge=1, le=3650)


class MaintenanceApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: dict[str, Any]
    approval_token: str = Field(min_length=1, max_length=128)


@router.post("/internal/learning-memory/maintenance/plan")
async def create_maintenance_plan(
    data: MaintenancePlanRequest,
    _: None = Depends(verify_service_token),
    db: AsyncSession = Depends(get_db),
):
    """生成只读清理计划；不会修改记忆。"""
    plan = await LearningMemoryMaintenanceService().build_plan(
        db,
        student_id=data.student_id,
        course_id=data.course_id,
        evidence_retention_days=data.evidence_retention_days,
        max_evidence_per_anchor=data.max_evidence_per_anchor,
        deleted_retention_days=data.deleted_retention_days,
    )
    return public_plan(plan)


@router.post("/internal/learning-memory/maintenance/apply")
async def apply_maintenance_plan(
    data: MaintenanceApplyRequest,
    _: None = Depends(verify_service_token),
    db: AsyncSession = Depends(get_db),
):
    """校验审批令牌和当前候选集后执行清理。"""
    service = LearningMemoryMaintenanceService()
    try:
        return await service.apply_plan(db, data.plan, data.approval_token)
    except ApprovalInvalid as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except PlanChanged as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": str(exc), "current_plan": public_plan(exc.current_plan)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/internal/learning-memory/maintenance/status", response_model=DynamicJSON)
async def maintenance_status(
    _: None = Depends(verify_service_token),
    db: AsyncSession = Depends(get_db),
):
    """返回本进程计数、当前待审批候选和最近错误，供监控抓取。"""
    service = LearningMemoryMaintenanceService()
    plan = await service.build_plan(db, record=False)
    pending = {
        "plan_id": plan["plan_id"],
        "generated_at": plan["created_at"],
        "expires_at": plan["expires_at"],
        **plan["summary"],
    }
    return service.status(pending=pending)
