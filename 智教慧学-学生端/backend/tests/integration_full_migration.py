"""真实PostgreSQL完整迁移验收；只从独立库创建随机临时空库，结束清理。"""
import argparse
import asyncio
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text, inspect, select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.engine import make_url
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.migration import MigrationContext
from alembic.operations import Operations


async def check(preflight=False):
    url = make_url(os.environ.get("DATABASE_URL", ""))
    if url.host != "127.0.0.1" or url.database != "chuma_b_integration":
        raise RuntimeError("只允许显式127.0.0.1/chuma_b_integration作为验收入口，禁止原库")
    admin = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            extensions = (await conn.execute(text("SELECT name, default_version, installed_version FROM pg_available_extensions "
                "WHERE name IN ('vector','pg_trgm','age') ORDER BY name"))).all()
            print("扩展预检：", extensions)
            if preflight:
                return
            if not {'vector', 'pg_trgm'} <= {row[0] for row in extensions}:
                raise RuntimeError("本机缺少vector或pg_trgm扩展，无法执行真实完整迁移，禁止替换类型或跳过003/005")
            root = Path(__file__).resolve().parents[1]
            config = Config(str(root / 'alembic.ini'))
            config.set_main_option('script_location', str(root / 'alembic'))
            heads = ScriptDirectory.from_config(config).get_heads()
            if len(heads) != 1:
                raise RuntimeError(f'迁移必须单head：{heads}')
            name = 'chuma_b_migration_' + uuid4().hex
            created = False
            target = None
            try:
                # 只创建本次随机空库；扩展安装和全部业务DDL均发生在此库。
                await conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
                created = True
                target_url = url.set(database=name)
                target = create_async_engine(target_url)
                env = dict(os.environ, DATABASE_URL=target_url.render_as_string(hide_password=False), PYTHONUTF8='1')
                def migrate(*args):
                    result = subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=root,
                        env=env, capture_output=True, text=True, encoding='utf-8')
                    print(result.stdout + result.stderr)
                    if result.returncode:
                        raise RuntimeError('真实Alembic迁移失败，临时库将清理')
                await asyncio.to_thread(migrate, 'upgrade', 'head')
                await asyncio.to_thread(migrate, 'current')
                async with target.connect() as db:
                    actual = await db.scalar(text('SELECT version_num FROM alembic_version'))
                    assert actual == heads[0], (actual, heads)
                    pk = (await db.execute(text("SELECT a.attname FROM pg_constraint c "
                        "JOIN unnest(c.conkey) WITH ORDINALITY k(attnum,n) ON true "
                        "JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum "
                        "WHERE c.conrelid='student_knowledge_mastery'::regclass AND c.contype='p' ORDER BY k.n"))).scalars().all()
                    print('掌握度实际主键：', pk)
                    assert set(pk) == {'stu_id', 'course_id', 'kg_node_name'}, '迁移与ORM掌握度主键不一致'
                    vector_type = await db.scalar(text("SELECT format_type(atttypid,atttypmod) FROM pg_attribute "
                        "WHERE attrelid='document_chunks'::regclass AND attname='embedding'"))
                    assert vector_type == 'vector(512)', vector_type
                    assert await db.scalar(text("SELECT count(*) FROM pg_indexes WHERE tablename='document_chunks' "
                        "AND indexdef LIKE '%USING hnsw%vector_cosine_ops%'")) == 1
                    # 对照全部注册ORM的列及主键，DocumentChunk为刻意的部分列映射。
                    sys.path.insert(0, str(root))
                    from app.core.database import Base
                    import app.models
                    def compare(sync_conn):
                        inspector = inspect(sync_conn)
                        for table in Base.metadata.sorted_tables:
                            columns = {c['name'] for c in inspector.get_columns(table.name)}
                            assert set(table.columns.keys()) <= columns, f'{table.name}缺ORM列'
                            pk_columns = set(inspector.get_pk_constraint(table.name)['constrained_columns'])
                            assert pk_columns == {c.name for c in table.primary_key}, f'{table.name}主键与ORM不同'
                    await db.run_sync(compare)
                # 空表的015降级/再升级验证，不覆盖已存在的跨课程数据。
                await asyncio.to_thread(migrate, 'downgrade', '014')
                await asyncio.to_thread(migrate, 'upgrade', 'head')
                from app.models import Student, Course, StudentKnowledgeMastery
                sessions = async_sessionmaker(target, expire_on_commit=False)
                async with sessions() as db:
                    student = Student(stu_name='迁移验收')
                    courses = [Course(course_name='数据结构验收一'), Course(course_name='数据结构验收二')]
                    db.add_all([student, *courses])
                    await db.flush()
                    db.add_all([StudentKnowledgeMastery(stu_id=student.stu_id, course_id=c.course_id,
                        kg_node_name='栈', kg_degree=i, answered_count=1, correct_count=0)
                        for i,c in enumerate(courses)])
                    await db.commit()
                    first = await db.get(StudentKnowledgeMastery, (student.stu_id, courses[0].course_id, '栈'))
                    first.kg_degree = 4
                    await db.commit()
                    values = (await db.execute(select(StudentKnowledgeMastery.kg_degree)
                        .order_by(StudentKnowledgeMastery.course_id))).scalars().all()
                    assert values == [4,1], values
                # 有跨课程同名时降级必须明确失败，事务回滚保留版本及两条账本。
                result = await asyncio.to_thread(subprocess.run,
                    [sys.executable, '-m', 'alembic', 'downgrade', '014'], cwd=root, env=env,
                    capture_output=True, text=True, encoding='utf-8')
                assert result.returncode != 0 and '不能无损降级' in result.stderr
                async with target.connect() as db:
                    assert await db.scalar(text('SELECT version_num FROM alembic_version')) == heads[0]
                    assert await db.scalar(text('SELECT count(*) FROM student_knowledge_mastery')) == 2
                    def already_correct(sync_conn):
                        spec = importlib.util.spec_from_file_location('mastery_pk', root / 'alembic/versions/015_mastery_course_primary_key.py')
                        module = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(module)
                        with Operations.context(MigrationContext.configure(sync_conn)):
                            module.upgrade()
                        assert sync_conn.execute(text('SELECT kg_degree FROM student_knowledge_mastery ORDER BY course_id')).scalars().all() == [4,1]
                    await db.run_sync(already_correct)
                print('空库base→head、vector512/HNSW、全部ORM列/主键、015升降级、跨课程同名零覆盖、拒绝有损降级与正确主键不变通过')
            finally:
                if target is not None:
                    await target.dispose()
                if created:
                    # 名字由本次uuid生成，入口已核对；不删除任何既有库。
                    await conn.execute(text(f'DROP DATABASE "{name}"'))
                    print('本次临时空库已清理')
    finally:
        await admin.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-isolated-database", action="store_true", required=True)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    asyncio.run(check(args.preflight))
