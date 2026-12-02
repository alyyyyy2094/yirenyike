"""归档旧工作台讨论会话，保留历史变式去重依据。

- 把 `learning_discussion_turns.result._practice.variant_id` 复制到
  `learning_preview_exposures`，避免旧预览变式在归档后失去排除记录；
- 将表改名为 `learning_discussion_turns_archive`，不再有 API 写入或读取；
- 不物理删除历史对话，物理清理需另行确认数据保留期。

Revision ID: 058
Revises: 057
"""
import hashlib

import sqlalchemy as sa

from alembic import op

revision = "058"
down_revision = "057"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    turns = sa.Table("learning_discussion_turns", metadata, autoload_with=bind)
    exposures = sa.Table("learning_preview_exposures", metadata, autoload_with=bind)
    rows = bind.execute(sa.select(
        turns.c.stu_id, turns.c.course_id, turns.c.request_id, turns.c.result, turns.c.created_at,
    )).mappings().all()
    for row in rows:
        result = row["result"] if isinstance(row["result"], dict) else {}
        practice = result.get("_practice") if isinstance(result.get("_practice"), dict) else {}
        variant = practice.get("variant_id")
        if not variant:
            continue
        digest = hashlib.sha256(
            f"{row['stu_id']}:{row['course_id']}:discussion_preview:{row['request_id']}:{variant}".encode("utf-8")
        ).hexdigest()[:24]
        exists = bind.execute(sa.select(exposures.c.id).where(exposures.c.id == f"preview-legacy-{digest}")).first()
        if exists:
            continue
        bind.execute(exposures.insert().values(
            id=f"preview-legacy-{digest}",
            stu_id=row["stu_id"],
            course_id=row["course_id"],
            source_kind="discussion_preview",
            source_id=row["request_id"],
            section_uid=None,
            resource_id=None,
            variant_signature=str(variant)[:200],
            created_at=row["created_at"],
        ))
    op.rename_table("learning_discussion_turns", "learning_discussion_turns_archive")


def downgrade():
    op.rename_table("learning_discussion_turns_archive", "learning_discussion_turns")
    op.get_bind().execute(sa.text(
        "delete from learning_preview_exposures where id like 'preview-legacy-%'"
    ))
