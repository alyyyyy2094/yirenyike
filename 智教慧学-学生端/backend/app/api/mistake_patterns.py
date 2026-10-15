"""错题共性本路由 — 确认制落库「总在哪类地方错」的共性条目。

全部严格学生认证：身份来自登录，不接受指定其他学生；与卡点本同纪律。
对应 docs/plans/一人一课-错题共性入账.md。
"""
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.mistake_pattern import (
    MistakePatternCreate,
    MistakePatternList,
    MistakePatternPatch,
    MistakePatternResponse,
)
from app.services.mistake_pattern_service import MistakePatternService

router = APIRouter()


@router.post("", response_model=MistakePatternResponse, status_code=201)
async def create(data: MistakePatternCreate,
                 user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """确认一条共性条目落库（同知识点×题型的 active 条目按幂等刷新描述）。"""
    return await MistakePatternService().create(user["id"], data, db)


@router.get("", response_model=MistakePatternList)
async def list_items(course_id: int | None = Query(None, gt=0),
                     kg_id: int | None = Query(None, gt=0),
                     status: Literal["active", "resolved"] | None = None,
                     limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                     user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await MistakePatternService().list(user["id"], db, course_id, kg_id, status, limit, offset)


@router.patch("/{item_id}", response_model=MistakePatternResponse)
@router.put("/{item_id}", response_model=MistakePatternResponse)
async def patch(data: MistakePatternPatch, item_id: int = Path(gt=0),
                user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await MistakePatternService().patch(user["id"], item_id, data, db)


@router.delete("/{item_id}", status_code=204)
async def delete(item_id: int = Path(gt=0),
                 user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await MistakePatternService().delete(user["id"], item_id, db)
    return Response(status_code=204)
