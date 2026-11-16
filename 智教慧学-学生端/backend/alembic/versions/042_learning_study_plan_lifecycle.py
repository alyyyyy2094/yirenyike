"""学习路线：结束状态、幂等键、版本历史与单 active 约束。

- 新增 `request_id`：前端重试/双击时同一学生同一课程只生成一份草案；
- 新增 `ended_at` 与 `ended` 状态：允许结束当前路线但保留历史；
- 同一学生/课程最多一份 `active`，并发确认由部分唯一索引兜底；
- 迁移前先把历史重复 active 的旧记录标记为 superseded，避免建索引失败。
"""
from alembic import op
import sqlalchemy as sa

revision = '042'
down_revision = '041'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('learning_study_plans',
                  sa.Column('request_id', sa.String(80), nullable=True))
    op.add_column('learning_study_plans',
                  sa.Column('ended_at', sa.DateTime(), nullable=True))

    # 历史数据若已有并发产生的多条 active，只保留最新一条。
    op.execute(
        """
        UPDATE learning_study_plans p
        SET status = 'superseded'
        WHERE p.status = 'active'
          AND EXISTS (
              SELECT 1 FROM learning_study_plans q
              WHERE q.stu_id = p.stu_id
                AND q.course_id = p.course_id
                AND q.status = 'active'
                AND q.id > p.id
          )
        """
    )

    op.drop_constraint('ck_study_plan_status', 'learning_study_plans', type_='check')
    op.create_check_constraint(
        'ck_study_plan_status', 'learning_study_plans',
        "status IN ('draft','active','superseded','archived','ended')",
    )
    op.create_unique_constraint(
        'uq_study_plan_request', 'learning_study_plans',
        ['stu_id', 'course_id', 'request_id'],
    )
    op.create_index(
        'uq_learning_study_plans_active', 'learning_study_plans',
        ['stu_id', 'course_id'], unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade():
    op.drop_index('uq_learning_study_plans_active', table_name='learning_study_plans')
    op.drop_constraint('uq_study_plan_request', 'learning_study_plans', type_='unique')
    # 旧约束不认识 ended；降级前把已结束路线归入 archived。
    op.execute("UPDATE learning_study_plans SET status = 'archived' WHERE status = 'ended'")
    op.drop_constraint('ck_study_plan_status', 'learning_study_plans', type_='check')
    op.create_check_constraint(
        'ck_study_plan_status', 'learning_study_plans',
        "status IN ('draft','active','superseded','archived')",
    )
    op.drop_column('learning_study_plans', 'ended_at')
    op.drop_column('learning_study_plans', 'request_id')
