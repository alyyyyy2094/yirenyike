"""只读错题汇总：身份来自登录，不接受指定其他学生。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.mistakes import MistakePatternsResponse
from app.services.mistake_service import MistakeService

router = APIRouter()


@router.get("/patterns", response_model=MistakePatternsResponse)
async def patterns(course_id: int | None = Query(default=None, gt=0),
                   limit: int = Query(default=100, ge=1, le=500),
                   user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await MistakeService().patterns(user["id"], db, course_id, limit)
