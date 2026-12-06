"""个人资料（合并笔记原文存档）— 列表 / 查看原版 / 删除

资料是合并进基准图的笔记的一等实体（source_documents 表）：
- 查看原版：合并后原文可随时回看（markdown 渲染）；
- 删除语义：删存档 + 删该资料的检索切片；已并入图谱的知识贡献不回抽
  （可能已被后续笔记增强，抽走节点会伤基准图）。数据访问走 material_service。
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.schemas.learning_gateway_out import MaterialDetail, MaterialList
from app.services import material_service

router = APIRouter()


def _to_list_item(row) -> dict:
    return {
        "id": row.id,
        "kg_graph_id": row.kg_graph_id,
        "filename": row.filename,
        "has_content": row.content is not None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("", response_model=MaterialList)
async def list_materials(
    kg_graph_id: int | None = None,
    db: AsyncSession = Depends(get_db),
):
    """资料清单（可按基准图过滤；按并入时间倒序）"""
    rows = await material_service.list_materials(db, kg_graph_id=kg_graph_id)
    return {"total": len(rows), "items": [_to_list_item(r) for r in rows]}


@router.get("/{material_id}", response_model=MaterialDetail)
async def get_material(material_id: int, db: AsyncSession = Depends(get_db)):
    """查看资料原版全文（content 为 NULL 表示二进制资料，不支持在线预览）"""
    row = await material_service.get_material(db, material_id)
    if row is None:
        raise HTTPException(status_code=404, detail="资料不存在或已删除")
    item = _to_list_item(row)
    item["content"] = row.content
    return item


@router.delete("/{material_id}")
async def delete_material(material_id: int, db: AsyncSession = Depends(get_db)):
    """删除资料：删原文存档 + 删它的检索切片；已并入图谱的知识保留"""
    result = await material_service.delete_material(db, material_id)
    if result is None:
        raise HTTPException(status_code=404, detail="资料不存在或已删除")
    return {
        **result,
        "note": "已删除资料原文与检索切片；已并入图谱的知识内容保留",
    }
