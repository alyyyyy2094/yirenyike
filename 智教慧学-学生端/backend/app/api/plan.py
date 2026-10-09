"""学习计划路由 — 当前计划查询 / 计划项移除（个性化落地方案方向五）。

生成入口复用既有 POST /api/ai/analysis/learning_plan（ai_gateway 在 ai 成功后落库）；
本路由只读 + 删项，全部严格学生认证。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.services.plan_service import PlanService

router = APIRouter()


@router.get("/plans/current")
async def get_current_plans(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当前 active 学习计划（含结构化计划项、进度与 live 掌握度）。"""
    return await PlanService().get_current(int(user["id"]), db)


@router.delete("/plans/items/{item_id}")
async def delete_plan_item(
    item_id: int,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """移除计划项（条目可增删纪律；仅本人计划内的条目可删）。"""
    ok = await PlanService().delete_item(int(user["id"]), item_id, db)
    if not ok:
        raise HTTPException(status_code=404, detail="计划项不存在或不属于当前用户")
    return {"removed": True}
