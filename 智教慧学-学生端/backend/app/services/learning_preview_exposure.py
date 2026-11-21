"""A503 预览曝光：只记录结构签名，不保存题面/选项/答案。"""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.models.learning_run import LearningPreviewExposure


def preview_signature(question: str) -> str:
    """回执/自测预览没有规则 variant_id 时，用题面哈希作为稳定结构签名。"""
    return "preview:" + hashlib.sha256(question.encode("utf-8")).hexdigest()[:24]


async def record_preview_exposure(
    db: Any,
    *,
    student: int,
    course_id: int,
    source_kind: str,
    variant_signature: str,
    source_id: str | None = None,
    section_uid: str | None = None,
    resource_id: str | None = None,
) -> LearningPreviewExposure:
    if not variant_signature:
        raise ValueError("预览曝光缺少结构签名")
    if not hasattr(db, "begin_nested"):
        return None
    try:
        async with db.begin_nested():
            existing = (await db.execute(select(LearningPreviewExposure).where(
                LearningPreviewExposure.stu_id == student,
                LearningPreviewExposure.course_id == course_id,
                LearningPreviewExposure.source_kind == source_kind,
                LearningPreviewExposure.source_id == source_id,
                LearningPreviewExposure.variant_signature == variant_signature,
            ))).scalars().first()
            if existing is not None:
                return existing
            row = LearningPreviewExposure(
                id=f"preview-{hashlib.sha256(f'{student}:{course_id}:{source_kind}:{source_id}:{variant_signature}'.encode('utf-8')).hexdigest()[:24]}",
                stu_id=student,
                course_id=course_id,
                source_kind=source_kind,
                source_id=source_id,
                section_uid=section_uid,
                resource_id=resource_id,
                variant_signature=variant_signature,
            )
            db.add(row)
            await db.flush()
            return row
    except SQLAlchemyError:
        # 迁移 051 尚未应用的旧库/旧夹具：不阻断原有预览流程，部署后自动启用。
        return None


async def preview_variant_signatures(db: Any, student: int, course_id: int) -> set[str]:
    if not hasattr(db, "begin_nested"):
        return set()
    try:
        async with db.begin_nested():
            rows = (await db.execute(select(LearningPreviewExposure.variant_signature).where(
                LearningPreviewExposure.stu_id == student,
                LearningPreviewExposure.course_id == course_id,
            ))).scalars()
            return {value for value in rows if value}
    except SQLAlchemyError:
        # 旧库未应用 051 时按“暂无预览曝光”处理；不阻断独立验证或预览。
        return set()
