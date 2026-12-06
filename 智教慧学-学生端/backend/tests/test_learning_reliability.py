"""隔离 ASGI 联调，覆盖规则任务、原账本恢复和双账号来源权限。"""
import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import test_mastery_batch  # noqa: F401  仅引入本地测试占位配置
import httpx
from fastapi import Request
from sqlalchemy import event, func, select
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base, get_db
from app.core.deps import get_current_user
from app.main import app
from app.models import Course, ExerciseRecord, KgGraph, Question, ReviewGradeLog, ReviewItem, Student, StudentKnowledgeMastery
from app.models.operation import OperationQuestion, OperationRecord
from app.services.learning_catalog import install_catalog
from app.services.mastery_service import MasteryService
from app.services.planning_client import PlanningClient
from app.services.practice_service import PracticeService

PG_URL = os.getenv("TEST_LEARNING_RELIABILITY_POSTGRES_URL")


class LearningReliabilityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        schema = "verify_a_" + uuid4().hex if PG_URL else None
        if schema:
            self.engine = create_async_engine(PG_URL, connect_args={"server_settings": {"search_path": schema}})
        else:
            self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)

        if schema:
            async def cleanup():
                async with self.engine.begin() as conn:
                    await conn.execute(DropSchema(schema, cascade=True, if_exists=True))

            self.addAsyncCleanup(cleanup)
        else:
            @event.listens_for(self.engine.sync_engine, "connect")
            def use_explicit_transactions(connection, record):
                connection.isolation_level = None

            @event.listens_for(self.engine.sync_engine, "begin")
            def begin(connection):
                connection.exec_driver_sql("BEGIN")

        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as conn:
            if schema:
                await conn.execute(CreateSchema(schema))
            await conn.run_sync(Base.metadata.create_all)
        graph = patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value={
            "nodes": [dict(id="fixture:node", name="中序遍历", uid="fixture:node", type="KnowledgePoint")],
            "edges": [],
        }))
        graph.start()
        self.addCleanup(graph.stop)
        async with self.sessions() as db:
            db.add_all([Student(stu_id=101, stu_name="合成甲"), Student(stu_id=102, stu_name="合成乙"),
                        KgGraph(id=20, graph_name="fixture", original_filename="test.txt", status="completed", is_public=True)])
            await db.flush()
            db.add(Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True))
            await db.commit()
            db.add(Question(question_id=90, course_id=10, kg_id=20, kg_node_name="中序遍历",
                            kg_node_uid="fixture:node", is_public=True, question_type="single_choice",
                            question_description="中序遍历中，根节点在何时访问？", question_answer="B",
                            question_options=["A. 左子树之前", "B. 左子树之后、右子树之前"], question_difficulty=2))
            await db.commit()
            await install_catalog(db, 10, "fixture:node")

        async def db_override():
            async with self.sessions() as db:
                yield db

        async def current_user(request: Request):
            return {"id": int(request.headers.get("X-Test-Student", "101"))}

        self.addCleanup(app.dependency_overrides.clear)
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = current_user
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    @staticmethod
    def practice(answer="B"):
        return dict(question_id=90, course_id=10, question_type="single_choice",
                    question_difficulty=2, do_stu_answer=answer)

    async def post(self, path, payload, key=None, student=101, status=200):
        headers = {"X-Test-Student": str(student)}
        if key:
            headers["Idempotency-Key"] = key
        result = await self.client.post("/api" + path, json=payload, headers=headers)
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    async def get(self, path, student=101, status=200):
        result = await self.client.get("/api" + path, headers={"X-Test-Student": str(student)})
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    async def test_practice_failure_recovery_only_completes_missing_effect(self):
        key = str(uuid4())
        from app.services.daily_service import DailyService
        with patch.object(DailyService, "invalidate_today", AsyncMock(side_effect=RuntimeError("隔离故障"))):
            first = await self.post("/practice/submit", self.practice(), key)
        self.assertEqual(first["receipt"]["effects"]["profile"], "pending")
        self.assertEqual(first["receipt"]["effects"]["plan"], "not_applicable")
        self.assertEqual(first["receipt"]["effects"]["mastery"], "success")
        self.assertEqual(first["receipt"]["effects"]["review"], "success")
        evidence = await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node")
        self.assertEqual(evidence["pending_receipts"][0]["request_id"], key)
        await self.get(f"/learning/receipts/{key}", student=102, status=404)
        with patch.object(PracticeService, "submit_exercise", AsyncMock(side_effect=AssertionError("不得重判"))), \
                patch.object(MasteryService, "update_knowledge_mastery", AsyncMock(side_effect=AssertionError("不得再次写分"))) as mastery:
            recovered = await self.post(f"/learning/receipts/{key}/recover", {})
            replay = await self.post("/practice/submit", self.practice(), key)
            mastery.assert_not_awaited()
        self.assertEqual(recovered["receipt"]["status"], "synced")
        self.assertEqual(first["do_id"], replay["do_id"])
        await self.post("/practice/submit", self.practice("A"), key, status=409)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ExerciseRecord)), 1)
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewItem)), 1)
            mastery = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            self.assertEqual(mastery.answered_count, 1)
        batch = await self.post("/learning/mastery/batch", dict(course_id=10, node_names=["中序遍历"]))
        evidence = await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node")
        self.assertEqual(evidence["mastery"], batch["node_states"]["中序遍历"])
        self.assertEqual(evidence["answered_question_coverage"], 1)
        self.assertEqual(evidence["pending_receipts"], [])
        cold = await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node", student=102)
        self.assertIsNone(cold["mastery"])
        self.assertEqual(cold["exercises"], [])

    async def test_practice_new_key_is_a_real_redo_old_snapshot_is_preserved(self):
        key = str(uuid4())
        first = await self.post("/practice/submit", self.practice(), key)
        redo = await self.post("/practice/submit", self.practice("A"), str(uuid4()))
        self.assertEqual(first["do_id"], redo["do_id"])
        self.assertFalse(redo["do_isTrue"])
        old = await self.get(f"/learning/receipts/{key}")
        self.assertTrue(old["result"]["do_isTrue"])
        other = await self.post("/practice/submit", self.practice(), key, student=102)
        self.assertNotEqual(other["do_id"], first["do_id"])

    async def test_review_read_then_self_grade_deduplicates_and_checks_schedule(self):
        await self.post("/practice/submit", self.practice("A"), str(uuid4()))
        async with self.sessions() as db:
            item = await db.scalar(select(ReviewItem).where(ReviewItem.stu_id == 101))
            item_id = item.id
        recall = await self.get(f"/review/{item_id}/study")
        checked = await self.get(f"/review/{item_id}/study?reveal=true")
        self.assertIsNone(recall["reference"])
        self.assertEqual(checked["reference"]["text"], "B")
        await self.get(f"/review/{item_id}/study", student=102, status=404)
        key = str(uuid4())
        body = dict(rating="good", expected_due_date=recall["due_date"])
        first = await self.post(f"/review/{item_id}/grade", body, key)
        replay = await self.post(f"/review/{item_id}/grade", body, key)
        self.assertEqual(first, replay)
        await self.post(f"/review/{item_id}/grade", body, str(uuid4()), status=409)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewGradeLog)), 1)

            mastery = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            self.assertEqual((mastery.answered_count, mastery.review_count), (1, 1))

    async def test_operation_source_binds_actual_grade_and_rejects_changed_question(self):
        tree = dict(value="A", left=dict(value="B"), right=dict(value="C"))
        actions = [dict(op="pick", value=label) for label in "BAC"]
        async with self.sessions() as db:
            db.add(OperationQuestion(id=901, course_id=10, is_public=True, structure_type="tree_traversal",
                   kg_node_name="中序遍历", title="中序操作",
                   initial_state=dict(type="tree_traversal", tree=tree, traversal="inorder",
                                      _learning_identity=dict(kg_id=20, uid="fixture:node")),
                   expected_ops=actions, values_pool=list("BAC")))
            await db.commit()
        key = str(uuid4())
        first = await self.post("/operation/questions/901/submit", dict(actions=actions), key)
        replay = await self.post("/operation/questions/901/submit", dict(actions=actions), key)
        self.assertEqual(first, replay)
        path = f"/learning/sources/operation-records/{first['record_id']}"
        source = await self.get(path)
        self.assertEqual(source["scope"], "binary_tree.inorder")
        await self.get(path, student=102, status=404)
        run = await self.post("/learning/runs", dict(request_id=str(uuid4()), planning_mode="rules", scope_confirmed=True,
                              **{k: source[k] for k in ("source", "course_id", "scope", "goal")}))
        self.assertEqual(run["source"]["kind"], "operation_record")
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(OperationRecord)), 1)
            question = await db.get(OperationQuestion, 901)
            question.difficulty = 3
            await db.commit()
        await self.get(path, status=409)
        await self.post(f"/learning/runs/{run['id']}/commands", dict(action="confirm", request_id=str(uuid4()),
                        expected_version=run["version"], decision_id=run["proposal"]["decision_id"]), status=409)

    async def test_goal_resolution_reuses_catalog_response_model(self):
        resolved = await self.post("/learning/goals/resolve", dict(course_id=10, goal="中序遍历"))
        self.assertEqual(resolved["status"], "resolved")
        self.assertEqual(resolved["choices"][0]["scope"], "binary_tree.inorder")
        self.assertIn("completion_policy", resolved["choices"][0])

    async def test_catalog_list_and_readiness_use_response_models(self):
        catalogs = await self.get("/learning/catalogs")
        self.assertEqual(len(catalogs), 1)
        self.assertEqual(catalogs[0]["scope"], "binary_tree.inorder")
        self.assertIn("completion_policy", catalogs[0])
        self.assertEqual(await self.get("/learning/catalogs", student=102), catalogs)
        ready = await self.get("/learning/catalogs/10/readiness?scope=binary_tree.inorder")
        self.assertTrue(ready["ready"])
        self.assertEqual(ready["counts"]["independent_check"], 10)

    async def _complete_rules(self):
        ready = await self.get("/learning/catalogs/10/readiness?scope=binary_tree.inorder")
        self.assertEqual(ready["counts"], dict(learn=1, practice=2, independent_check=10, unseen_distinct_checks=10))
        body = dict(course_id=10, goal="独立完成二叉树中序遍历", scope="binary_tree.inorder",
                    scope_confirmed=True, planning_mode="rules", request_id=str(uuid4()), minutes=20)
        with patch.object(PlanningClient, "plan", AsyncMock(side_effect=AssertionError("规则任务不能发起模型请求"))) as planner:
            run = await self.post("/learning/runs", body)
            duplicate = await self.post("/learning/runs", body)
            self.assertEqual(run["id"], duplicate["id"])
            route = f"/learning/runs/{run['id']}"
            await self.get(route, student=102, status=404)

            async def command(path, **payload):
                return await self.post(path, dict(request_id=str(uuid4()), expected_version=run["version"], **payload))

            run = await command(route + "/commands", action="confirm", decision_id=run["proposal"]["decision_id"])
            await self.post(route + "/commands", dict(action="pause", request_id=str(uuid4()),
                            expected_version=1), status=409)
            run = await command(route + "/commands", action="pause")
            self.assertEqual((await self.get(route))["status"], "paused")
            run = await command(route + "/commands", action="resume")
            activity = run["current_activity_id"]
            run = (await command(f"/learning/activities/{activity}/enter"))["run"]
            run = await command(f"/learning/activities/{activity}/acknowledge")
            for correct_option in ("A", "C", "B"):
                activity = run["current_activity_id"]
                entered = await command(f"/learning/activities/{activity}/enter")
                run = entered["run"]
                self.assertNotIn("question_answer", entered["content"])
                attempt = next(row["attempt"] for row in run["activities"] if row["id"] == activity)
                run = (await command(f"/learning/attempts/{attempt['id']}/submit", answer=correct_option))["run"]
            planner.assert_not_awaited()
        self.assertEqual((run["status"], run["independent_passed"], run["planning_requests"]), ("completed", 2, 0))
        evidence = await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node")
        self.assertEqual(evidence["independent_passes"], 2)
        self.assertEqual(evidence["mastery"]["answered_count"], 3)

        return run

    async def test_rules_complete_a_real_task_without_planner_or_guessing_mastery(self):
        await self._complete_rules()

    async def test_inorder_delayed_recall_excludes_seen_trees_and_is_idempotent(self):
        from datetime import timedelta
        from app.services.consolidation_service import _utcnow, LEARNING_RECALL
        run = await self._complete_rules()
        async with self.sessions() as db:
            item = await db.scalar(select(ReviewItem).where(
                ReviewItem.card_meta["kind"].as_string() == LEARNING_RECALL))
            item_id = item.id
        path = f"/review/{item_id}/recall"
        await self.post(path + "/enter", {}, status=409)
        await self.post(path + "/enter", {}, student=102, status=404)
        await self.post(f"/review/{item_id}/grade", dict(rating="good"), status=409)
        async with self.sessions() as db:
            item = await db.get(ReviewItem, item_id)
            item.due_date = _utcnow() - timedelta(seconds=1)
            await db.commit()
        question = await self.post(path + "/enter", {})
        self.assertNotIn("question_answer", question)
        self.assertEqual(question, await self.post(path + "/enter", {}))
        async with self.sessions() as db:
            item = await db.get(ReviewItem, item_id)
            active = item.card_meta["active"]
            answer = active["content"]["question_answer"]
        ready = await self.get("/learning/catalogs/10/readiness?scope=binary_tree.inorder")
        self.assertEqual(ready["counts"]["unseen_distinct_checks"], 7)
        payload = dict(attempt_id=question["attempt_id"], answer=answer)
        result = await self.post(path + "/submit", payload)
        self.assertTrue(result["correct"])
        self.assertEqual(result, await self.post(path + "/submit", payload))
        await self.post(path + "/submit", dict(payload, answer="A" if answer != "A" else "B"), status=409)
        task = await self.get(f"/learning/runs/{run['id']}")
        self.assertEqual(task["independent_passed"], 2)
        evidence = await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node")
        self.assertEqual(evidence["mastery"]["answered_count"], 3)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewGradeLog)), 1)

        deleted = await self.client.delete(f"/api/review/{item_id}")
        self.assertEqual(deleted.status_code, 200)
        ready = await self.get("/learning/catalogs/10/readiness?scope=binary_tree.inorder")
        self.assertEqual(ready["counts"]["unseen_distinct_checks"], 7)

    async def test_practice_missing_mastery_rolls_back_partial_effect_and_recovers_once(self):
        from app.services.consolidation_service import ReviewService
        key = str(uuid4())
        original = ReviewService.enqueue
        async def fail_after_write(service, *args, **kwargs):
            await original(service, *args, **kwargs)
            raise RuntimeError("写入后模拟故障")
        with patch.object(ReviewService, "enqueue", fail_after_write):
            first = await self.post("/practice/submit", self.practice(), key)
        self.assertEqual(first["receipt"]["effects"]["review"], "pending")
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewItem)), 0)
        fixed = await self.post(f"/learning/receipts/{key}/recover", {})
        self.assertEqual(fixed["receipt"]["status"], "synced")
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewItem)), 1)
            state = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            self.assertEqual(state.answered_count, 1)

    async def test_changed_question_blocks_old_pending_effect_without_blocking_new_work(self):
        key = str(uuid4())
        with patch.object(MasteryService, "update_knowledge_mastery", AsyncMock(side_effect=RuntimeError("断链"))):
            first = await self.post("/practice/submit", self.practice(), key)
        self.assertEqual(first["receipt"]["effects"]["mastery"], "pending")
        await self.post("/practice/submit", self.practice(), str(uuid4()), status=409)
        async with self.sessions() as db:
            question = await db.get(Question, 90)
            question.question_description += "（题面更新）"
            await db.commit()
        old = await self.post(f"/learning/receipts/{key}/recover", {})
        self.assertEqual(old["receipt"]["status"], "blocked")
        self.assertEqual(old["receipt"]["reason"], "source_changed")
        new = await self.post("/practice/submit", self.practice(), str(uuid4()))
        self.assertEqual(new["receipt"]["status"], "synced")
        async with self.sessions() as db:
            state = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            self.assertEqual(state.answered_count, 1)

    async def test_saved_grade_survives_disconnect_before_effects(self):
        from app.services.learning_receipt_service import LearningReceiptService
        key = str(uuid4())
        with patch.object(LearningReceiptService, "recover", AsyncMock(side_effect=RuntimeError("模拟进程中断"))):
            with self.assertRaises(RuntimeError):
                await self.post("/practice/submit", self.practice(), key)
        saved = await self.get(f"/learning/receipts/{key}")
        self.assertEqual(saved["receipt"]["status"], "pending")
        with patch.object(PracticeService, "submit_exercise", AsyncMock(side_effect=AssertionError("不应重判"))):
            fixed = await self.post(f"/learning/receipts/{key}/recover", {})
        self.assertEqual(fixed["result"], saved["result"])
        self.assertEqual(fixed["receipt"]["status"], "synced")

    async def test_request_scope_and_header_validation(self):
        await self.post("/practice/submit", self.practice(), "short", status=422)
        await self.post("/practice/submit", self.practice(), "unsafe/key", status=422)
        forged = await self.post("/practice/submit", dict(self.practice(), stu_id=102), str(uuid4()))
        self.assertEqual(forged["stu_id"], 101)
        await self.get("/learning/mastery/evidence?course_id=10&node_uid=unknown", status=404)
        await self.get("/learning/mastery/evidence?course_id=10&node_uid=fixture:node&limit=51", status=422)

    async def test_shared_contract_examples_execute_against_real_routes(self):
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "tools/fixtures/a_learning_receipt_cases.json"
        for case in json.loads(path.read_text("utf-8"))["cases"]:
            with self.subTest(case=case["name"]):
                if case["method"] == "GET":
                    result = await self.get(case["path"], student=case.get("student", 101), status=case["status"])
                else:
                    result = await self.post(case["path"], case["body"], case.get("key"),
                                             student=case.get("student", 101), status=case["status"])
                if "receipt_status" in case:
                    self.assertEqual(result["receipt"]["status"], case["receipt_status"])

    async def test_review_feedback_does_not_update_same_name_in_another_course(self):
        await self.post("/practice/submit", self.practice("A"), str(uuid4()))
        async with self.sessions() as db:
            db.add(KgGraph(id=21, graph_name="另一图", original_filename="test.txt", status="completed", is_public=True))
            await db.flush()
            db.add(Course(course_id=11, course_name="隔离课程乙", kg_id=21, is_public=True))
            await db.flush()
            db.add(StudentKnowledgeMastery(stu_id=101, course_id=11, kg_node_name="中序遍历",
                kg_id=21, kg_node_uid="other:node", kg_degree=0.4, answered_count=1, correct_count=0, review_count=0))
            await db.commit()
            item = await db.scalar(select(ReviewItem).where(ReviewItem.stu_id == 101))
            item_id = item.id
        study = await self.get(f"/review/{item_id}/study")
        await self.post(f"/review/{item_id}/grade", dict(rating="good", expected_due_date=study["due_date"]), str(uuid4()))
        async with self.sessions() as db:
            original = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            other = await db.get(StudentKnowledgeMastery, (101, 11, "中序遍历"))
            self.assertEqual((original.review_count, other.review_count), (1, 0))

    async def test_migration_044_preserves_historical_operation_and_matches_metadata(self):
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect, text
        from app.models.learning_receipt import LearningReceipt, LearningReviewExposure
        import importlib.util
        from pathlib import Path
        async with self.sessions() as db:
            question = OperationQuestion(id=910, course_id=10, is_public=True, structure_type="stack",
                title="迁移合成题", initial_state=dict(values=[], capacity=3), expected_ops=[], values_pool=[])
            db.add(question)
            await db.flush()
            db.add(OperationRecord(id=910, stu_id=101, question_id=910, action_log=[], step_results=[], is_correct=True))
            await db.commit()
        def check(conn):
            # 还原 043 的受影响表形态，保留真实历史行，再应用唯一后继迁移。
            conn.execute(text("DROP TABLE learning_review_exposures"))
            conn.execute(text("DROP TABLE learning_receipts"))
            conn.execute(text("ALTER TABLE operation_records DROP COLUMN learning_source"))
            path = Path(__file__).resolve().parents[1] / "alembic/versions/044_learning_receipts.py"
            spec = importlib.util.spec_from_file_location("receipt_migration", path)
            migration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(migration)
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                assert conn.execute(text("SELECT learning_source FROM operation_records WHERE id=910")).scalar() is None
                for model in (LearningReceipt, LearningReviewExposure, OperationRecord):
                    actual = {c["name"]: c["nullable"] for c in inspect(conn).get_columns(model.__tablename__)}
                    assert actual == {c.name: c.nullable for c in model.__table__.columns}
                migration.downgrade()
                assert conn.execute(text("SELECT count(*) FROM operation_records WHERE id=910")).scalar() == 1
                migration.upgrade()
        async with self.engine.begin() as conn:
            await conn.run_sync(check)

    @unittest.skipUnless(PG_URL, "真实行锁并发验收仅在隔离 PostgreSQL 运行")
    async def test_concurrent_requests_save_and_apply_once(self):
        key = str(uuid4())
        results = await asyncio.gather(*(self.post("/practice/submit", self.practice(), key) for _ in range(3)))
        self.assertEqual(len({row["do_id"] for row in results}), 1)
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(ExerciseRecord)), 1)
            self.assertEqual(await db.scalar(select(func.count()).select_from(ReviewItem)), 1)
            mastery = await db.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
            self.assertEqual(mastery.answered_count, 1)
