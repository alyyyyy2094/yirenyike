"""个人资料（合并笔记原文存档）— 列表 / 查看原版 / 删除 / 挂接确认。

资料是合并进基准图的笔记的一等实体（source_documents 表）：
- 查看原版：合并后原文可随时回看（markdown 渲染）；
- 删除语义：删存档 + 删该资料的检索切片；已并入图谱的知识贡献不回抽
  （可能已被后续笔记增强，抽走节点会伤基准图）。
- 个人资料概念挂接：建议 → 学生确认/拒绝，绝不自动挂接；只本人可见。
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.account_scope import actor_id, require_graph
from app.core.database import get_db
from app.schemas.learning_gateway_out import MaterialDetail, MaterialList
from app.services import material_service, personal_attach_service
from app.services.course_scope import load_scope

router = APIRouter()


class ConfirmAttachmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_node_uid: str | None = None
    base_node_name: str | None = None


def _to_list_item(row, counts: dict[int, dict[str, int]] | None = None) -> dict:
    extra = (counts or {}).get(row.id, {})
    return {
        "id": row.id,
        "kg_graph_id": row.kg_graph_id,
        "filename": row.filename,
        "has_content": row.content is not None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "attached_count": int(extra.get("attached_count", 0)),
        "pending_attachment_count": int(extra.get("pending_attachment_count", 0)),
    }


@router.get("/attachments")
async def list_attachments(
    course_id: int | None = Query(None),
    material_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """本人挂接建议/已确认/已拒绝列表（OwnedResource 过滤 + 显式 owner 校验）。"""
    student = actor_id.get()
    rows = await personal_attach_service.list_attachments(
        db, student, course_id=course_id, material_id=material_id,
    )
    return {"total": len(rows), "items": rows}


@router.post("/attachments/{attachment_id}/confirm")
async def confirm_attachment(
    attachment_id: int,
    body: ConfirmAttachmentBody | None = None,
    db: AsyncSession = Depends(get_db),
):
    student = actor_id.get()
    try:
        row = await personal_attach_service.confirm_attachment(
            db, student, attachment_id,
            base_node_uid=body.base_node_uid if body else None,
            base_node_name=body.base_node_name if body else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="挂接建议不存在或不属于当前账号")
    return {"item": row}


@router.post("/attachments/{attachment_id}/reject")
async def reject_attachment(
    attachment_id: int,
    db: AsyncSession = Depends(get_db),
):
    student = actor_id.get()
    row = await personal_attach_service.reject_attachment(db, student, attachment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="挂接建议不存在或不属于当前账号")
    return {"item": row}


@router.get("", response_model=MaterialList)
async def list_materials(
    kg_graph_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    """资料清单（可按基准图过滤；按并入时间倒序）"""
    rows = await material_service.list_materials(db, kg_graph_id=kg_graph_id)
    counts = await personal_attach_service.material_attachment_counts(db, actor_id.get())
    return {"total": len(rows), "items": [_to_list_item(r, counts) for r in rows]}


@router.post("/{material_id}/attach/suggest")
async def suggest_material_attachments(
    material_id: int,
    course_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """生成/刷新本人的挂接建议（确定性匹配，只产出 suggested）。"""
    student = actor_id.get()
    material = await personal_attach_service._material_for_student(db, student, material_id)
    if material is None:
        raise HTTPException(status_code=404, detail="资料不存在或不属于当前账号")
    try:
        items = await personal_attach_service.suggest_for_material(
            db, student, material_id, course_id=course_id,
        )
    except Exception as exc:  # noqa: BLE001 — 上游图暂不可用时不伪造建议
        raise HTTPException(status_code=503, detail=f"生成挂接建议失败：{exc}") from exc
    return {"material_id": material_id, "total": len(items), "items": items}


@router.get("/{material_id}", response_model=MaterialDetail)
async def get_material(material_id: int, db: AsyncSession = Depends(get_db)):
    """查看资料原版全文（content 为 NULL 表示二进制资料，不支持在线预览）"""
    row = await material_service.get_material(db, material_id)
    if row is None:
        raise HTTPException(status_code=404, detail="资料不存在或已删除")
    counts = await personal_attach_service.material_attachment_counts(db, actor_id.get())
    item = _to_list_item(row, counts)
    item["content"] = row.content
    return item


@router.delete("/{material_id}")
async def delete_material(material_id: int, db: AsyncSession = Depends(get_db)):
    """删除资料：删原文存档 + 删它的检索切片；已并入图谱的知识保留；挂接失效"""
    result = await material_service.delete_material(db, material_id)
    if result is None:
        raise HTTPException(status_code=404, detail="资料不存在或已删除")
    return {
        **result,
        "note": "已删除资料原文与检索切片；已并入图谱的知识内容保留",
    }
