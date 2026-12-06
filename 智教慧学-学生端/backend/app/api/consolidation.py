"""P1 巩固闭环路由 — 卡点本 / SM-2 复习队列 / 偏好设置。

全部严格学生认证（get_current_user），身份来自登录、不接受指定其他学生。
对应 docs/plans/一人一课-个性化落地方案.md 方向三 3.1 / 方向四 4.2 与 planned.ts 契约。
"""

from app.core.account_scope import service_headers
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Path, Response
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.stuck_point import Description, Evidence, NodeName
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_receipt import ReceiptKey, WriteReceiptOut, require_write_receipt
from app.schemas.learning_receipt_out import ReviewStudyRead
from app.services.learning_receipt_service import LearningReceiptService
from app.schemas.consolidation import (
    PreferenceOut,
    PreferenceUpdate,
    ReviewCardGenerateRequest,
    ReviewCardGenerateResponse,
    ReviewDueResponse,
    ReviewForecastDay,
    ReviewGradeRequest,
    ReviewItemOut,
    ReviewRecallAnswer,
    ReviewRecallQuestion,
    ReviewRecallReceipt,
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
from app.services.learning_recall import queue_recall

router = APIRouter()


# ---------------- 卡点本 ----------------

@router.post("/stuck-points/{point_id}/redo", response_model=StuckPointRedo)
async def redo_stuck_point(point_id: int = Path(gt=0),
                           user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    result = await StuckPointService().redo(user["id"], point_id, db)
    if result is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="卡点不存在")
    return result


# ---------------- 卡点归并（stuck distill，同点多条归并为一条） ----------------

class DistillItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kg_node_name: NodeName
    merged_description: Description
    merged_evidence: Evidence = ""
    source_ids: list[int] = Field(min_length=2, max_length=100)


class DistillConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[DistillItem] = Field(min_length=1, max_length=20)


@router.post("/stuck-points/distill/preview")
async def stuck_distill_preview(user: dict = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """同点多条卡点归并预览（确认制）：ai 归并建议不落库；失败降级空建议"""
    groups = await StuckPointService().distill_groups(user["id"], db)
    if not groups:
        return {"previews": [], "group_count": 0}
    from app.core.config import settings
    import asyncio

    async def preview_group(client, g):
        # 上游契约只返回名字；逐组请求保持图身份，禁止按名字把不同图的结果混合。
        resp = await client.post(f"{settings.AI_SERVICE_URL}/analysis/stuck_distill",
            headers=service_headers(),
            json={"groups": [{"kg_node_name": g["kg_node_name"], "cards": g["cards"]}]})
        resp.raise_for_status()
        result = resp.json()
        for merged in result.get("merged", []):
            if merged.get("kg_node_name") != g["kg_node_name"]:
                continue
            checked = DistillItem(kg_node_name=g["kg_node_name"],
                merged_description=merged.get("merged_description", ""),
                merged_evidence=merged.get("merged_evidence", ""),
                source_ids=[c["id"] for c in g["cards"]])
            return {**checked.model_dump(), "kg_id": g["kg_id"], "card_count": len(g["cards"])}
        return None

    try:
        async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
            results = await asyncio.wait_for(asyncio.gather(
                *(preview_group(client, g) for g in groups[:20]), return_exceptions=True), timeout=60)
        previews = [r for r in results if isinstance(r, dict)]
    except Exception:
        previews = []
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


class ReviewGradeOut(ReviewItemOut):
    receipt: WriteReceiptOut | None = None


@router.get("/review/{item_id}/study", response_model=ReviewStudyRead)
async def review_study(item_id: int, response: Response, reveal: bool = False,
                       user: dict = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    return await ReviewService().study(user["id"], item_id, db, reveal=reveal)


@router.post("/review/{item_id}/grade", response_model=ReviewGradeOut, response_model_exclude_unset=True)
async def review_grade(item_id: int, data: ReviewGradeRequest,
                       user: dict = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db), request_id: ReceiptKey = None):
    request_id = require_write_receipt(request_id)
    if request_id is not None:
        if data.expected_due_date is None:
            raise HTTPException(422, "使用回执自评时须提交当前复习项的 expected_due_date")

        async def execute(session):
            item, count = await ReviewService().grade_with_effects(
                user["id"], item_id, data, session, commit=False)
            if item is None:
                raise HTTPException(404, "复习项不存在")
            result = ReviewItemOut.model_validate(item).model_dump(mode="json")
            effects = dict(review="success", mastery="success" if count else "not_applicable",
                           grading="not_applicable", plan="not_applicable", task_progress="not_applicable")
            return result, effects

        outcome = await LearningReceiptService().atomic(
            db, user["id"], request_id, "review_grade", dict(item_id=item_id, **data.model_dump(mode="json")), execute)
        return {**outcome["result"], "receipt": outcome["receipt"]}
    item, _ = await ReviewService().grade_with_effects(user["id"], item_id, data, db)
    if item is None:
        raise HTTPException(status_code=404, detail="复习项不存在")
    return ReviewItemOut.model_validate(item, from_attributes=True)


@router.post("/review/{item_id}/recall/enter", response_model=ReviewRecallQuestion, response_model_exclude_none=True)
async def review_recall_enter(item_id: int, user: dict = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)):
    return await queue_recall(db, user["id"], item_id)


@router.post("/review/{item_id}/recall/submit", response_model=ReviewRecallReceipt, response_model_exclude_none=True)
async def review_recall_submit(item_id: int, data: ReviewRecallAnswer, user: dict = Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    return await queue_recall(db, user["id"], item_id, attempt_id=data.attempt_id, answer=data.answer)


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
