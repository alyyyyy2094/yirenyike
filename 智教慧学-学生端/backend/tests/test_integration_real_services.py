# -*- coding: utf-8 -*-
"""真实 PostgreSQL/AGE/Redis 集成骨架。

默认跳过；只有显式设置 `INTEGRATION_DATABASE_URL` 与 `INTEGRATION_REDIS_URL`
时才连接真实服务。数据库名必须包含 `_ci`、`_integration` 或 `_test`，且默认只
允许本机地址，避免误连业务库。CI 由 `.github/workflows/code-health-ci.yml`
的 integration job 启动 PostgreSQL（AGE + pgvector）与 Redis 后运行本文件。

本文件只建立可复用的最小闸门：扩展、迁移单 head、账号范围、事务回滚、
Redis 往返和 `/ready`。更深的事务所有权、账号矩阵和跨服务契约按 AM-03/
AM-04/AM-10/AM-13 后续批次扩展，不在骨架阶段冒充已完成。
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import uuid4

import httpx
import redis.asyncio as aioredis
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.account_scope import actor_id
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.user import Student

BACKEND_ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_DB_URL = os.environ.get("INTEGRATION_DATABASE_URL", "").strip()
INTEGRATION_REDIS_URL = os.environ.get("INTEGRATION_REDIS_URL", "").strip()
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_SAFE_DB_MARKERS = ("_ci", "_integration", "_test")
_SETTINGS_PLACEHOLDERS = {
    "DEBUG": "false",
    "AI_SERVICE_URL": "http://127.0.0.1:1",
    "AI_SERVICE_TOKEN": "ci-integration-token-0123456789abcdef0123456789abcdef",
    "SERVICE_TOKEN": "ci-integration-token-0123456789abcdef0123456789abcdef",
    "JWT_SECRET_KEY": "ci-integration-jwt-0123456789abcdef0123456789abcdef",
}


def _guarded_database_url(raw: str):
    url = make_url(raw)
    if url.drivername != "postgresql+asyncpg":
        raise RuntimeError("INTEGRATION_DATABASE_URL 必须是 postgresql+asyncpg://")
    name = url.database or ""
    if not any(marker in name for marker in _SAFE_DB_MARKERS):
        raise RuntimeError(
            "集成测试库名必须包含 _ci/_integration/_test；拒绝连接业务库 "
            f"{name or '<空>'}"
        )
    if url.host not in _LOCAL_HOSTS and os.environ.get("INTEGRATION_ALLOW_REMOTE") != "1":
        raise RuntimeError("集成测试默认只允许本机数据库；远程库需 INTEGRATION_ALLOW_REMOTE=1")
    return url


def _guarded_redis_url(raw: str):
    url = make_url(raw)
    if url.host not in _LOCAL_HOSTS and os.environ.get("INTEGRATION_ALLOW_REMOTE") != "1":
        raise RuntimeError("集成测试默认只允许本机 Redis；远程 Redis 需 INTEGRATION_ALLOW_REMOTE=1")
    return raw


@unittest.skipUnless(
    INTEGRATION_DB_URL and INTEGRATION_REDIS_URL,
    "未设置 INTEGRATION_DATABASE_URL/INTEGRATION_REDIS_URL，跳过真实服务集成测试",
)
class RealServiceIntegrationTests(unittest.IsolatedAsyncioTestCase):
    _migrated = False
    _app_imported = False
    _head: str | None = None

    async def asyncSetUp(self):
        self.db_url = _guarded_database_url(INTEGRATION_DB_URL)
        self.redis_url = _guarded_redis_url(INTEGRATION_REDIS_URL)
        self.engine = create_async_engine(self.db_url, pool_pre_ping=True)
        self.Session = async_sessionmaker(self.engine, expire_on_commit=False)
        if not type(self)._app_imported:
            # app.main 在导入时安装账号范围 ORM 过滤器；不启动 lifespan。
            import app.main  # noqa: F401
            type(self)._app_imported = True
        # 种子数据必须绕过请求级账号过滤；每个测试结束恢复原上下文。
        self._scope_token = actor_id.set(None)
        # AGE 镜像把 age 放进 shared_preload_libraries；新建空库必须先有 ag_catalog，
        # 否则迁移 002 的 DROP INDEX 会被 AGE 钩子按 ag_catalog 解析而失败。
        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS age"))
        await self._migrate_if_needed()

    async def asyncTearDown(self):
        actor_id.reset(self._scope_token)
        await self.engine.dispose()

    def _run_alembic(self, *args: str) -> str:
        env = dict(os.environ)
        env.update({**{k: v for k, v in _SETTINGS_PLACEHOLDERS.items() if k not in env},
                    "DATABASE_URL": INTEGRATION_DB_URL, "PYTHONUTF8": "1"})
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=str(BACKEND_ROOT), env=env, capture_output=True, text=True,
            encoding="utf-8", timeout=600,
        )
        output = (result.stdout or "") + (result.stderr or "")
        if result.returncode:
            self.fail(f"alembic {' '.join(args)} 失败：\n{output[-4000:]}")
        return output

    def _script_heads(self) -> list[str]:
        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        return ScriptDirectory.from_config(config).get_heads()

    async def _migrate_if_needed(self):
        if type(self)._migrated:
            return
        heads = self._script_heads()
        self.assertEqual(len(heads), 1, f"迁移必须单 head：{heads}")
        type(self)._head = heads[0]
        self._run_alembic("upgrade", "head")
        type(self)._migrated = True

    async def test_extensions_migration_head_and_key_schema(self):
        heads = self._script_heads()
        self.assertEqual(len(heads), 1, f"迁移必须单 head：{heads}")
        self._run_alembic("upgrade", "head")
        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS age"))
        async with self.engine.connect() as conn:
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
            self.assertEqual(version, heads[0])
            extensions = set((await conn.execute(text(
                "SELECT extname FROM pg_extension WHERE extname IN ('age','vector','pg_trgm')"
            ))).scalars().all())
            self.assertEqual(extensions, {"age", "vector", "pg_trgm"})
            vector_type = await conn.scalar(text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                "WHERE attrelid='document_chunks'::regclass AND attname='embedding'"
            ))
            self.assertEqual(vector_type, "vector(512)")
            hnsw = await conn.scalar(text(
                "SELECT count(*) FROM pg_indexes WHERE tablename='document_chunks' "
                "AND indexdef LIKE '%USING hnsw%vector_cosine_ops%'"
            ))
            self.assertEqual(hnsw, 1)

    async def _seed_account_data(self) -> dict[str, int | str]:
        suffix = uuid4().hex
        async with self.Session() as db:
            students = [
                Student(stu_name=f"集成学生{suffix}", stu_email=f"{suffix}-{i}@ci.local", stu_pwd="x")
                for i in range(2)
            ]
            db.add_all(students)
            await db.flush()
            public_graph = KgGraph(
                graph_name=f"ci-public-{suffix}", original_filename="ci.md",
                status="completed", is_public=True,
            )
            private_a = KgGraph(
                graph_name=f"ci-a-{suffix}", original_filename="ci-a.md",
                status="completed", owner_id=students[0].stu_id,
            )
            private_b = KgGraph(
                graph_name=f"ci-b-{suffix}", original_filename="ci-b.md",
                status="completed", owner_id=students[1].stu_id,
            )
            db.add_all([public_graph, private_a, private_b])
            await db.flush()
            course = Course(
                course_name=f"集成课程{suffix}", kg_id=public_graph.id, is_public=True,
            )
            db.add(course)
            await db.flush()
            question_a = Question(
                course_id=course.course_id, question_description="私有题A",
                question_answer="A", question_type="single_choice", question_difficulty=1,
                owner_id=students[0].stu_id,
            )
            question_b = Question(
                course_id=course.course_id, question_description="私有题B",
                question_answer="A", question_type="single_choice", question_difficulty=1,
                owner_id=students[1].stu_id,
            )
            question_public = Question(
                course_id=course.course_id, question_description="公共题",
                question_answer="A", question_type="single_choice", question_difficulty=1,
                is_public=True,
            )
            source_a = SourceDocument(
                kg_graph_id=public_graph.id, filename=f"a-{suffix}.md",
                content="私有资料A", owner_id=students[0].stu_id,
            )
            source_b = SourceDocument(
                kg_graph_id=public_graph.id, filename=f"b-{suffix}.md",
                content="私有资料B", owner_id=students[1].stu_id,
            )
            source_public = SourceDocument(
                kg_graph_id=public_graph.id, filename=f"public-{suffix}.md",
                content="公共资料", is_public=True,
            )
            db.add_all([question_a, question_b, question_public, source_a, source_b, source_public])
            db.add_all([
                StudentKnowledgeMastery(
                    stu_id=students[0].stu_id, course_id=course.course_id,
                    kg_node_name="栈", kg_degree=0.5, answered_count=2,
                ),
                StudentKnowledgeMastery(
                    stu_id=students[1].stu_id, course_id=course.course_id,
                    kg_node_name="栈", kg_degree=0.9, answered_count=5,
                ),
            ])
            await db.commit()
            return {
                "suffix": suffix,
                "student_a": students[0].stu_id, "student_b": students[1].stu_id,
                "course_id": course.course_id, "graph_id": public_graph.id,
                "question_a": question_a.question_id, "question_b": question_b.question_id,
                "question_public": question_public.question_id,
                "source_a": source_a.id, "source_b": source_b.id, "source_public": source_public.id,
            }

    async def test_account_scope_filters_on_real_postgres(self):
        ids = await self._seed_account_data()
        suffix = ids["suffix"]
        token = actor_id.set(ids["student_a"])
        try:
            async with self.Session() as db:
                sources = (await db.scalars(
                    select(SourceDocument).where(SourceDocument.filename.like(f"%{suffix}%"))
                )).all()
                self.assertEqual({row.id for row in sources}, {ids["source_a"], ids["source_public"]})
                questions = (await db.scalars(select(Question))).all()
                question_ids = {row.question_id for row in questions}
                self.assertIn(ids["question_a"], question_ids)
                self.assertIn(ids["question_public"], question_ids)
                self.assertNotIn(ids["question_b"], question_ids)
                masteries = (await db.scalars(
                    select(StudentKnowledgeMastery)
                    .where(StudentKnowledgeMastery.course_id == ids["course_id"])
                )).all()
                self.assertEqual({row.stu_id for row in masteries}, {ids["student_a"]})
                blocked = await db.execute(
                    update(Question).where(Question.question_id == ids["question_b"])
                    .values(question_description="越权改写")
                )
                self.assertEqual(blocked.rowcount, 0)
                await db.rollback()
        finally:
            actor_id.reset(token)

        token = actor_id.set(ids["student_b"])
        try:
            async with self.Session() as db:
                sources = (await db.scalars(
                    select(SourceDocument).where(SourceDocument.filename.like(f"%{suffix}%"))
                )).all()
                self.assertEqual({row.id for row in sources}, {ids["source_b"], ids["source_public"]})
        finally:
            actor_id.reset(token)

    async def test_transaction_rollback_leaves_no_half_write(self):
        ids = await self._seed_account_data()
        node_name = "回滚-" + uuid4().hex
        filename = "回滚-" + uuid4().hex + ".md"
        with self.assertRaises(RuntimeError):
            async with self.Session() as db:
                db.add(StudentKnowledgeMastery(
                    stu_id=ids["student_a"], course_id=ids["course_id"],
                    kg_node_name=node_name, kg_degree=0.3, answered_count=1,
                ))
                db.add(SourceDocument(
                    kg_graph_id=ids["graph_id"], filename=filename,
                    content="事务回滚", owner_id=ids["student_a"],
                ))
                await db.flush()
                raise RuntimeError("注入失败，要求整组回滚")
        async with self.Session() as db:
            mastery_count = await db.scalar(
                select(func.count()).select_from(StudentKnowledgeMastery)
                .where(StudentKnowledgeMastery.kg_node_name == node_name)
            )
            source_count = await db.scalar(
                select(func.count()).select_from(SourceDocument)
                .where(SourceDocument.filename == filename)
            )
        self.assertEqual(mastery_count, 0)
        self.assertEqual(source_count, 0)

    async def test_redis_round_trip(self):
        client = aioredis.from_url(self.redis_url, decode_responses=True)
        key = "integration:smoke:" + uuid4().hex
        try:
            await client.set(key, "ok", ex=30)
            self.assertEqual(await client.get(key), "ok")
        finally:
            await client.delete(key)
            await client.aclose()

    async def test_ready_endpoint_uses_real_database(self):
        from app.core.database import get_db
        from app.main import app, probe_ai_ready

        async def db_override():
            async with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[probe_ai_ready] = lambda: {"status": "ok"}
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://integration",
            ) as client:
                response = await client.get("/ready")
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(probe_ai_ready, None)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["ai"], "ok")
        self.assertEqual(body["alembic_version"], self._head)
