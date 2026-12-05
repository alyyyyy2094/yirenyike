"""学生确认卡点的基础增删改查；无模型提取或复习调度。"""
from typing import Literal
from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.stuck_point import StuckPointCreate, StuckPointPatch, StuckPointResponse, StuckPointList
from app.services.stuck_point_service import StuckPointService

router = APIRouter()


@router.post("", response_model=StuckPointResponse, status_code=201)
async def create(data: StuckPointCreate, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await StuckPointService().create(user["id"], data, db)


@router.get("", response_model=StuckPointList)
async def list_items(kg_id: int | None = Query(None, gt=0),
                     kg_node_name: str | None = Query(None, min_length=1, max_length=128),
                     kg_node_uid: str | None = Query(None, max_length=36),
                     item_id: int | None = Query(None, gt=0),
                     status: Literal["open", "resolved"] | None = None,
                     limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                     user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await StuckPointService().list(
        user["id"], db, kg_id, status, limit, offset, kg_node_name, item_id, kg_node_uid,
    )


@router.patch("/{item_id}", response_model=StuckPointResponse)
@router.put("/{item_id}", response_model=StuckPointResponse)
async def patch(data: StuckPointPatch, item_id: int = Path(gt=0),
                user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await StuckPointService().patch(user["id"], item_id, data, db)


@router.delete("/{item_id}", status_code=204)
async def delete(item_id: int = Path(gt=0), user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await StuckPointService().delete(user["id"], item_id, db)
    return Response(status_code=204)
