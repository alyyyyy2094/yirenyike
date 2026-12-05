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
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import redis.asyncio as aioredis
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.account_scope import actor_id
from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_receipt import LearningReceipt
from app.models.question import Question
from app.models.mistake_pattern import MistakePattern
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.models.user import Student
from integration_guard import guarded_database_url, guarded_redis_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_DB_URL = os.environ.get("INTEGRATION_DATABASE_URL", "").strip()
INTEGRATION_REDIS_URL = os.environ.get("INTEGRATION_REDIS_URL", "").strip()
_SETTINGS_PLACEHOLDERS = {
    "DEBUG": "false",
    "AI_SERVICE_URL": "http://127.0.0.1:1",
    "AI_SERVICE_TOKEN": "ci-integration-token-0123456789abcdef0123456789abcdef",
    "SERVICE_TOKEN": "ci-integration-token-0123456789abcdef0123456789abcdef",
    "JWT_SECRET_KEY": "ci-integration-jwt-0123456789abcdef0123456789abcdef",
}


@unittest.skipUnless(
    INTEGRATION_DB_URL and INTEGRATION_REDIS_URL,
    "未设置 INTEGRATION_DATABASE_URL/INTEGRATION_REDIS_URL，跳过真实服务集成测试",
)
class RealServiceIntegrationTests(unittest.IsolatedAsyncioTestCase):
    _migrated = False
    _app_imported = False
    _head: str | None = None

    async def asyncSetUp(self):
        self.db_url = guarded_database_url(INTEGRATION_DB_URL)
        self.redis_url = guarded_redis_url(INTEGRATION_REDIS_URL)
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
                course_id=course.course_id, kg_id=public_graph.id, kg_node_name="队列",
                kg_node_uid=suffix, question_description="私有题A",
                question_answer="A", question_type="single_choice", question_difficulty=1,
                owner_id=students[0].stu_id,
            )
            question_b = Question(
                course_id=course.course_id, kg_id=public_graph.id, kg_node_name="队列",
                question_description="私有题B",
                question_answer="A", question_type="single_choice", question_difficulty=1,
                owner_id=students[1].stu_id,
            )
            question_public = Question(
                course_id=course.course_id, kg_id=public_graph.id, kg_node_name="栈",
                question_description="公共题",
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
            paper_a = ExamPaper(
                original_filename=f"paper-a-{suffix}.pdf", file_path="unused",
                kg_graph_id=public_graph.id, owner_id=students[0].stu_id, status="completed",
            )
            paper_b = ExamPaper(
                original_filename=f"paper-b-{suffix}.pdf", file_path="unused",
                kg_graph_id=public_graph.id, owner_id=students[1].stu_id, status="completed",
            )
            db.add_all([paper_a, paper_b])
            await db.flush()
            exam_question_a = ExamQuestion(paper_id=paper_a.id, question_no="1", content="私有卷题A")
            exam_question_b = ExamQuestion(paper_id=paper_b.id, question_no="1", content="私有卷题B")
            db.add_all([exam_question_a, exam_question_b])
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
            stuck_a = StuckPoint(
                stu_id=students[0].stu_id, kg_id=public_graph.id, kg_node_name="栈",
                description=f"私有卡点A-{suffix}", source="manual", status="open",
            )
            stuck_b = StuckPoint(
                stu_id=students[1].stu_id, kg_id=public_graph.id, kg_node_name="栈",
                description=f"私有卡点B-{suffix}", source="manual", status="open",
            )
            pattern_a = MistakePattern(
                stu_id=students[0].stu_id, course_id=course.course_id, kg_id=public_graph.id,
                kg_node_name="队列", description=f"私有共性A-{suffix}", source="insight",
            )
            pattern_b = MistakePattern(
                stu_id=students[1].stu_id, course_id=course.course_id, kg_id=public_graph.id,
                kg_node_name="队列", description=f"私有共性B-{suffix}", source="insight",
            )
            db.add_all([stuck_a, stuck_b, pattern_a, pattern_b])
            await db.commit()
            return {
                "suffix": suffix,
                "student_a": students[0].stu_id, "student_b": students[1].stu_id,
                "course_id": course.course_id, "graph_id": public_graph.id,
                "question_a": question_a.question_id, "question_b": question_b.question_id,
                "question_public": question_public.question_id,
                "source_a": source_a.id, "source_b": source_b.id, "source_public": source_public.id,
                "paper_a": paper_a.id, "paper_b": paper_b.id,
                "exam_question_a": exam_question_a.id, "exam_question_b": exam_question_b.id,
                "stuck_a": stuck_a.id, "stuck_b": stuck_b.id,
                "pattern_a": pattern_a.id, "pattern_b": pattern_b.id,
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

    async def test_cross_account_http_routes_on_real_postgres(self):
        ids = await self._seed_account_data()
        from app.core.database import get_db
        from app.core.deps import get_current_user
        from app.main import app

        current = {"id": ids["student_a"]}

        async def db_override():
            async with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {
            "id": current["id"], "user_type": "student",
        }
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://integration",
            ) as client:
                materials = (await client.get("/api/materials")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in materials if ids["suffix"] in item["filename"]},
                    {ids["source_a"], ids["source_public"]},
                )
                self.assertEqual((await client.get(f"/api/materials/{ids['source_a']}")).status_code, 200)
                self.assertEqual((await client.get(f"/api/materials/{ids['source_b']}")).status_code, 404)

                questions = (await client.get(
                    "/api/practice/questions", params={"course_id": ids["course_id"]},
                )).json()
                self.assertEqual(
                    {row["question_id"] for row in questions},
                    {ids["question_a"], ids["question_public"]},
                )
                self.assertEqual((await client.get(
                    f"/api/practice/questions/{ids['question_b']}")).status_code, 404)
                self.assertEqual((await client.get(
                    f"/api/exam/papers/{ids['paper_b']}")).status_code, 404)
                self.assertEqual((await client.put(
                    f"/api/exam/questions/{ids['exam_question_b']}/answer",
                    json={"answer": "B"},
                )).status_code, 404)

                stuck_items = (await client.get("/api/stuck-points")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in stuck_items if ids["suffix"] in item["description"]},
                    {ids["stuck_a"]},
                )
                pattern_items = (await client.get("/api/mistake-patterns")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in pattern_items if ids["suffix"] in item["description"]},
                    {ids["pattern_a"]},
                )
                self.assertEqual((await client.patch(
                    f"/api/stuck-points/{ids['stuck_b']}", json={"status": "resolved"},
                )).status_code, 404)
                self.assertEqual((await client.patch(
                    f"/api/mistake-patterns/{ids['pattern_b']}", json={"status": "resolved"},
                )).status_code, 404)

                current["id"] = ids["student_b"]
                materials = (await client.get("/api/materials")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in materials if ids["suffix"] in item["filename"]},
                    {ids["source_b"], ids["source_public"]},
                )
                self.assertEqual((await client.get(f"/api/materials/{ids['source_a']}")).status_code, 404)
                self.assertEqual((await client.get(
                    f"/api/practice/questions/{ids['question_a']}")).status_code, 404)
                self.assertEqual((await client.get(
                    f"/api/exam/papers/{ids['paper_a']}")).status_code, 404)
                stuck_items = (await client.get("/api/stuck-points")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in stuck_items if ids["suffix"] in item["description"]},
                    {ids["stuck_b"]},
                )
                pattern_items = (await client.get("/api/mistake-patterns")).json()["items"]
                self.assertEqual(
                    {item["id"] for item in pattern_items if ids["suffix"] in item["description"]},
                    {ids["pattern_b"]},
                )
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_current_user, None)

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

    async def test_migration_downgrade_and_reupgrade(self):
        heads = self._script_heads()
        self.assertEqual(len(heads), 1, f"迁移必须单 head：{heads}")
        await self._migrate_if_needed()
        # 显式回到 058：059 才建 learning_route_verifications；不能用 -1，
        # 否则新增迁移后只会退到 059，路由表仍在，且数据库会停在旧 head。
        self._run_alembic("downgrade", "058")
        async with self.engine.connect() as conn:
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
            route_table = await conn.scalar(text(
                "SELECT to_regclass('public.learning_route_verifications')"
            ))
            uid_column = await conn.scalar(text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='exercise_records' "
                "AND column_name='kg_node_uid'"
            ))
            uid_indexes = await conn.scalar(text(
                "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname IN ("
                "'ix_exercise_records_kg_node_uid',"
                "'ix_student_knowledge_mastery_kg_node_uid',"
                "'ix_stuck_points_kg_node_uid',"
                "'ix_mistake_patterns_kg_node_uid',"
                "'ix_exam_questions_kg_node_uid')"
            ))
        self.assertNotEqual(version, heads[0])
        self.assertIsNone(route_table)
        self.assertEqual(uid_column, 0)
        self.assertEqual(uid_indexes, 0)
        self._run_alembic("upgrade", "head")
        async with self.engine.connect() as conn:
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
            route_table = await conn.scalar(text(
                "SELECT to_regclass('public.learning_route_verifications')"
            ))
            uid_column = await conn.scalar(text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='public' AND table_name='exercise_records' "
                "AND column_name='kg_node_uid'"
            ))
            uid_indexes = await conn.scalar(text(
                "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname IN ("
                "'ix_exercise_records_kg_node_uid',"
                "'ix_student_knowledge_mastery_kg_node_uid',"
                "'ix_stuck_points_kg_node_uid',"
                "'ix_mistake_patterns_kg_node_uid',"
                "'ix_exam_questions_kg_node_uid')"
            ))
        self.assertEqual(version, heads[0])
        self.assertIsNotNone(route_table)
        self.assertEqual(uid_column, 1)
        self.assertEqual(uid_indexes, 5)

    async def test_receipt_atomic_rolls_back_multi_table_writes(self):
        ids = await self._seed_account_data()
        from app.services.learning_receipt_service import LearningReceiptService

        request_id = "atomic-" + uuid4().hex
        filename = "atomic-" + uuid4().hex + ".md"
        node_name = "原子回滚-" + uuid4().hex

        async def failing_execute(db):
            db.add(SourceDocument(
                kg_graph_id=ids["graph_id"], filename=filename,
                content="原子回滚资料", owner_id=ids["student_a"],
            ))
            db.add(StudentKnowledgeMastery(
                stu_id=ids["student_a"], course_id=ids["course_id"],
                kg_node_name=node_name, kg_degree=0.2, answered_count=1,
            ))
            await db.flush()
            raise RuntimeError("注入失败，要求回执与副作用整组回滚")

        with self.assertRaises(RuntimeError):
            async with self.Session() as db:
                await LearningReceiptService().atomic(
                    db, ids["student_a"], request_id, "note", {"kind": "ci"}, failing_execute,
                )
        async with self.Session() as db:
            self.assertIsNone(await db.get(
                LearningReceipt, (ids["student_a"], request_id)))
            self.assertEqual(await db.scalar(
                select(func.count()).select_from(SourceDocument)
                .where(SourceDocument.filename == filename)
            ), 0)
            self.assertEqual(await db.scalar(
                select(func.count()).select_from(StudentKnowledgeMastery)
                .where(StudentKnowledgeMastery.kg_node_name == node_name)
            ), 0)

    async def test_practice_receipt_recovers_after_effect_failure(self):
        ids = await self._seed_account_data()
        from app.models.consolidation import ReviewItem
        from app.models.exercise_record import ExerciseRecord
        from app.schemas.practice import ExerciseRecordCreate
        from app.services.learning_receipt_service import LearningReceiptService
        from app.services.mastery_service import MasteryService

        request_id = "practice-" + uuid4().hex
        payload = ExerciseRecordCreate(
            question_id=ids["question_a"], course_id=ids["course_id"],
            question_type="single_choice", question_difficulty=1, do_stu_answer="A",
        )
        service = LearningReceiptService()
        token = actor_id.set(ids["student_a"])
        try:
            with patch.object(MasteryService, "sync_course_mastery", new=AsyncMock()), \
                 patch.object(
                     LearningReceiptService, "_sync_practice",
                     side_effect=RuntimeError("注入效果同步失败"),
                 ):
                with self.assertRaises(RuntimeError):
                    async with self.Session() as db:
                        await service.submit_practice(
                            db, ids["student_a"], request_id, payload,
                        )

            async with self.Session() as db:
                receipt = await db.get(
                    LearningReceipt, (ids["student_a"], request_id))
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt.effects["mastery"], "pending")
                self.assertEqual(receipt.effects["review"], "pending")
                self.assertEqual(receipt.effects["profile"], "pending")
                self.assertEqual(await db.scalar(
                    select(func.count()).select_from(ExerciseRecord)
                    .where(ExerciseRecord.stu_id == ids["student_a"],
                           ExerciseRecord.question_id == ids["question_a"])
                ), 1)
                self.assertEqual(await db.scalar(
                    select(func.count()).select_from(StudentKnowledgeMastery)
                    .where(StudentKnowledgeMastery.stu_id == ids["student_a"],
                           StudentKnowledgeMastery.course_id == ids["course_id"],
                           StudentKnowledgeMastery.kg_node_name == "队列")
                ), 0)
                self.assertEqual(await db.scalar(
                    select(func.count()).select_from(ReviewItem)
                    .where(ReviewItem.stu_id == ids["student_a"],
                           ReviewItem.question_id == ids["question_a"])
                ), 0)

            with patch.object(MasteryService, "sync_course_mastery", new=AsyncMock()):
                async with self.Session() as db:
                    result = await service.recover(
                        db, ids["student_a"], request_id)
            self.assertEqual(result["receipt"]["effects"]["mastery"], "success")
            self.assertEqual(result["receipt"]["effects"]["review"], "success")
            self.assertEqual(result["receipt"]["effects"]["profile"], "success")

            async with self.Session() as db:
                self.assertEqual(await db.scalar(
                    select(func.count()).select_from(StudentKnowledgeMastery)
                    .where(StudentKnowledgeMastery.stu_id == ids["student_a"],
                           StudentKnowledgeMastery.course_id == ids["course_id"],
                           StudentKnowledgeMastery.kg_node_name == "队列")
                ), 1)
                self.assertEqual(await db.scalar(
                    select(func.count()).select_from(ReviewItem)
                    .where(ReviewItem.stu_id == ids["student_a"],
                           ReviewItem.question_id == ids["question_a"])
                ), 1)
        finally:
            actor_id.reset(token)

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
