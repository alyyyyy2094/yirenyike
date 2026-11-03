"""在独立数据库或临时 PostgreSQL schema 验证 032，不操作业务表。"""
import argparse
import asyncio
import importlib.util
import os
from pathlib import Path
import sys
from uuid import uuid4

os.environ["DEBUG"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from app.models import Student, KgGraph, Course, Question, ExerciseRecord
from app.models.learning_run import (LearningCatalog, LearningResource, LearnerCourseState, LearningRun,
    LearningActivity, LearningExposure, LearningAttempt, LearningCommand)

MODELS = (LearningCatalog, LearningResource, LearnerCourseState, LearningRun, LearningActivity,
          LearningExposure, LearningAttempt, LearningCommand)


def check(connection):
    for model in (Student, KgGraph, Course, Question, ExerciseRecord):
        model.__table__.create(connection)
    path = Path(__file__).resolve().parents[1] / "alembic/versions/032_learning_runs.py"
    spec = importlib.util.spec_from_file_location("learning_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        for model in MODELS:
            columns = inspect(connection).get_columns(model.__tablename__)
            assert {c["name"]: c["nullable"] for c in columns} == {c.name: c.nullable for c in model.__table__.columns}
            assert {i["name"] for i in inspect(connection).get_indexes(model.__tablename__) if not i.get("duplicates_constraint")} == {i.name for i in model.__table__.indexes}
        migration.downgrade()
        assert not set(m.__tablename__ for m in MODELS) & set(inspect(connection).get_table_names())
        migration.upgrade()


async def postgres():
    from app.core.database import engine
    name = "verify_learning_" + uuid4().hex
    async with engine.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{name}"'))
        await connection.execute(text(f'SET LOCAL search_path TO "{name}"'))
        await connection.run_sync(check)
        # 名称仅由随机 UUID 组成；所有测试对象都限制在新建 schema。
        await connection.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
    await engine.dispose()
    print("PostgreSQL：032 升级、8 表列/索引、降级和重建通过；临时 schema 已删除")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--postgres", action="store_true")
    args = parser.parse_args()
    if args.postgres:
        asyncio.run(postgres())
    else:
        with create_engine("sqlite:///:memory:").begin() as connection:
            check(connection)
        print("SQLite：032 升级、8 表列/索引、降级和重建通过")
