"""私有教学应用和生成队列。"""
from alembic import op

revision = "065"
down_revision = "064"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE visual_jobs (
    id VARCHAR(32) NOT NULL,
    stu_id BIGINT NOT NULL,
    request_id VARCHAR(128) NOT NULL,
    payload JSON NOT NULL,
    status VARCHAR(24) NOT NULL,
    generation INTEGER NOT NULL,
    lease FLOAT NOT NULL,
    created FLOAT NOT NULL,
    deadline FLOAT NOT NULL,
    events JSON NOT NULL,
    slots JSON NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (stu_id, request_id)
)""")
    op.execute("""CREATE INDEX ix_visual_queue ON visual_jobs (status, lease)""")
    op.execute("""CREATE TABLE visual_apps (
    id VARCHAR(32) NOT NULL,
    stu_id BIGINT NOT NULL,
    source JSON NOT NULL,
    head INTEGER NOT NULL,
    favorite INTEGER,
    updated FLOAT NOT NULL,
    PRIMARY KEY (id)
)""")
    op.execute("""CREATE INDEX ix_visual_owner ON visual_apps (stu_id, updated)""")
    op.execute("""CREATE TABLE visual_versions (
    app_id VARCHAR(32) NOT NULL,
    version INTEGER NOT NULL,
    stu_id BIGINT NOT NULL,
    parent INTEGER,
    title VARCHAR(256) NOT NULL,
    instruction VARCHAR NOT NULL,
    artifact JSON NOT NULL,
    digest VARCHAR(64) NOT NULL,
    verification JSON NOT NULL,
    created FLOAT NOT NULL,
    restore_id VARCHAR(128),
    state JSON,
    PRIMARY KEY (app_id, version),
    UNIQUE (app_id, restore_id)
)""")
    op.execute("""CREATE TABLE visual_preferences (
    stu_id BIGSERIAL NOT NULL,
    settings JSON NOT NULL,
    PRIMARY KEY (stu_id)
)""")


def downgrade():
    op.drop_table("visual_preferences")
    op.drop_table("visual_versions")
    op.drop_table("visual_apps")
    op.drop_table("visual_jobs")
