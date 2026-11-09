"""小节完整辅导：复用自由问答表，增加父记录、模式与意图列。"""
from alembic import op
import sqlalchemy as sa

revision = '039'
down_revision = '038'
branch_labels = None
depends_on = None


def _sqlite():
    return op.get_bind().dialect.name == 'sqlite'


def upgrade():
    if _sqlite():
        with op.batch_alter_table('learning_section_asks', recreate='always') as batch:
            batch.add_column(sa.Column('reply_to_id', sa.String(64), nullable=True))
            batch.add_column(sa.Column('mode', sa.String(16), nullable=False, server_default='ask'))
            batch.add_column(sa.Column('intent', sa.String(16), nullable=False, server_default='question'))
            batch.create_check_constraint('ck_section_ask_mode', "mode IN ('ask','tutor')")
            batch.create_check_constraint('ck_section_ask_intent', "intent IN ('question','errors')")
            batch.create_index('ix_learning_section_asks_stu_section_created',
                               ['stu_id', 'section_uid', 'created_at'])
    else:
        op.add_column('learning_section_asks', sa.Column('reply_to_id', sa.String(64), nullable=True))
        op.add_column('learning_section_asks', sa.Column('mode', sa.String(16), nullable=False, server_default='ask'))
        op.add_column('learning_section_asks', sa.Column('intent', sa.String(16), nullable=False, server_default='question'))
        op.create_check_constraint('ck_section_ask_mode', 'learning_section_asks', "mode IN ('ask','tutor')")
        op.create_check_constraint('ck_section_ask_intent', 'learning_section_asks', "intent IN ('question','errors')")
        op.create_index('ix_learning_section_asks_stu_section_created', 'learning_section_asks',
                        ['stu_id', 'section_uid', 'created_at'])


def downgrade():
    if _sqlite():
        with op.batch_alter_table('learning_section_asks', recreate='always') as batch:
            batch.drop_index('ix_learning_section_asks_stu_section_created')
            batch.drop_constraint('ck_section_ask_intent', type_='check')
            batch.drop_constraint('ck_section_ask_mode', type_='check')
            batch.drop_column('intent')
            batch.drop_column('mode')
            batch.drop_column('reply_to_id')
    else:
        op.drop_index('ix_learning_section_asks_stu_section_created', table_name='learning_section_asks')
        op.drop_constraint('ck_section_ask_intent', 'learning_section_asks', type_='check')
        op.drop_constraint('ck_section_ask_mode', 'learning_section_asks', type_='check')
        op.drop_column('learning_section_asks', 'intent')
        op.drop_column('learning_section_asks', 'mode')
        op.drop_column('learning_section_asks', 'reply_to_id')
