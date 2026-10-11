"""P1 巩固闭环路由 — 卡点本 / SM-2 复习队列 / 偏好设置。

全部严格学生认证（get_current_user），身份来自登录、不接受指定其他学生。
对应 docs/plans/智教慧学-个性化落地方案.md 方向三 3.1 / 方向四 4.2 与 planned.ts 契约。
"""
import httpx
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.consolidation import (
    PreferenceOut,
    PreferenceUpdate,
    ReviewCardGenerateRequest,
    ReviewCardGenerateResponse,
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


# ---------------- 卡点归并（stuck distill，同点多条归并为一条） ----------------

class DistillItem(BaseModel):
    kg_node_name: str
    merged_description: str
    merged_evidence: str = ""
    source_ids: list[int]


class DistillConfirmRequest(BaseModel):
    items: list[DistillItem]


@router.post("/stuck-points/distill/preview")
async def stuck_distill_preview(user: dict = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """同点多条卡点归并预览（确认制）：ai 归并建议不落库；失败降级空建议"""
    groups = await StuckPointService().distill_groups(user["id"], db)
    if not groups:
        return {"previews": [], "group_count": 0}
    try:
        from app.core.config import settings

        async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
            resp = await client.post(
                f"{settings.AI_SERVICE_URL}/analysis/stuck_distill",
                headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
                json={"groups": [
                    {"kg_node_name": g["kg_node_name"], "cards": g["cards"]}
                    for g in groups
                ]},
            )
            result = resp.json()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"[Consolidation] 卡点归并转发失败: {e}")
        return {"previews": [], "group_count": len(groups)}

    by_name = {g["kg_node_name"]: g for g in groups}
    previews = []
    for m in result.get("merged", []):
        g = by_name.get(m.get("kg_node_name"))
        if not g:
            continue  # ai 返回了输入之外的知识点名，丢弃
        previews.append({
            "kg_node_name": g["kg_node_name"],
            "kg_id": g["kg_id"],
            "card_count": len(g["cards"]),
            "merged_description": m.get("merged_description", ""),
            "merged_evidence": m.get("merged_evidence", ""),
            "source_ids": [c["id"] for c in g["cards"]],
        })
    return {"previews": previews, "group_count": len(groups)}


@router.post("/stuck-points/distill/confirm")
async def stuck_distill_confirm(data: DistillConfirmRequest,
                                user: dict = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """执行归并：确认的组旧条目 resolved + 新建归并条目（越权/已解决条目整组拒绝）"""
    stats = await StuckPointService().distill_confirm(
        user["id"], db, [item.model_dump() for item in data.items]
    )
    return stats


# ---------------- SM-2 复习队列 ----------------

@router.get("/review/due", response_model=ReviewDueResponse)
async def review_due(limit: int = Query(default=100, ge=1, le=500),
                     user: dict = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    return await ReviewService().due_items(user["id"], db, limit)


@router.post("/review/cards/generate", response_model=ReviewCardGenerateResponse)
async def review_cards_generate(data: ReviewCardGenerateRequest,
                                user: dict = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """知识点闪卡批量生成：节点存在性以 ai 图数据为准，模板组卡零 LLM。

    名单为空 400；图谱服务不可用 502 明牌可重试（不安静生成空卡）。
    """
    try:
        return await ReviewService().generate_cards(
            user["id"], db, data.kg_node_names, data.graph_name,
        )
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError:
        from fastapi import HTTPException
        raise HTTPException(status_code=502, detail="图谱服务暂不可用，请稍后重试")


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
