"""长期归因课程级口径：复习流水补课程，策略尝试补任务引用。

- review_grade_log.course_id 可空；PostgreSQL 上按卡片快照和题目课程尽力回填，
  推不出的历史流水保留 NULL，不猜测课程；
- learning_strategy_attempts.run_id 可空，供删除单次任务时清理本次任务的策略尝试。

SQLite 测试库只做列与索引变更，跳过 PostgreSQL 专用回填 SQL。
"""

from alembic import op
import sqlalchemy as sa

revision = "056"
down_revision = "055"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("review_grade_log", sa.Column("course_id", sa.BigInteger(), nullable=True))
    op.create_index("ix_review_grade_log_course_id", "review_grade_log", ["course_id"])
    op.add_column("learning_strategy_attempts", sa.Column("run_id", sa.String(length=64), nullable=True))
    op.create_index("ix_learning_strategy_attempts_run_id", "learning_strategy_attempts", ["run_id"])

    # 回填只依赖已有快照和外键，不把无法推导的旧流水挂到猜测课程上。
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """
        UPDATE review_grade_log AS log
        SET course_id = COALESCE(
            CASE
                WHEN ri.card_meta->>'course_id' ~ '^[0-9]+$'
                THEN (ri.card_meta->>'course_id')::bigint
            END,
            q.course_id
        )
        FROM review_items AS ri
        LEFT JOIN questions AS q ON q.question_id = ri.question_id
        WHERE log.review_item_id = ri.id
          AND log.course_id IS NULL
          AND (
              ri.card_meta->>'course_id' ~ '^[0-9]+$'
              OR q.course_id IS NOT NULL
          )
        """
    )


def downgrade():
    op.drop_index("ix_learning_strategy_attempts_run_id", table_name="learning_strategy_attempts")
    op.drop_column("learning_strategy_attempts", "run_id")
    op.drop_index("ix_review_grade_log_course_id", table_name="review_grade_log")
    op.drop_column("review_grade_log", "course_id")
