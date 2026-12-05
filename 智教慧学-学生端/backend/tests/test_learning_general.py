"""Phase 2 通用任务：确定性安排、确认、阅读完成与 learned 完成语义。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Student, Course, KgGraph, Question, ExerciseRecord, StudentKnowledgeMastery, StudentCourseMastery
from app.models.consolidation import ReviewItem, UserPreference
from app.models.daily import DailyProfile
from app.models.learning_receipt import LearningReviewExposure
from app.models.learning_run import (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis,
                                     LearningCatalog, LearningResource, LearnerCourseState, LearningGoalContract,
                                     LearningRun, LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
                                     LearningTopic)
from app.schemas.learning_review_out import AttemptExplanationRead
from app.schemas.learning_run import CreateRun, ControlRun, RunCommand
from app.schemas.learning_target import TargetCandidate, TargetReadiness, TargetResolution
from app.services.learning_capabilities import capability_for_id
from app.services.learning_catalog import resource_version
from app.services.learning_general_resources import GeneralPlan, build_general_proposal, general_policy
from app.services.learning_run_service import LearningRunService

NODE_UID = "fixture:node"


def _resolution():
    return TargetResolution(
        status="resolved",
        message="",
        candidates=[TargetCandidate(
            capability_id="queue.circular_counter",
            capability_version="v1",
            node_uid=NODE_UID,
            node_name="中序遍历",
            node_type="Algorithm",
            section_uid="fixture:section",
            section_name="5.3 二叉树的遍历",
            action="推演",
            method="计数器方案",
            readiness=TargetReadiness(
                can_study=True, can_practice=False, can_verify=False,
                textbook_chunks=1, textbook_total=1,
                bank_questions=0, bank_total=0,
                practice_questions=0, practice_total=0,
            ),
        )],
    )


class GeneralPolicyTests(unittest.TestCase):
    def test_policy_prefix_modes_match_multiple_reading_and_practice(self):
        capability = capability_for_id("queue.circular_counter")
        policy = general_policy(
            capability, True, True, reading_count=3, practice_count=5,
        )
        self.assertEqual(policy["prefix_modes"], ["learn"] * 3 + ["practice"] * 5)
        self.assertEqual(policy["required_distinct_new_variants"], 2)

    def test_policy_without_practice_only_keeps_reading_modes(self):
        capability = capability_for_id("queue.circular_counter")
        policy = general_policy(capability, False, False, reading_count=2)
        self.assertEqual(policy["prefix_modes"], ["learn", "learn"])


class GeneralTaskTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        models = (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis, Student, Course, KgGraph,
                  Question, ExerciseRecord, UserPreference, StudentKnowledgeMastery, StudentCourseMastery, ReviewItem,
                  DailyProfile, LearningCatalog, LearningResource, LearnerCourseState,
                  LearningGoalContract, LearningRun, LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
                  LearningTopic, LearningReviewExposure)
        for model in models:
            model.__table__.create(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.session.add_all([
            Student(stu_id=101, stu_name="合成甲"),
            Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            KgGraph(id=20, graph_name="fixture:graph", original_filename="fixture.txt", status="completed", is_public=True),
            LearningCatalog(course_id=10, kg_id=20, node_name="中序遍历", node_uid=NODE_UID, revision=1),
        ])
        self.session.commit()
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            scalars=AsyncMock(side_effect=self.session.scalars),
            scalar=AsyncMock(side_effect=self.session.scalar),
            get=AsyncMock(side_effect=self.session.get),
            add=self.session.add,
            delete=AsyncMock(side_effect=self.session.delete),
            flush=AsyncMock(side_effect=self.session.flush),
            commit=AsyncMock(side_effect=self.session.commit),
            rollback=AsyncMock(side_effect=self.session.rollback),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )
        self.service = LearningRunService()
        graph = patch(
            "app.services.mastery_service.MasteryService._fetch_graph_data",
            new=AsyncMock(return_value={"nodes": [{"id": "n", "name": "中序遍历", "uid": NODE_UID}], "edges": []}),
        )
        graph.start()
        self.addCleanup(graph.stop)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.session.close)

    def _body(self):
        return CreateRun(
            request_id=str(uuid4()), course_id=10, goal="用计数器方案推演循环队列的入队出队",
            scope=f"node:{NODE_UID}", scope_confirmed=True, minutes=20,
        )

    async def _fake_prepare(self, db, course, student, candidate, goal, minutes, request_seed=""):
        material = LearningResource(
            id="fixture:material", course_id=course.course_id,
            code="general:queue.circular_counter:textbook:1",
            title="测试教材", kind="material", scope=f"node:{candidate.node_uid}",
            version="", content={"body": "计数器方案：入队 count+1，出队 count-1。"},
            modes=["learn"], tree_shape_id=None, difficulty=None, estimated_minutes=4,
            reviewed=True, review_source="test",
        )
        material.version = resource_version(material)
        db.add(material)
        await db.flush()
        capability = capability_for_id(candidate.capability_id)
        policy = general_policy(capability, False)
        proposal = build_general_proposal([material], goal, f"node:{candidate.node_uid}", policy)
        planning_input = {
            "model_input": {"schema_version": "learning-general.v0.1"},
            "context": {"trace_id": str(uuid4()), "completion_policy": policy,
                        "budget": {"model_requests": 0, "tool_calls": 0}},
            "goal": {"text": goal, "scope": f"node:{candidate.node_uid}",
                     "scope_confirmed": True, "time_budget_minutes": minutes},
            "target": {"section_uid": candidate.section_uid},
        }
        return GeneralPlan(resources=[material], policy=policy, proposal=proposal, planning_input=planning_input)

    async def test_general_create_confirm_read_and_learned(self):
        with patch("app.services.learning_target_service.LearningTargetService.resolve_course",
                   new=AsyncMock(return_value=_resolution())), \
             patch("app.services.learning_run.run_create.prepare_general", new=self._fake_prepare), \
             patch("app.services.learning_target_service.LearningTargetService.verify_node",
                   new=AsyncMock(return_value={"uid": NODE_UID, "name": "中序遍历"})):
            run = await self.service.create(self.db, 101, self._body())
            self.assertEqual(run["status"], "awaiting_confirmation")
            self.assertEqual(run["phase"], "ready")
            self.assertEqual(run["section_uid"], "fixture:section")
            self.assertNotEqual(run["scope"], f"node:{run['section_uid']}")
            self.assertEqual([a["mode"] for a in run["proposal"]["activities"]], ["learn"])

            confirm = ControlRun(
                request_id=str(uuid4()), expected_version=run["version"],
                action="confirm", decision_id=run["proposal"]["decision_id"],
            )
            run = await self.service.control(self.db, 101, run["id"], confirm)
            self.assertEqual(run["status"], "active")
            self.assertEqual(len(run["activities"]), 1)

            activity_id = run["activities"][0]["id"]
            entered = await self.service.enter(self.db, 101, activity_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]
            ))
            self.assertIn("计数器方案", entered["content"]["body"])
            run = await self.service.acknowledge(self.db, 101, activity_id, RunCommand(
                request_id=str(uuid4()), expected_version=entered["run"]["version"]
            ))
            self.assertEqual(run["status"], "completed")
            self.assertEqual(run["phase"], "learned")
            self.assertEqual(run["independent_passed"], 0)

    async def _fake_prepare_practice(self, db, course, student, candidate, goal, minutes, request_seed=""):
        material = LearningResource(
            id="fixture:material", course_id=course.course_id,
            code="general:queue.circular_counter:textbook:1",
            title="测试教材", kind="material", scope=f"node:{candidate.node_uid}",
            version="", content={"body": "计数器方案：入队 count+1，出队 count-1。"},
            modes=["learn"], tree_shape_id=None, difficulty=None, estimated_minutes=4,
            reviewed=True, review_source="test",
        )
        question = LearningResource(
            id="fixture:question", course_id=course.course_id,
            code="general:queue.circular_counter:bank:1",
            title="计数器练习", kind="question", scope=f"node:{candidate.node_uid}",
            version="", content={
                "question_description": "计数器方案中，入队后 count 如何变化？",
                "question_options": {"A": "加 1", "B": "减 1", "C": "不变", "D": "清零"},
                "question_answer": "A", "question_type": "single_choice",
                "question_explanation": "计数器方案入队 count 加 1。", "hint": "看 count 的定义。",
            },
            modes=["practice"], tree_shape_id=None, difficulty=2, estimated_minutes=3,
            reviewed=True, review_source="test",
        )
        for row in (material, question):
            row.version = resource_version(row)
            db.add(row)
        await db.flush()
        capability = capability_for_id(candidate.capability_id)
        policy = general_policy(capability, True)
        proposal = build_general_proposal([material, question], goal, f"node:{candidate.node_uid}", policy)
        planning_input = {
            "model_input": {"schema_version": "learning-general.v0.1"},
            "context": {"trace_id": str(uuid4()), "completion_policy": policy,
                        "budget": {"model_requests": 0, "tool_calls": 0}},
            "goal": {"text": goal, "scope": f"node:{candidate.node_uid}",
                     "scope_confirmed": True, "time_budget_minutes": minutes},
        }
        return GeneralPlan(resources=[material, question], policy=policy, proposal=proposal, planning_input=planning_input)

    async def test_general_practice_submit_reaches_learned_not_verified(self):
        with patch("app.services.learning_target_service.LearningTargetService.resolve_course",
                   new=AsyncMock(return_value=_resolution())), \
             patch("app.services.learning_run.run_create.prepare_general", new=self._fake_prepare_practice), \
             patch("app.services.learning_target_service.LearningTargetService.verify_node",
                   new=AsyncMock(return_value={"uid": NODE_UID, "name": "中序遍历"})):
            run = await self.service.create(self.db, 101, self._body())
            confirm = ControlRun(
                request_id=str(uuid4()), expected_version=run["version"],
                action="confirm", decision_id=run["proposal"]["decision_id"],
            )
            run = await self.service.control(self.db, 101, run["id"], confirm)
            reading_id = run["activities"][0]["id"]
            run = await self.service.enter(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]))
            run = await self.service.acknowledge(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["run"]["version"]))
            self.assertEqual(run["status"], "active")
            practice_id = run["activities"][1]["id"]
            entered = await self.service.enter(self.db, 101, practice_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]))
            attempt_id = entered["run"]["activities"][1]["attempt"]["id"]
            from app.schemas.learning_run import SubmitAttempt
            result = await self.service.submit(self.db, 101, attempt_id, SubmitAttempt(
                request_id=str(uuid4()), expected_version=entered["run"]["version"], answer="A"))
            self.assertEqual(result["run"]["status"], "completed")
            self.assertEqual(result["run"]["phase"], "learned")
            self.assertEqual(result["receipt"]["correct"], True)

    async def _fake_prepare_verified(self, db, course, student, candidate, goal, minutes, request_seed=""):
        material = LearningResource(
            id="fixture:material", course_id=course.course_id,
            code="general:queue.circular_counter:textbook:1",
            title="测试教材", kind="material", scope=f"node:{candidate.node_uid}",
            version="", content={"body": "计数器方案：入队 count+1，出队 count-1。"},
            modes=["learn"], tree_shape_id=None, difficulty=None, estimated_minutes=4,
            reviewed=True, review_source="test",
        )
        checks = []
        for index in range(4):
            check = LearningResource(
                id=f"fixture:check-{index}", course_id=course.course_id,
                code=f"general:queue.circular_counter:v:{index:016d}",
                title=f"验证 {index}", kind="question", scope=f"node:{candidate.node_uid}",
                version="", content={
                    "question_description": f"计数器验证 {index}",
                    "question_options": {"A": "正确", "B": "错误1", "C": "错误2", "D": "错误3"},
                    "question_answer": "A", "question_type": "single_choice",
                    "question_explanation": "正确", "hint": "计数器", "variant_id": f"rule:test-{index}",
                }, modes=["independent_check"], tree_shape_id=None, difficulty=2,
                estimated_minutes=3, reviewed=True, review_source="test",
            )
            checks.append(check)
        for row in [material, *checks]:
            row.version = resource_version(row)
            db.add(row)
        await db.flush()
        capability = capability_for_id(candidate.capability_id)
        policy = general_policy(capability, False, True)
        proposal = build_general_proposal([material, checks[0], checks[1]], goal, f"node:{candidate.node_uid}", policy)
        planning_input = {
            "model_input": {"schema_version": "learning-general.v0.1"},
            "context": {"trace_id": str(uuid4()), "completion_policy": policy,
                        "budget": {"model_requests": 0, "tool_calls": 0}},
            "goal": {"text": goal, "scope": f"node:{candidate.node_uid}",
                     "scope_confirmed": True, "time_budget_minutes": minutes},
        }
        return GeneralPlan(resources=[material, *checks], policy=policy, proposal=proposal, planning_input=planning_input)

    async def test_general_two_unassisted_checks_reach_verified(self):
        with patch("app.services.learning_target_service.LearningTargetService.resolve_course",
                   new=AsyncMock(return_value=_resolution())), \
             patch("app.services.learning_run.run_create.prepare_general", new=self._fake_prepare_verified), \
             patch("app.services.learning_target_service.LearningTargetService.verify_node",
                   new=AsyncMock(return_value={"uid": NODE_UID, "name": "中序遍历"})):
            run = await self.service.create(self.db, 101, self._body())
            confirm = ControlRun(
                request_id=str(uuid4()), expected_version=run["version"],
                action="confirm", decision_id=run["proposal"]["decision_id"],
            )
            run = await self.service.control(self.db, 101, run["id"], confirm)
            self.assertEqual([a["mode"] for a in run["activities"]], ["learn", "independent_check", "independent_check"])
            reading_id = run["activities"][0]["id"]
            run = await self.service.enter(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]))
            run = await self.service.acknowledge(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["run"]["version"]))
            self.assertEqual(run["status"], "active")
            for index in (1, 2):
                check_id = run["activities"][index]["id"]
                entered = await self.service.enter(self.db, 101, check_id, RunCommand(
                    request_id=str(uuid4()), expected_version=run["version"]))
                attempt_id = entered["run"]["activities"][index]["attempt"]["id"]
                from app.schemas.learning_run import SubmitAttempt
                result = await self.service.submit(self.db, 101, attempt_id, SubmitAttempt(
                    request_id=str(uuid4()), expected_version=entered["run"]["version"], answer="A"))
                self.assertEqual(result["diagnosis"]["kind"], "rule_variant")
                self.assertEqual(result["diagnosis"]["focus"], "correct")
                explained = await self.service.explain_general(self.db, 101, attempt_id)
                AttemptExplanationRead.model_validate(explained)
                self.assertEqual(explained["explanation"], "正确")
                run = result["run"]
            self.assertEqual(run["status"], "completed")
            self.assertEqual(run["phase"], "verified")
            self.assertEqual(run["independent_passed"], 2)

    async def test_general_wrong_check_is_replaced_not_counted(self):
        with patch("app.services.learning_target_service.LearningTargetService.resolve_course",
                   new=AsyncMock(return_value=_resolution())), \
             patch("app.services.learning_run.run_create.prepare_general", new=self._fake_prepare_verified), \
             patch("app.services.learning_target_service.LearningTargetService.verify_node",
                   new=AsyncMock(return_value={"uid": NODE_UID, "name": "中序遍历"})):
            run = await self.service.create(self.db, 101, self._body())
            confirm = ControlRun(
                request_id=str(uuid4()), expected_version=run["version"],
                action="confirm", decision_id=run["proposal"]["decision_id"],
            )
            run = await self.service.control(self.db, 101, run["id"], confirm)
            reading_id = run["activities"][0]["id"]
            run = await self.service.enter(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]))
            run = await self.service.acknowledge(self.db, 101, reading_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["run"]["version"]))
            check_id = run["activities"][1]["id"]
            entered = await self.service.enter(self.db, 101, check_id, RunCommand(
                request_id=str(uuid4()), expected_version=run["version"]))
            attempt_id = entered["run"]["activities"][1]["attempt"]["id"]
            from app.schemas.learning_run import SubmitAttempt
            result = await self.service.submit(self.db, 101, attempt_id, SubmitAttempt(
                request_id=str(uuid4()), expected_version=entered["run"]["version"], answer="B"))
            self.assertEqual(result["run"]["status"], "active")
            self.assertEqual(result["run"]["independent_passed"], 0)
            self.assertEqual(result["diagnosis"]["focus"], "wrong")
            replaced = [a for a in result["run"]["activities"] if a["id"] == check_id][0]
            self.assertEqual(replaced["status"], "replaced")
            pending = [a for a in result["run"]["activities"] if a["mode"] == "independent_check" and a["status"] == "pending"]
            self.assertEqual(len(pending), 2)

    async def test_general_replan_is_rejected(self):
        with patch("app.services.learning_target_service.LearningTargetService.resolve_course",
                   new=AsyncMock(return_value=_resolution())), \
             patch("app.services.learning_run.run_create.prepare_general", new=self._fake_prepare):
            run = await self.service.create(self.db, 101, self._body())
            replan = ControlRun(
                request_id=str(uuid4()), expected_version=run["version"],
                action="replan", decision_id=None,
            )
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as raised:
                await self.service.control(self.db, 101, run["id"], replan)
            self.assertEqual(raised.exception.status_code, 409)
            self.assertIn("暂不支持重新规划", raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
