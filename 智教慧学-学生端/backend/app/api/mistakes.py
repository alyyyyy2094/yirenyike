"""只读错题汇总：身份来自登录，不接受指定其他学生。"""

from app.core.account_scope import service_headers
import logging

import httpx
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.mistakes import MistakePatternsResponse
from app.services.mistake_service import MistakeService

router = APIRouter()

logger = logging.getLogger(__name__)


@router.get("/patterns", response_model=MistakePatternsResponse)
async def patterns(course_id: int | None = Query(default=None, gt=0),
                   limit: int = Query(default=100, ge=1, le=500),
                   user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await MistakeService().patterns(user["id"], db, course_id, limit)


class MistakeInsightResponse(BaseModel):
    insights: list[dict] = Field(default_factory=list, description="按知识点的共性误区归纳（软证据，仅供参考）")
    detail_count: int = Field(default=0, description="本次归纳依据的错题明细条数")
    truncated: bool = Field(default=False, description="错题明细达到上限，可能未含全部错题")


@router.post("/insight", response_model=MistakeInsightResponse)
async def mistake_insight(body: dict | None = None,
                          user: dict = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """错题共性误区归纳（LLM）——按知识点归纳当前错题暴露的共性理解偏差与补救建议。

    软证据纪律：只产出展示层文本，不落库、不进掌握度账本；ai 失败安静降级为空归纳
    （客观统计不受影响）。错题明细按 patterns 同口径查询（每题取最新作答行）。
    """
    course_id = (body or {}).get("course_id")
    if course_id is not None and (not isinstance(course_id, int) or course_id <= 0):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="course_id 必须为正整数")

    details, truncated = await MistakeService().wrong_details(user["id"], db, course_id)
    if not details:
        return MistakeInsightResponse()

    try:
        async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
            resp = await client.post(
                f"{settings.AI_SERVICE_URL}/analysis/mistake_insight",
                headers=service_headers(),
                json={"wrong_questions": details},
            )
            result = resp.json()
        return MistakeInsightResponse(
            insights=result.get("insights", []),
            detail_count=len(details),
            truncated=truncated,
        )
    except Exception as e:
        logger.warning(f"[Mistakes] 误区归纳转发失败，降级为空归纳: {e}")
        return MistakeInsightResponse(detail_count=len(details), truncated=truncated)
