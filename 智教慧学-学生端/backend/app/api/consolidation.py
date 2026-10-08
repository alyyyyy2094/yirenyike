"""P1 巩固闭环路由 — 卡点本 / SM-2 复习队列 / 偏好设置。

全部严格学生认证（get_current_user），身份来自登录、不接受指定其他学生。
对应 docs/plans/智教慧学-个性化落地方案.md 方向三 3.1 / 方向四 4.2 与 planned.ts 契约。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.consolidation import (
    PreferenceOut,
    PreferenceUpdate,
    ReviewDueResponse,
    ReviewForecastDay,
    ReviewGradeRequest,
    ReviewItemOut,
    StuckPointCreate,
    StuckPointItem,
    StuckPointRedo,
    StuckPointUpdate,
)
from app.services.consolidation_service import (
    PreferenceService,
    ReviewService,
    StuckPointService,
)

router = APIRouter()


# ---------------- 卡点本 ----------------

@router.get("/stuck-points", response_model=list[StuckPointItem])
async def list_stuck_points(status: str | None = Query(default=None),
                            kg_node_name: str | None = Query(default=None),
                            user: dict = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    return await StuckPointService().list_points(user["id"], db, status, kg_node_name)


@router.post("/stuck-points", response_model=StuckPointItem)
async def create_stuck_point(data: StuckPointCreate,
                             user: dict = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    return await StuckPointService().create(user["id"], data, db)


@router.put("/stuck-points/{point_id}", response_model=StuckPointItem)
async def update_stuck_point(point_id: int, data: StuckPointUpdate,
                             user: dict = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    point = await StuckPointService().update(user["id"], point_id, data, db)
    if point is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="卡点不存在")
    return point


@router.delete("/stuck-points/{point_id}")
async def delete_stuck_point(point_id: int,
                             user: dict = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    ok = await StuckPointService().delete(user["id"], point_id, db)
    if not ok:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="卡点不存在")
    return {"deleted": True}


@router.post("/stuck-points/{point_id}/redo", response_model=StuckPointRedo)
async def redo_stuck_point(point_id: int,
                           user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    result = await StuckPointService().redo(user["id"], point_id, db)
    if result is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="卡点不存在")
    return result


# ---------------- SM-2 复习队列 ----------------

@router.get("/review/due", response_model=ReviewDueResponse)
async def review_due(limit: int = Query(default=100, ge=1, le=500),
                     user: dict = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    return await ReviewService().due_items(user["id"], db, limit)


@router.get("/review/forecast", response_model=list[ReviewForecastDay])
async def review_forecast(days: int = Query(default=7, ge=1, le=30),
                          user: dict = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    return await ReviewService().forecast(user["id"], db, days)


@router.post("/review/{item_id}/grade", response_model=ReviewItemOut)
async def review_grade(item_id: int, data: ReviewGradeRequest,
                       user: dict = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    item = await ReviewService().grade(user["id"], item_id, data, db)
    if item is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="复习项不存在")
    return ReviewItemOut.model_validate(item, from_attributes=True)


@router.delete("/review/{item_id}")
async def review_remove(item_id: int,
                        user: dict = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    ok = await ReviewService().remove(user["id"], item_id, db)
    if not ok:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="复习项不存在")
    return {"deleted": True}


# ---------------- 偏好设置 ----------------

@router.get("/preferences", response_model=PreferenceOut)
async def get_preferences(user: dict = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    return await PreferenceService().get(user["id"], db)


@router.put("/preferences", response_model=PreferenceOut)
async def update_preferences(data: PreferenceUpdate,
                             user: dict = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    return await PreferenceService().update(user["id"], data, db)
