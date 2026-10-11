"""独立PostgreSQL临时schema验收卡点022，不是完整base到head验收。"""
import argparse
import asyncio
import importlib.util
import os
from pathlib import Path
from uuid import uuid4
from sqlalchemy import text, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from alembic.migration import MigrationContext
from alembic.operations import Operations


async def check():
    url = make_url(os.environ.get("DATABASE_URL", ""))
    if url.database != "chuma_b_integration" or url.host != "127.0.0.1":
        raise RuntimeError("仅允许显式独立库127.0.0.1/chuma_b_integration")
    schema = "b_stuck_" + uuid4().hex
    engine = create_async_engine(url)
    created = False
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        async with engine.begin() as conn:
            await conn.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            # 只搭建010所需前置结构，不读取/改写public或原库。
            for sql in ["CREATE TABLE students (stu_id bigint PRIMARY KEY)",
                        "CREATE TABLE kg_graphs (id bigint PRIMARY KEY)",
                        "CREATE TABLE questions (question_id bigint PRIMARY KEY)"]:
                await conn.execute(text(sql))
            def migrate(sync_conn):
                modules = []
                root = Path(__file__).resolve().parents[1] / "alembic/versions"
                for filename in ("010_p1_consolidation_tables.py", "022_unify_stuck_points.py"):
                    spec = importlib.util.spec_from_file_location(filename[:-3], root / filename)
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                    modules.append(module)
                with Operations.context(MigrationContext.configure(sync_conn)):
                    modules[0].upgrade()
                    sync_conn.execute(text("INSERT INTO students VALUES (7)"))
                    sync_conn.execute(text("INSERT INTO kg_graphs VALUES (12)"))
                    sync_conn.execute(text("INSERT INTO stuck_points (stu_id,kg_id,kg_node_name,description,status,source) "
                        "VALUES (7,12,'栈','原卡点','resolved','chat'), (7,99,'栈','失效图','open','review')"))
                    modules[1].upgrade()
                    sync_conn.execute(text("INSERT INTO stuck_points (stu_id,description,source) VALUES (7,'操作错步','operation')"))
                    rows = sync_conn.execute(text("SELECT kg_id,evidence,resolved_at,kg_node_uid FROM stuck_points ORDER BY id")).all()
                    assert rows[0][0] == 12 and rows[0][1] == '' and rows[0][2] is not None and rows[0][3] is None
                    assert rows[1][0] is None and rows[1][2] is None
                    assert len(inspect(sync_conn).get_foreign_keys("stuck_points")) == 2
                    sync_conn.execute(text("DELETE FROM kg_graphs WHERE id=12"))
                    assert sync_conn.scalar(text("SELECT count(*) FROM stuck_points WHERE kg_id IS NOT NULL")) == 0
                    modules[1].downgrade()
                    assert 'kg_node_uid' not in {c['name'] for c in inspect(sync_conn).get_columns('stuck_points')}
                    modules[1].upgrade()
                    sync_conn.execute(text("DELETE FROM students WHERE stu_id=7"))
                    assert sync_conn.scalar(text("SELECT count(*) FROM stuck_points")) == 0
            await conn.run_sync(migrate)
        print("独立库010→022专项：operation来源、升降级/再升级、历史回填、图删除置空及学生级联删除通过")
    finally:
        try:
            if created:
                async with engine.begin() as conn:
                    await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-isolated-database", action="store_true", required=True)
    parser.parse_args()
    asyncio.run(check())
