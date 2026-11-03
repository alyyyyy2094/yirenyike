"""本人规划准备事实，只读；不调用模型、不接受客户端身份和准入元数据。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.agent_facts import AgentFactsResponse
from app.services.agent_facts_service import AgentFactsService

router = APIRouter()


@router.get("/agent-facts", response_model=AgentFactsResponse)
async def agent_facts(course_id: int = Query(gt=0, lt=2**63),
                      current_user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await AgentFactsService().read(current_user["id"], course_id, db)
