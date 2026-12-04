"""仅修复已安装旧账号隔离026的库；默认预检，不用于普通主线026库。"""
import argparse
import asyncio
import importlib.util
from pathlib import Path
import sys

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OWNED = ('kg_graphs', 'courses', 'questions', 'exam_papers', 'source_documents',
         'document_chunks', 'operation_questions')
MAIN_COLUMNS = {'exam_questions': ('question_difficulty',),
                'student_knowledge_mastery': ('last_answered_at', 'review_count'),
                'exercise_records': ('assisted',)}


def validate_schema(conn):
    """旧归属结构必须完整，部分升级或普通主线同号库一律拒绝。"""
    inspector = inspect(conn)
    for table in OWNED:
        columns = {c['name']: c for c in inspector.get_columns(table)}
        if not {'owner_id', 'is_public'} <= columns.keys() or columns['is_public']['nullable']:
            raise RuntimeError('缺少完整旧账号归属结构，不能使用修复工具')
    columns = {c['name'] for c in inspector.get_columns('account_tasks')}
    if not {'kind', 'task_id', 'owner_id', 'target_graph_id', 'created_at'} <= columns:
        raise RuntimeError('旧任务归属结构不完整')
    unique = [set(c['column_names']) for c in inspector.get_unique_constraints('source_documents')]
    if {'kg_graph_id', 'filename', 'owner_id'} not in unique:
        raise RuntimeError('旧资料账号唯一键不符')
    return [name in {c['name'] for c in inspector.get_columns(table)}
            for table, names in MAIN_COLUMNS.items() for name in names]


def reconcile(conn, *, apply=False):
    cfg = Config()
    cfg.set_main_option('script_location', str(ROOT / 'alembic'))
    scripts = ScriptDirectory.from_config(cfg)
    if scripts.get_heads() != ['030'] or scripts.get_revision('030').down_revision != '029':
        raise RuntimeError('当前代码不是预期单head030，停止修复')
    version = conn.execute(text('SELECT version_num FROM alembic_version FOR UPDATE')).scalar_one()
    present = validate_schema(conn)
    if version == '030' and all(present):
        return {'needed': False, 'version': version}
    if version != '026' or any(present):
        raise RuntimeError('版本或主线列不符合完整旧账号026状态，停止修复')
    report = {'needed': True, 'applied': apply, 'from': 'legacy-account-026', 'to': '030'}
    if apply:
        # 一个事务内补主线真实迁移，不重跑账号迁移，不删除/重建任何归属列。
        for revision in ('026', '027', '028', '029'):
            script = scripts.get_revision(revision)
            spec = importlib.util.spec_from_file_location('reconcile_' + revision, script.path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.op = Operations(MigrationContext.configure(conn))
            module.upgrade()
        if not all(validate_schema(conn)):
            raise RuntimeError('主线列补齐校验失败')
        conn.execute(text("UPDATE alembic_version SET version_num='030' WHERE version_num='026'"))
    return report


async def run(args):
    from app.core.config import settings
    url = make_url(settings.DATABASE_URL)
    if (url.host, url.port, url.database) != (args.host, args.port, args.database):
        raise RuntimeError('数据库配置与显式目标不符')
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with engine.begin() as conn:
            identity = (await conn.execute(text('SELECT current_database(),inet_server_port()'))).one()
            if tuple(identity) != (args.database, args.port):
                raise RuntimeError('实际数据库身份不符')
            result = await conn.run_sync(lambda sync_conn: reconcile(sync_conn, apply=args.apply))
            import json
            print(json.dumps(result, ensure_ascii=True))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('host', 'database'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--apply', action='store_true', help='须事先停止服务写入并完成备份')
    asyncio.run(run(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
