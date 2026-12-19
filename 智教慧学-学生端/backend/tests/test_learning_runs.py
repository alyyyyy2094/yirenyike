"""真实内存 SQL 验证资源、任务与原学习账本；规划/图服务为明确替身。"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch
from fastapi import HTTPException
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session

from app.models import Student, Course, KgGraph, Question, ExerciseRecord, StudentKnowledgeMastery, StudentCourseMastery
from app.models.consolidation import ReviewItem, UserPreference
from app.models.daily import DailyProfile
from app.models.learning_receipt import LearningReviewExposure
from app.models.learning_process_event import LearningProcessEvent
from app.models.ability_mastery import StudentAbilityMastery
from app.models.learning_run import (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis, LearningCatalog, LearningResource, LearnerCourseState, LearningRun,
                                     LearningActivity, LearningExposure, LearningAttempt, LearningCommand, LearningTopic,
                                     LearningWorkspaceContext, LearningReflection, LearningStrategyAttempt,
                                     LearningMemoryNode, LearningWeaknessContest)
from app.schemas.learning_run import CreateRun, ControlRun, RunCommand, SubmitAttempt
from app.schemas.learning_review_out import ActivityReviewRead
from app.schemas.learning_run_out import LearningAttemptResult, LearningRunRead
from app.services.learning_catalog import install_catalog, reviewed_pack, resource_version
from app.services.learning_run_service import LearningRunService

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agents/learning_agent"))
from learning_agent.llm_planning import ModelPlanningInput
from learning_agent.planner import PlanningAgent
from learning_agent.service import ServiceContext


class ModelStub:
    def __init__(self):
        self.calls = []

    async def plan(self, payload):
        self.calls.append(payload)
        from learning_agent.generic_planning import GenericModelInput, GenericContext, GenericDraft, GenericProposal, validate_draft
        request = GenericModelInput.model_validate(payload["model_input"])
        context = GenericContext.model_validate(payload["context"])
        activities, used = [], set()
        modes = request.policy.prefix_modes + ["independent_check"] * request.policy.required_distinct_new_variants
        for mode in modes:
            candidate = next((c for c in request.planning_input.candidates if mode in c.allowed_modes and c.candidate_id not in used and (mode != "independent_check" or c.novelty == "unseen")), None)
            if candidate is None:
                break
            used.add(candidate.candidate_id)
            activities.append(dict(suggestion_id=str(uuid4()), candidate_id=candidate.candidate_id, resource_version=candidate.resource_version, mode=mode))
        draft = GenericDraft(status="proposed" if len(activities) == len(modes) else "needs_resources",
            goal_summary="合成模型替身", scope=request.planning_input.goal.scope,
            activities=activities if len(activities) == len(modes) else [], reasons=[] if len(activities) == len(modes) else ["缺少新题"],
            evidence_ids=[f.id for f in request.facts], strategy="follow_topic_policy")
        validate_draft(request, context, draft)
        proposal = GenericProposal(**draft.model_dump(), model="test-stub", decision_id=str(uuid4()), trace_id=context.trace_id,
            based_on={k:getattr(context,k) for k in context.__class__.__bases__[0].model_fields},
            completion_policy=request.policy, facts_digest=request.facts_digest, usage={"model_requests":1,"tool_calls":0}).model_dump(mode="json")
        return dict(success=True, proposal=proposal, error=None, call_record=dict(
            based_on=proposal["based_on"], usage={"model_requests": 1, "tool_calls": 0}))


class LearningRunTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models = (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis, Student, Course, KgGraph, Question, ExerciseRecord, UserPreference, StudentKnowledgeMastery,
                  StudentCourseMastery, ReviewItem, DailyProfile, LearningCatalog,
                  LearningResource, LearnerCourseState, LearningRun, LearningActivity, LearningExposure, LearningAttempt,
                  LearningCommand, LearningTopic, LearningReviewExposure, LearningWorkspaceContext,
                  LearningReflection, LearningStrategyAttempt, LearningMemoryNode,
                  LearningWeaknessContest, LearningProcessEvent, StudentAbilityMastery)
        for model in models:
            model.__table__.create(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.add_all([Student(stu_id=101, stu_name="合成甲"), Student(stu_id=102, stu_name="合成乙"),
            Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            KgGraph(id=20, graph_name="fixture:graph", original_filename="fixture.txt", status="completed", is_public=True)])
        self.session.commit()
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute), scalars=AsyncMock(side_effect=self.session.scalars),
            scalar=AsyncMock(side_effect=self.session.scalar), get=AsyncMock(side_effect=self.session.get),
            add=self.session.add, delete=AsyncMock(side_effect=self.session.delete), flush=AsyncMock(side_effect=self.session.flush),
            commit=AsyncMock(side_effect=self.session.commit), rollback=AsyncMock(side_effect=self.session.rollback), refresh=AsyncMock(side_effect=self.session.refresh))
        self.graph_data = {"nodes": [{"id": "n", "name": "中序遍历", "uid": "fixture:node"}], "edges": []}
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data", new=AsyncMock(return_value=self.graph_data))
        graph.start()
        self.addCleanup(graph.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)
        # 旧闭环回归固定原策略；新任务默认值与冻结兼容由阶段C专项覆盖。
        from app.services.learning_agent_budget import LEGACY_POLICY
        self.policy_patch = patch('app.services.learning_agent_budget.new_policy', return_value=dict(LEGACY_POLICY))
        self.policy_patch.start()
        self.addCleanup(self.policy_patch.stop)
        self.model = ModelStub()
        self.service = LearningRunService(self.model)

    async def asyncSetUp(self):
        await install_catalog(self.db, 10, "fixture:node")

    def key(self):
        return str(uuid4())

    def body(self, run):
        return RunCommand(request_id=self.key(), expected_version=run["version"])

    async def create(self, student=101, **changes):
        return await self.service.create(self.db, student, CreateRun(**dict(request_id=self.key(), course_id=10,
            goal="独立完成中序遍历", scope="binary_tree.inorder", scope_confirmed=True, minutes=20, **changes)))

    async def active(self, student=101):
        run = await self.create(student)
        self.assertEqual(run["status"], "awaiting_confirmation", run)
        return await self.service.control(self.db, student, run["id"], ControlRun(**self.body(run).model_dump(),
            action="confirm", decision_id=run["proposal"]["decision_id"]))

    async def current(self, run, student=101):
        return await self.service.enter(self.db, student, run["current_activity_id"], self.body(run))

    async def finish_current(self, run, *, student=101, wrong=False, help_used=False):
        entered = await self.current(run, student)
        run = entered["run"]
        activity = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        if activity["mode"] == "learn":
            return await self.service.acknowledge(self.db, student, activity["id"], self.body(run))
        attempt = activity["attempt"]
        if help_used:
            run = (await self.service.help(self.db, student, attempt["id"], self.body(run)))["run"]
        persisted = self.session.get(LearningAttempt, attempt["id"])
        resource = self.session.get(LearningResource, persisted.resource_id)
        answer = resource.content["question_answer"]
        if wrong:
            answer = next(c for c in "ABCD" if c != answer)
        result = await self.service.submit(self.db, student, attempt["id"], SubmitAttempt(**self.body(run).model_dump(), answer=answer))
        return result["run"]

    async def test_failed_model_is_audited_and_new_manual_requests_are_not_count_limited(self):
        self.model.plan = AsyncMock(side_effect=HTTPException(503, "隔离故障"))
        run = await self.create()
        self.assertEqual(run["status"], "blocked")
        for _ in range(3):
            run = await self.service.control(self.db, 101, run["id"], ControlRun(**self.body(run).model_dump(), action="replan"))
        self.assertEqual(run["planning_requests"], 4)
        run = await self.service.control(self.db, 101, run["id"], ControlRun(**self.body(run).model_dump(), action="replan"))
        self.assertEqual(self.model.plan.await_count, 5)
        self.assertTrue(run["agent_budget"]["unlimited"])
        self.assertIsNone(run["agent_budget"]["remaining"])

    async def test_resource_exhaustion_keeps_verification_requirement(self):
        run = await self.active()
        run = await self.finish_current(await self.finish_current(run))
        for _ in range(10):
            run = await self.finish_current(run, wrong=True)
        self.assertEqual((run["status"], run["phase"], run["independent_passed"]), ("blocked", "needs_resources", 0))
        self.assertTrue(run["gaps"])

    async def test_another_session_recovers_before_original_session_without_double_count(self):
        run = await self.finish_current(await self.active())
        entered = await self.current(run)
        run = entered["run"]
        attempt_id = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])["attempt"]["id"]
        attempt = self.session.get(LearningAttempt, attempt_id)
        answer = self.session.get(LearningResource, attempt.resource_id).content["question_answer"]
        with patch.object(self.service, "recover", new=AsyncMock()):
            await self.service.submit(self.db, 101, attempt_id, SubmitAttempt(**self.body(run).model_dump(), answer=answer))
        self.assertEqual(attempt.status, "graded")
        other = Session(self.engine, expire_on_commit=False)
        self.addCleanup(other.close)
        other_db = SimpleNamespace(add=other.add, **{name: AsyncMock(side_effect=getattr(other, name)) for name in
            ("execute", "scalars", "scalar", "get", "delete", "flush", "commit", "rollback", "refresh")})
        await LearningRunService(self.model).recover(other_db, 101, attempt_id)
        self.assertEqual(other.get(LearningAttempt, attempt_id).status, "synced")
        await self.service.recover(self.db, 101, attempt_id)
        mastery = self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历"), populate_existing=True)
        self.assertEqual(mastery.answered_count, 1)

    async def test_happy_path_reuses_actual_grading_mastery_review_and_task_state(self):
        run = await self.active()
        for _ in range(4):
            run = await self.finish_current(run)
        self.assertEqual((run["status"], run["independent_passed"]), ("completed", 2))
        mastery = self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历"))
        self.assertEqual((mastery.answered_count, mastery.correct_count), (3, 3))
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), 3)
        # 三道原题复习项，加一张次日中序独立复测卡。
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ReviewItem)), 4)
        # 独立验证（learning_two_evidence）写入 transfer 能力证据
        transfer_rows = self.session.execute(select(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == 101,
            StudentAbilityMastery.dimension == "transfer",
        )).scalars().all()
        self.assertTrue(transfer_rows)
        self.assertTrue(all(row.independent_count >= 1 for row in transfer_rows))
        self.assertTrue(all(a["attempt"]["status"] == "synced" for a in run["activities"] if a["attempt"]))
        self.assertEqual(len(self.model.calls), 1)
        restored = await LearningRunService(self.model).read(self.db, 101, run["id"])
        self.assertEqual(restored["status"], "completed")
        self.assertEqual(len(self.model.calls), 1)
        # 读端点响应模型必须覆盖真实完整投影，避免 response_model 静默丢字段。
        LearningRunRead.model_validate(restored)
        attempt_id = next(a["attempt"]["id"] for a in restored["activities"] if a["attempt"])
        LearningAttemptResult.model_validate(
            await LearningRunService(self.model).attempt_result(self.db, 101, attempt_id))
        service = LearningRunService(self.model)
        for activity in (
            next(a for a in restored["activities"] if a["mode"] == "learn"),
            next(a for a in restored["activities"] if a["mode"] == "independent_check" and a["attempt"]),
        ):
            ActivityReviewRead.model_validate(
                await service.review_activity(self.db, 101, activity["id"]))

    async def test_no_resource_body_or_answer_before_enter_and_no_answer_at_enter(self):
        run = await self.active()
        dumped = json.dumps(run)
        self.assertNotIn("question_answer", dumped)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningExposure)), 0)
        run = await self.finish_current(run)
        entered = await self.current(run)
        self.assertNotIn("question_answer", json.dumps(entered))
        self.assertNotIn("question_explanation", json.dumps(entered))
        self.assertNotIn("hint", entered["content"])
        self.assertEqual(self.session.scalar(select(func.count()).select_from(Question)), 0)

    async def test_helped_verification_replaced_then_two_fresh_trees_required(self):
        run = await self.active()
        run = await self.finish_current(await self.finish_current(run))
        run = await self.finish_current(run, help_used=True)
        self.assertEqual(run["independent_passed"], 0)
        self.assertEqual(sum(a["status"] == "replaced" for a in run["activities"]), 1)
        run = await self.finish_current(await self.finish_current(run))
        self.assertEqual((run["status"], run["independent_passed"]), ("completed", 2))
        self.assertEqual(self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历")).answered_count, 4)

    async def test_wrong_verification_does_not_complete(self):
        run = await self.active()
        run = await self.finish_current(await self.finish_current(run))
        run = await self.finish_current(run, wrong=True)
        self.assertEqual(run["independent_passed"], 0)
        self.assertEqual(run["status"], "active")

    async def test_replace_unanswered_assisted_check_without_grading_and_replay(self):
        run = await self.finish_current(await self.finish_current(await self.active()))
        run = (await self.current(run))["run"]
        activity = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        attempt_id = activity["attempt"]["id"]
        with self.assertRaises(HTTPException) as untouched:
            await self.service.replace_assisted_check(self.db, 101, attempt_id, self.body(run))
        self.assertEqual(untouched.exception.status_code, 409)
        run = (await self.service.help(self.db, 101, attempt_id, self.body(run)))["run"]
        count = self.session.scalar(select(func.count()).select_from(ExerciseRecord))
        command = self.body(run)
        with self.assertRaises(HTTPException) as other_owner:
            await self.service.replace_assisted_check(self.db, 102, attempt_id, command)
        self.assertEqual(other_owner.exception.status_code, 404)
        replaced = await self.service.replace_assisted_check(self.db, 101, attempt_id, command)
        replay = await self.service.replace_assisted_check(self.db, 101, attempt_id, command)
        self.assertEqual(replaced, replay)
        self.assertNotEqual(replaced["current_activity_id"], activity["id"])
        self.assertEqual(replaced["independent_passed"], 0)
        receipt = next(a["attempt"] for a in replaced["activities"] if a["id"] == activity["id"])
        self.assertEqual((receipt["status"], receipt["assisted"], receipt["answer_saved"]), ("replaced", True, False))
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), count)
        result = await self.finish_current(await self.finish_current(replaced))
        self.assertEqual((result["status"], result["independent_passed"]), ("completed", 2))

    async def test_submit_response_loss_replays_saved_receipt_without_duplicate_effect(self):
        run = await self.finish_current(await self.active())
        entered = await self.current(run)
        run = entered["run"]
        activity = next(a for a in run["activities"] if a["id"] == run["current_activity_id"])
        attempt = self.session.get(LearningAttempt, activity["attempt"]["id"])
        resource = self.session.get(LearningResource, attempt.resource_id)
        body = SubmitAttempt(**self.body(run).model_dump(), answer=resource.content["question_answer"])
        first = await self.service.submit(self.db, 101, attempt.id, body)
        second = await self.service.submit(self.db, 101, attempt.id, body)
        self.assertEqual(first["receipt"], second["receipt"])
        self.assertEqual(self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历")).answered_count, 1)
        with self.assertRaises(HTTPException) as caught:
            await self.service.submit(self.db, 101, attempt.id, body.model_copy(update={"answer": "D" if body.answer != "D" else "C"}))
        self.assertEqual(caught.exception.status_code, 409)

    async def test_effect_failure_preserves_answer_and_recovery_is_atomic_once(self):
        run = await self.finish_current(await self.active())
        with patch("app.services.learning_run_service.ReviewService.enqueue", new=AsyncMock(side_effect=RuntimeError("test failure"))):
            run = await self.finish_current(run)
        attempt = (self.session.execute(select(LearningAttempt).where(LearningAttempt.status == "graded"))).scalars().one()
        attempt_id = attempt.id
        self.assertIsNotNone(attempt.exercise_record_id)
        self.assertIsNone(self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历")))
        self.assertEqual(attempt.effects["mastery"], "pending")
        await self.service.recover(self.db, 101, attempt_id)
        await self.service.recover(self.db, 101, attempt_id)
        self.assertEqual(self.session.get(LearningAttempt, attempt_id).status, "synced")
        self.assertEqual(self.session.get(StudentKnowledgeMastery, (101, 10, "中序遍历")).answered_count, 1)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ReviewItem)), 1)

    async def test_cross_student_run_and_attempt_reads_denied(self):
        run = await self.finish_current(await self.active())
        entered = await self.current(run)
        attempt_id = next(a["attempt"]["id"] for a in entered["run"]["activities"] if a["attempt"])
        for call in (self.service.read(self.db, 102, run["id"]), self.service.attempt_result(self.db, 102, attempt_id)):
            with self.assertRaises(HTTPException) as caught:
                await call
            self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(await self.service.list_runs(self.db, 102), [])

    async def test_summary_list_is_lightweight_and_paginated(self):
        run = await self.active()
        page = await self.service.list_runs(self.db, 101, summary=True, limit=1, offset=0)
        self.assertEqual(len(page), 1)
        self.assertEqual(page[0]["id"], run["id"])
        self.assertEqual(page[0]["activities"], [])
        self.assertEqual(page[0]["tutorings"], [])
        self.assertEqual(page[0]["independent_passed"], 0)
        self.assertIn("completion_policy", page[0])
        LearningRunRead.model_validate(page[0])
        self.assertEqual(await self.service.list_runs(self.db, 101, summary=True, limit=1, offset=1), [])
        resumable = await self.service.list_runs(self.db, 101, resumable=True, limit=1)
        self.assertEqual(resumable[0]["id"], run["id"])
        self.assertEqual(resumable[0]["activities"], [])
        self.assertEqual(resumable[0]["next_activity_mode"], run["activities"][0]["mode"])
        LearningRunRead.model_validate(resumable[0])
        self.assertEqual(await self.service.list_runs(self.db, 102, resumable=True, limit=1), [])

    async def test_delete_run_requires_ended_and_removes_dependents(self):
        run = await self.active()
        with self.assertRaises(HTTPException) as caught:
            await self.service.delete_run(self.db, 101, run["id"])
        self.assertEqual(caught.exception.status_code, 409)

        run = await self.finish_current(run)
        run = await self.service.control(self.db, 101, run["id"], ControlRun(
            **self.body(run).model_dump(), action="end"))
        activity_ids = [row.id for row in self.session.query(LearningActivity).filter(
            LearningActivity.run_id == run["id"]).all()]
        run_row = self.session.get(LearningRun, run["id"])
        self.session.add_all([
            LearningReflection(stu_id=101, course_id=10, run_id=run["id"], phase="after",
                               response="本次任务反思", feedback={}),
            LearningReflection(stu_id=101, course_id=10, run_id=None, phase="after",
                               response="课程级历史反思", feedback={}),
            LearningStrategyAttempt(stu_id=101, course_id=10, run_id=run["id"], strategy="contrast"),
            LearningStrategyAttempt(stu_id=101, course_id=10, run_id=None, strategy="legacy"),
            LearningMemoryNode(id="memory-1", stu_id=101, course_id=10, node_type="fact",
                               claim="课程级记忆节点"),
            LearningWeaknessContest(stu_id=101, course_id=10, weakness_id="weak-1"),
            LearningProcessEvent(stu_id=101, source_type="runtime", source_id=run["id"],
                                 event_type="question_opened", client_event_id="run-evt-1",
                                 occurred_at=__import__("datetime").datetime(2026, 12, 18, 2, 0, 0)),
            LearningProcessEvent(stu_id=101, source_type="practice", source_id="other-run",
                                 event_type="hint_viewed", client_event_id="other-evt",
                                 occurred_at=__import__("datetime").datetime(2026, 12, 18, 2, 0, 0)),
            LearningProcessEvent(stu_id=102, source_type="runtime", source_id=run["id"],
                                 event_type="question_opened", client_event_id="other-stu-evt",
                                 occurred_at=__import__("datetime").datetime(2026, 12, 18, 2, 0, 0)),
            StudentAbilityMastery(stu_id=101, course_id=10, kg_id=20,
                                  kg_node_uid=run_row.node_uid, kg_node_name=run_row.node_name,
                                  dimension="operate", status="just_learned",
                                  evidence_count=1, independent_count=1),
            StudentAbilityMastery(stu_id=101, course_id=10, kg_id=20,
                                  kg_node_uid="other-node-uid", kg_node_name="别的节点",
                                  dimension="operate", status="just_learned",
                                  evidence_count=1, independent_count=1),
            StudentAbilityMastery(stu_id=102, course_id=10, kg_id=20,
                                  kg_node_uid=run_row.node_uid, kg_node_name=run_row.node_name,
                                  dimension="operate", status="just_learned",
                                  evidence_count=1, independent_count=1),
        ])
        self.session.commit()

        result = await self.service.delete_run(self.db, 101, run["id"])
        self.assertTrue(result["deleted"])
        self.assertIsNone(self.session.get(LearningRun, run["id"]))
        for model in (LearningActivity, LearningAttempt, LearningTutoring,
                      LearningDiagnosis, LearningAgentCall, LearningAgentDecision, LearningCommand):
            count = self.session.execute(select(func.count()).select_from(model).where(
                model.run_id == run["id"])).scalar_one()
            self.assertEqual(count, 0, model.__name__)
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningReflection).where(
            LearningReflection.run_id == run["id"])).scalar_one(), 0)
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningStrategyAttempt).where(
            LearningStrategyAttempt.run_id == run["id"])).scalar_one(), 0)
        # 课程级记忆、弱点异议和无法归到任务的历史记录不随单次任务删除。
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningReflection).where(
            LearningReflection.run_id.is_(None))).scalar_one(), 1)
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningStrategyAttempt).where(
            LearningStrategyAttempt.run_id.is_(None))).scalar_one(), 1)
        # 过程事件按同一任务与账号删除；其他任务/其他账号事件保留。
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningProcessEvent).where(
            LearningProcessEvent.source_id == run["id"], LearningProcessEvent.stu_id == 101)).scalar_one(), 0)
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningProcessEvent).where(
            LearningProcessEvent.source_id == "other-run")).scalar_one(), 1)
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningProcessEvent).where(
            LearningProcessEvent.stu_id == 102)).scalar_one(), 1)
        # 能力状态按同课程/同节点删除，其他节点与其他账号保留。
        self.assertEqual(self.session.execute(select(func.count()).select_from(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == 101, StudentAbilityMastery.kg_node_uid == run_row.node_uid)).scalar_one(), 0)
        self.assertEqual(self.session.execute(select(func.count()).select_from(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == 101, StudentAbilityMastery.kg_node_uid == "other-node-uid")).scalar_one(), 1)
        self.assertEqual(self.session.execute(select(func.count()).select_from(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == 102)).scalar_one(), 1)
        self.assertIsNotNone(self.session.get(LearningMemoryNode, "memory-1"))
        self.assertEqual(self.session.execute(select(func.count()).select_from(LearningWeaknessContest).where(
            LearningWeaknessContest.weakness_id == "weak-1")).scalar_one(), 1)
        if activity_ids:
            exposures = self.session.execute(select(func.count()).select_from(LearningExposure).where(
                LearningExposure.activity_id.in_(activity_ids))).scalar_one()
            self.assertEqual(exposures, 0)
        with self.assertRaises(HTTPException) as missing:
            await self.service.delete_run(self.db, 101, run["id"])
        self.assertEqual(missing.exception.status_code, 404)

    async def test_stale_version_and_pause_resume_end(self):
        run = await self.active()
        stale = self.body(run)
        paused = await self.service.control(self.db, 101, run["id"], ControlRun(**stale.model_dump(), action="pause"))
        with self.assertRaises(HTTPException) as caught:
            await self.service.enter(self.db, 101, run["current_activity_id"], RunCommand(request_id=self.key(), expected_version=stale.expected_version))
        self.assertEqual(caught.exception.status_code, 409)
        resumed = await self.service.control(self.db, 101, run["id"], ControlRun(**self.body(paused).model_dump(), action="resume"))
        ended = await self.service.control(self.db, 101, run["id"], ControlRun(**self.body(resumed).model_dump(), action="end"))
        self.assertEqual(await self.service.list_runs(self.db, 101, resumable=True, limit=1), [])
        self.assertEqual(ended["status"], "ended")
        self.assertEqual(ended["independent_passed"], 0)

    async def test_create_retry_does_not_call_model_twice_and_changed_payload_denied(self):
        body = CreateRun(request_id=self.key(), course_id=10, goal="中序遍历", scope="binary_tree.inorder", scope_confirmed=True)
        first = await self.service.create(self.db, 101, body)
        second = await self.service.create(self.db, 101, body)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.model.calls), 1)
        with self.assertRaises(HTTPException):
            await self.service.create(self.db, 101, body.model_copy(update={"goal": "修改后的目标"}))

    async def test_source_content_or_review_change_blocks_adoption(self):
        for field, value in (("reviewed", False), ("title", "未审核修改")):
            run = await self.create()
            resource = self.session.execute(select(LearningResource)).scalars().first()
            old = getattr(resource, field)
            setattr(resource, field, value)
            self.session.commit()
            with self.assertRaises(HTTPException) as caught:
                await self.service.control(self.db, 101, run["id"], ControlRun(**self.body(run).model_dump(), action="confirm", decision_id=run["proposal"]["decision_id"]))
            self.assertEqual(caught.exception.status_code, 409)
            setattr(resource, field, old)
            self.session.commit()

    async def test_catalog_install_is_idempotent_and_versions_hash_actual_content(self):
        before = self.session.get(LearningCatalog, 10).revision
        result = await install_catalog(self.db, 10, "fixture:node")
        self.assertEqual(result["changed"], 0)
        self.assertEqual(result["catalog_version"], before)
        self.assertEqual(len(reviewed_pack()), 13)
        for resource in self.session.execute(select(LearningResource)).scalars():
            self.assertEqual(resource.version, resource_version(resource))

    async def test_graph_identity_or_private_course_denies_start(self):
        self.graph_data["nodes"][0]["uid"] = "changed"
        with self.assertRaises(HTTPException):
            await self.create()
        self.graph_data["nodes"][0]["uid"] = "fixture:node"
        course = self.session.get(Course, 10)
        course.owner_id, course.is_public = 101, False
        self.session.commit()
        with self.assertRaises(HTTPException) as caught:
            await self.create(102)
        self.assertEqual(caught.exception.status_code, 404)
        await self.create()
        self.assertTrue(all(c["owner_id"] == "101" for c in self.model.calls[-1]["model_input"]["planning_input"]["candidates"]))
