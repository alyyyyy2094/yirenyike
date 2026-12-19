"""EP-3 五格能力回归：维度定义、状态机、受助/隔天/换题、降级、UID、跨账号、回填与接口。"""
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.ability_mastery import StudentAbilityMastery
from app.models.consolidation import ReviewGradeLog, ReviewItem, UserPreference
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.models.learning_process_event import LearningProcessEvent
from app.models.operation import OperationQuestion, OperationRecord
from app.models.question import Question
from app.schemas.practice import ExerciseRecordCreate
from app.services.ability_mastery_service import AbilityMasteryService, transition_status
from app.services.learning_ability_dimensions import (
    DIMENSION_IDS, dimensions_for_family, dimensions_for_node, match_key_points,
    key_points_for_node, known_complete_nodes,
)
from app.services.learning_node_diagnostic_rules import rules as node_rules
from app.services.practice_service import PracticeService
from test_review_cards import make_db

NOW = datetime(2026, 12, 18, 8, 0, 0)
FIRST_RULE = next(
    rule for rule in node_rules()
    if {"remember", "understand", "operate"}.issubset(dimensions_for_node(rule.node_uid, rule.node_name))
)
NODE_UID = FIRST_RULE.node_uid
NODE_NAME = FIRST_RULE.node_name
EXPLAIN_RULE = next(
    rule for rule in node_rules()
    if "explain" in dimensions_for_node(rule.node_uid, rule.node_name)
)
EXPLAIN_UID = EXPLAIN_RULE.node_uid
EXPLAIN_NAME = EXPLAIN_RULE.node_name


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (
        StudentAbilityMastery, UserPreference, LearningProcessEvent,
        ExerciseRecord, Question, Course, KgGraph, StudentKnowledgeMastery,
        StudentCourseMastery, ReviewItem, ReviewGradeLog,
        OperationQuestion, OperationRecord,
    ):
        table.__table__.create(engine)
    return engine


class AbilityDimensionTests(unittest.TestCase):
    def test_fixed_dimensions_family_defaults_and_override(self):
        self.assertEqual(DIMENSION_IDS, ("remember", "understand", "operate", "transfer", "explain"))
        self.assertEqual(dimensions_for_family("concept"),
                         ["remember", "understand", "explain", "transfer"])
        self.assertEqual(dimensions_for_family("operation"),
                         ["understand", "operate", "transfer"])
        self.assertEqual(dimensions_for_family("process"),
                         ["understand", "operate", "transfer", "explain"])
        self.assertEqual(dimensions_for_family("pattern"),
                         ["remember", "understand", "operate", "transfer"])
        self.assertEqual(dimensions_for_family(None), ["understand", "operate", "transfer"])
        custom = {
            "family_defaults": {"concept": ["remember", "understand"]},
            "fallback": ["understand", "operate", "transfer"],
            "overrides": {NODE_UID: ["understand"]},
        }
        self.assertEqual(dimensions_for_node(NODE_UID, NODE_NAME, data=custom), ["understand"])
        self.assertEqual(dimensions_for_node("missing-uid", "未知节点", data=custom),
                         ["understand", "operate", "transfer"])
        self.assertEqual(len(known_complete_nodes()), 232)

    def test_key_point_matching_supports_aliases(self):
        result = match_key_points("先记住入队标记，再看队列", ["入队标记", ["队列", "出队"]])
        self.assertTrue(result["all_hit"])
        self.assertEqual(result["hit_count"], 2)
        missing = match_key_points("只写了队列", ["入队标记", "队列"])
        self.assertFalse(missing["all_hit"])
        self.assertEqual(missing["missing"], ["入队标记"])


class AbilityTransitionTests(unittest.TestCase):
    def test_independent_correct_progresses_to_steady_by_day_or_new_shape(self):
        self.assertEqual(transition_status(
            "unseen", outcome="correct", independent=True, last_independent_at=None,
            independent_count=0, occurred_at=NOW), "just_learned")
        # 同一天同一题形再次独立做对：仍刚会
        self.assertEqual(transition_status(
            "just_learned", outcome="correct", independent=True,
            last_independent_at=NOW, independent_count=1, occurred_at=NOW + timedelta(hours=1),
            different_shape=False), "just_learned")
        # 同一天换问题形状/新题：升稳
        self.assertEqual(transition_status(
            "just_learned", outcome="correct", independent=True,
            last_independent_at=NOW, independent_count=1, occurred_at=NOW + timedelta(hours=1),
            different_shape=True), "steady")
        # 隔天（UTC 日期不同）：升稳
        self.assertEqual(transition_status(
            "just_learned", outcome="correct", independent=True,
            last_independent_at=NOW, independent_count=1, occurred_at=NOW + timedelta(days=1),
            different_shape=False), "steady")
        # 已稳保持稳
        self.assertEqual(transition_status(
            "steady", outcome="correct", independent=True, last_independent_at=NOW,
            independent_count=2, occurred_at=NOW), "steady")

    def test_assisted_correct_and_wrong_downgrade(self):
        self.assertEqual(transition_status(
            "steady", outcome="correct", independent=False, last_independent_at=NOW,
            independent_count=3, occurred_at=NOW), "helped")
        self.assertEqual(transition_status(
            "unseen", outcome="wrong", independent=True, last_independent_at=None,
            independent_count=0, occurred_at=NOW), "helped")
        self.assertEqual(transition_status(
            "steady", outcome="wrong", independent=True, last_independent_at=NOW,
            independent_count=2, occurred_at=NOW), "just_learned")
        self.assertEqual(transition_status(
            "just_learned", outcome="wrong", independent=True, last_independent_at=NOW,
            independent_count=1, occurred_at=NOW), "helped")
        self.assertEqual(transition_status(
            "helped", outcome="wrong", independent=True, last_independent_at=None,
            independent_count=0, occurred_at=NOW), "helped")
        # 受助做错不按独立错误降档
        self.assertEqual(transition_status(
            "steady", outcome="wrong", independent=False, last_independent_at=NOW,
            independent_count=2, occurred_at=NOW), "steady")


class AbilityServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = AbilityMasteryService()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_uid_required_preference_and_foundation_switches(self):
        # 缺 UID 不写不猜
        row = await self.svc.record_evidence(
            self.db, 7, 1, None, "栈", "operate", "correct", independent=True)
        self.assertIsNone(row)
        self.assertEqual(self.session.query(StudentAbilityMastery).count(), 0)
        # 本人关闭过程记录：不写
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=False))
        self.session.commit()
        row = await self.svc.record_evidence(
            self.db, 7, 1, "uid-1", "栈", "operate", "correct", independent=True)
        self.assertIsNone(row)
        # 全局开关关闭：不写（即使偏好默认开）
        self.session.add(UserPreference(stu_id=8, process_recording_enabled=True))
        self.session.commit()
        with patch.object(settings, "LEARNING_FOUNDATION_ENABLED", False):
            self.assertIsNone(await self.svc.record_evidence(
                self.db, 8, 1, "uid-1", "栈", "operate", "correct", independent=True))
        self.assertEqual(self.session.query(StudentAbilityMastery).count(), 0)

    async def test_state_progression_counts_and_cross_account_profile(self):
        r1 = await self.svc.record_evidence(
            self.db, 7, 1, NODE_UID, NODE_NAME, "operate", "correct",
            independent=True, occurred_at=NOW)
        self.assertEqual((r1.status, r1.evidence_count, r1.independent_count), ("just_learned", 1, 1))
        r2 = await self.svc.record_evidence(
            self.db, 7, 1, NODE_UID, NODE_NAME, "operate", "correct",
            independent=True, occurred_at=NOW + timedelta(minutes=10), different_shape=True)
        self.assertEqual((r2.status, r2.independent_count, r2.evidence_count), ("steady", 2, 2))
        r3 = await self.svc.record_evidence(
            self.db, 7, 1, NODE_UID, NODE_NAME, "operate", "wrong",
            independent=True, occurred_at=NOW + timedelta(minutes=20))
        self.assertEqual(r3.status, "just_learned")
        self.assertEqual((r3.evidence_count, r3.independent_count), (3, 2))  # 历史次数保留
        r4 = await self.svc.record_evidence(
            self.db, 7, 1, NODE_UID, NODE_NAME, "operate", "correct",
            independent=False, occurred_at=NOW + timedelta(minutes=30))
        self.assertEqual(r4.status, "helped")
        self.assertEqual(r4.helped_count, 1)
        # 跨账号同节点独立
        await self.svc.record_evidence(
            self.db, 8, 1, NODE_UID, NODE_NAME, "operate", "correct", independent=True)

        profile = await self.svc.get_profile(self.db, 7, course_id=1)
        self.assertEqual(profile["summary"]["total_items"], 1)
        self.assertEqual(profile["items"][0]["status"], "helped")
        self.assertEqual(profile["items"][0]["status_label"], "带帮助")
        self.assertIn("独立做对 2 次", profile["items"][0]["basis"])
        other = await self.svc.get_profile(self.db, 7, course_id=1, dimension="understand")
        self.assertEqual(other["items"], [])  # 未验证格不伪造
        filled = await self.svc.get_profile(self.db, 7, course_id=1, kg_node_uid=NODE_UID)
        dims = {item["dimension"] for item in filled["items"]}
        self.assertEqual(dims, set(dimensions_for_node(NODE_UID, NODE_NAME)))
        unseen = next(item for item in filled["items"] if item["dimension"] == "transfer")
        self.assertEqual(unseen["status"], "unseen")
        other_student = await self.svc.get_profile(self.db, 8, course_id=1)
        self.assertEqual(other_student["summary"]["total_items"], 1)
        missing = await self.svc.get_profile(self.db, 7, course_id=1, kg_node_uid="unknown-uid")
        self.assertEqual(missing["items"], [])

    async def test_review_recall_uses_uid_resolution_and_rejects_non_applicable_dimensions(self):
        # 回忆/复测卡常见只带 UID、没有 kg_node_name；必须按 UID 解析规范节点名再判定 remember
        row = await self.svc.record_review_evidence(
            self.db, 7, course_id=1, kg_id=6, kg_node_uid=NODE_UID,
            kg_node_name=None, correct=True, independent=True, different_shape=True)
        self.assertIsNotNone(row)
        self.assertEqual(row.dimension, "remember")
        self.assertEqual(row.status, "just_learned")
        self.assertEqual(row.kg_node_name, NODE_NAME)
        self.assertEqual(row.independent_count, 1)

        non_remember_uid, non_remember_name = next(
            (uid, name) for uid, name in known_complete_nodes().items()
            if "remember" not in dimensions_for_node(uid, name))
        self.assertIsNone(await self.svc.record_evidence(
            self.db, 8, 2, non_remember_uid, non_remember_name, "remember", "correct",
            independent=True))
        non_operate_uid, non_operate_name = next(
            (uid, name) for uid, name in known_complete_nodes().items()
            if "operate" not in dimensions_for_node(uid, name))
        self.assertIsNone(await self.svc.record_evidence(
            self.db, 8, 2, non_operate_uid, non_operate_name, "operate", "correct",
            independent=True))
        # 未知 UID 走回退适用格（understand/operate/transfer），不点亮 remember/explain
        self.assertIsNone(await self.svc.record_evidence(
            self.db, 8, 2, "unknown-uid", "未知节点", "remember", "correct", independent=True))

    async def test_remember_and_explain_without_key_points_do_not_fake_independent(self):
        with patch("app.services.ability_mastery_service.key_points_for_node", return_value=[]):
            remember = await self.svc.verify_remember(
                self.db, 7, 1, NODE_UID, NODE_NAME, "随便说点什么",
                small_question_correct=True, saw_answer=False)
        self.assertEqual((remember["recorded"], remember["independent"], remember["status"]),
                         ("helped", False, "helped"))
        with patch("app.services.ability_mastery_service.key_points_for_node", return_value=[]):
            explain = await self.svc.verify_explain(
                self.db, 7, 1, EXPLAIN_UID, EXPLAIN_NAME, "随便讲一遍",
                explained_without_reference=True, follow_up_available=True,
                follow_up_answered=True)
        self.assertEqual((explain["recorded"], explain["independent"]), ("practiced", False))
        # 未知 UID 不适用 remember/explain：忽略且不写
        ignored = await self.svc.verify_remember(
            self.db, 8, 2, "unknown-uid", "未知节点", "入队标记",
            small_question_correct=True, required_key_points=["入队标记"])
        self.assertEqual((ignored["recorded"], ignored["independent"]), ("ignored", False))
        self.assertEqual(self.session.query(StudentAbilityMastery).filter_by(stu_id=8).count(), 0)

    async def test_remember_and_explain_do_not_fake_independent_pass(self):
        required = ["入队时标记", ["队列", "入队"]]
        independent = await self.svc.verify_remember(
            self.db, 7, 1, NODE_UID, NODE_NAME, "先想队列，确保入队时标记",
            small_question_correct=True, saw_answer=False,
            required_key_points=required, occurred_at=NOW)
        self.assertEqual((independent["recorded"], independent["independent"]), ("independent", True))
        self.assertEqual(independent["status"], "just_learned")

        # 看过答案后说对：只记带帮助，不独立通过
        saw = await self.svc.verify_remember(
            self.db, 7, 1, NODE_UID, NODE_NAME, "入队时标记 队列",
            small_question_correct=True, saw_answer=True,
            required_key_points=required, occurred_at=NOW + timedelta(minutes=5))
        self.assertEqual((saw["recorded"], saw["independent"]), ("helped", False))
        self.assertEqual(saw["status"], "helped")

        # 缺少小题确认：只记练过
        practiced = await self.svc.verify_remember(
            self.db, 7, 1, NODE_UID, NODE_NAME, "入队时标记 队列",
            small_question_correct=False, required_key_points=required)
        self.assertEqual((practiced["recorded"], practiced["status"]), ("practiced", None))

        # explain 未接上追问：即使讲清也只记练过/带帮助，不独立通过
        explain_helped = await self.svc.verify_explain(
            self.db, 7, 1, EXPLAIN_UID, EXPLAIN_NAME, "入队时标记 队列",
            explained_without_reference=True, follow_up_available=False,
            required_key_points=required, occurred_at=NOW + timedelta(minutes=10))
        self.assertEqual((explain_helped["recorded"], explain_helped["independent"]), ("helped", False))
        self.assertIn("未接上 AI 追问", explain_helped["reason"])
        explain_independent = await self.svc.verify_explain(
            self.db, 7, 1, EXPLAIN_UID, EXPLAIN_NAME, "入队时标记 队列",
            explained_without_reference=True, follow_up_available=True,
            follow_up_answered=True, required_key_points=required,
            occurred_at=NOW + timedelta(minutes=20))
        self.assertEqual((explain_independent["recorded"], explain_independent["independent"]),
                         ("independent", True))
        self.assertEqual(explain_independent["status"], "just_learned")

    async def test_backfill_from_records_is_idempotent_and_skips_missing_uid(self):
        s = self.session
        s.add(Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True))
        s.add(KgGraph(id=6, graph_name="g", original_filename="x", is_public=True))
        s.add_all([
            Question(question_id=1, is_public=True, question_description="题1", question_answer="A",
                     question_type="single_choice", question_difficulty=1, course_id=1, kg_id=6,
                     kg_node_name=NODE_NAME, kg_node_uid=NODE_UID),
            Question(question_id=2, is_public=True, question_description="题2", question_answer="A",
                     question_type="single_choice", question_difficulty=1, course_id=1, kg_id=6,
                     kg_node_name=NODE_NAME, kg_node_uid=NODE_UID),
            Question(question_id=3, is_public=True, question_description="无UID", question_answer="A",
                     question_type="single_choice", question_difficulty=1, course_id=1, kg_id=6,
                     kg_node_name=NODE_NAME, kg_node_uid=None),
        ])
        s.add_all([
            ExerciseRecord(question_id=1, stu_id=7, course_id=1, kg_id=6,
                           kg_node_name=NODE_NAME, kg_node_uid=NODE_UID,
                           do_stu_answer="A", do_isTrue=True, assisted=False,
                           created_at=NOW),
            ExerciseRecord(question_id=2, stu_id=7, course_id=1, kg_id=6,
                           kg_node_name=NODE_NAME, kg_node_uid=NODE_UID,
                           do_stu_answer="A", do_isTrue=True, assisted=False,
                           created_at=NOW + timedelta(hours=1)),
            ExerciseRecord(question_id=3, stu_id=7, course_id=1, kg_id=6,
                           kg_node_name=NODE_NAME, kg_node_uid=None,
                           do_stu_answer="A", do_isTrue=True, assisted=False,
                           created_at=NOW + timedelta(hours=2)),
        ])
        s.add(OperationQuestion(id=10, owner_id=7, is_public=False, course_id=1,
                                structure_type="queue", title="操作", initial_state={},
                                expected_ops=[], kg_node_name=NODE_NAME))
        s.add(OperationRecord(id=1, stu_id=7, question_id=10, action_log=[], step_results=[],
                              is_correct=True, first_wrong_idx=None, created_at=NOW + timedelta(hours=3),
                              learning_source={"course_id": 1, "kg_id": 6, "node_uid": NODE_UID,
                                               "node_name": NODE_NAME}))
        s.add(ReviewItem(id=1, stu_id=7, target_type="card", kg_node_name=NODE_NAME,
                         card_meta={"identity": {"course_id": 1, "kg_id": 6, "uid": NODE_UID}}))
        s.add(ReviewGradeLog(stu_id=7, review_item_id=1, target_type="card", grade="good",
                             course_id=1, created_at=NOW + timedelta(hours=4)))
        s.commit()

        first = await self.svc.backfill_from_records(self.db, stu_id=7, course_id=1)
        self.assertTrue(first["enabled"])
        self.assertGreaterEqual(first["events"], 4)
        self.assertGreaterEqual(first["skipped_missing_uid"], 1)
        rows = self.session.query(StudentAbilityMastery).filter_by(stu_id=7).all()
        by_dim = {row.dimension: row for row in rows}
        self.assertEqual(by_dim["understand"].status, "steady")  # 两题不同题独立做对
        self.assertEqual(by_dim["operate"].independent_count, 3)  # 练习题 2 题 + 操作题
        self.assertEqual(by_dim["operate"].status, "steady")
        self.assertEqual(by_dim["remember"].status, "helped")  # 复习自评只带帮助
        second = await self.svc.backfill_from_records(self.db, stu_id=7, course_id=1)
        self.assertEqual((second["created"], second["updated"]), (0, 0))
        self.assertEqual(self.session.query(StudentAbilityMastery).filter_by(stu_id=7).count(), len(rows))


class AbilityApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=True))
        self.session.commit()

        async def db_override():
            yield self.db

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    async def test_ability_check_and_read_profile_http(self):
        summary = FIRST_RULE.summary
        resp = await self.client.post("/api/learning/ability-check", json={
            "course_id": 1, "kg_node_uid": NODE_UID, "kg_node_name": NODE_NAME,
            "dimension": "remember", "recalled_text": summary,
            "small_question_correct": True, "saw_answer": False,
        })
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["recorded"], "independent")
        self.assertTrue(body["independent"])
        # 事件 ability_check 落库
        events = self.session.query(LearningProcessEvent).filter_by(stu_id=7).all()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "ability_check")
        # 读接口只读本人
        profile = await self.client.get("/api/learning/ability-profile",
                                        params={"course_id": 1, "kg_node_uid": NODE_UID})
        self.assertEqual(profile.status_code, 200)
        data = profile.json()
        self.assertEqual(data["summary"]["total_items"], len(dimensions_for_node(NODE_UID, NODE_NAME)))
        remember = next(item for item in data["items"] if item["dimension"] == "remember")
        self.assertEqual(remember["status"], "just_learned")
        self.assertEqual(remember["dimension_label"], "记得住")
        # 其他学生看不到
        app.dependency_overrides[get_current_user] = lambda: {"id": 8, "user_type": "student"}
        other = await self.client.get("/api/learning/ability-profile", params={"course_id": 1})
        self.assertEqual(other.json()["items"], [])
        # 参数校验
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        bad = await self.client.get("/api/learning/ability-profile", params={"dimension": "bad"})
        self.assertEqual(bad.status_code, 422)
        bad_check = await self.client.post("/api/learning/ability-check", json={
            "course_id": 1, "kg_node_uid": NODE_UID, "dimension": "operate",
        })
        self.assertEqual(bad_check.status_code, 422)

    async def test_explain_not_independent_without_followup(self):
        resp = await self.client.post("/api/learning/ability-check", json={
            "course_id": 1, "kg_node_uid": EXPLAIN_UID, "kg_node_name": EXPLAIN_NAME,
            "dimension": "explain", "explained_text": EXPLAIN_RULE.summary,
            "explained_without_reference": True, "follow_up_available": False,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["recorded"], "helped")
        self.assertFalse(resp.json()["independent"])


class PracticeAbilityHookTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (
            KgGraph, Course, Question, ExerciseRecord, StudentKnowledgeMastery,
            StudentCourseMastery, ReviewItem, ReviewGradeLog, UserPreference,
            StudentAbilityMastery, LearningProcessEvent,
        ):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(KgGraph(id=6, graph_name="g", original_filename="x", is_public=True))
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True))
        for qid in (1, 2):
            self.session.add(Question(
                question_id=qid, question_description=f"题{qid}", question_answer="A",
                question_type="single_choice", question_difficulty=1, course_id=1, kg_id=6,
                kg_node_name=NODE_NAME, kg_node_uid=NODE_UID, is_public=True))
        self.session.commit()
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                      AsyncMock(return_value={"nodes": [{"name": NODE_NAME, "uid": NODE_UID, "type": "KnowledgePoint"}],
                                              "edges": []}))
        graph.start()
        self.addCleanup(graph.stop)
        daily = patch.object(PracticeService, "_invalidate_daily_profile", AsyncMock())
        daily.start()
        self.addCleanup(daily.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def payload(self, qid=1, **kw):
        base = dict(question_id=qid, course_id=1, kg_node_name=NODE_NAME,
                    question_type="single_choice", question_difficulty=1, do_stu_answer="A")
        base.update(kw)
        return ExerciseRecordCreate(**base)

    async def test_wrong_no_upgrade_assisted_helped_different_question_steady(self):
        # 第一次独立做错：不升能力格，只落到 helped（不虚报刚会）
        await PracticeService().submit_exercise(
            7, self.payload(do_stu_answer="B"), self.db)
        rows = {r.dimension: r for r in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertTrue(rows)
        for dim in ("understand", "operate"):
            if dim in rows:
                self.assertEqual(rows[dim].status, "helped")
                self.assertEqual(rows[dim].independent_count, 0)
        # 同题补做且看提示：带帮助
        await PracticeService().submit_exercise(
            7, self.payload(hint_level=1), self.db)
        rows = {r.dimension: r for r in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "helped")
        self.assertEqual(rows["understand"].helped_count, 1)
        # 换一道题独立做对：just_learned（同一天不同题算一次独立通过后仍刚会）
        await PracticeService().submit_exercise(
            7, self.payload(qid=2), self.db)
        rows = {r.dimension: r for r in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "just_learned")
        self.assertEqual(rows["operate"].status, "just_learned")
        self.assertEqual(rows["operate"].independent_count, 1)
        # 隔天再独立做对（同题也可，日期不同）：steady
        for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7, status="just_learned"):
            row.last_independent_at = NOW - timedelta(days=1)
        self.session.commit()
        await PracticeService().submit_exercise(7, self.payload(qid=2), self.db)
        rows = {r.dimension: r for r in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "steady")
        self.assertEqual(rows["operate"].status, "steady")
        self.assertEqual(rows["operate"].independent_count, 2)

    async def test_hint_event_marks_assisted_without_request_hint(self):
        self.session.add(LearningProcessEvent(
            stu_id=7, course_id=1, kg_id=6, kg_node_uid=NODE_UID, kg_node_name=NODE_NAME,
            source_type="practice", source_id="1", event_type="hint_viewed",
            client_event_id="hint-1", occurred_at=NOW))
        self.session.commit()
        await PracticeService().submit_exercise(7, self.payload(qid=1), self.db)
        rows = {r.dimension: r for r in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "helped")
        self.assertEqual(rows["operate"].status, "helped")


class ReviewAndOperationAbilityHookTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True))
        self.session.add(KgGraph(id=6, graph_name="g", original_filename="x", is_public=True))
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=True))
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_review_good_self_assessment_writes_remember_helped_only(self):
        from app.schemas.consolidation import ReviewGradeRequest
        from app.services.consolidation_service import ReviewService

        self.session.add(ReviewItem(
            id=1, stu_id=7, target_type="card", kg_node_name=NODE_NAME,
            card_meta={"identity": {"course_id": 1, "kg_id": 6, "uid": NODE_UID}},
            due_date=NOW))
        self.session.commit()
        await ReviewService().grade_with_effects(
            7, 1, ReviewGradeRequest(rating="good"), self.db, commit=True)
        row = self.session.query(StudentAbilityMastery).filter_by(
            stu_id=7, dimension="remember").one()
        self.assertEqual(row.status, "helped")
        self.assertEqual(row.helped_count, 1)
        self.assertEqual(row.independent_count, 0)  # 自评不伪造独立通过

    async def test_operation_submit_writes_operate_independent(self):
        from app.services.operation_service import OperationService

        self.session.add(OperationQuestion(
            id=1, owner_id=7, is_public=False, course_id=1, structure_type="stack",
            title="入栈", initial_state={"type": "stack", "slots": [None], "top": -1,
                                       "_learning_identity": {"kg_id": 6, "uid": "u-op"}},
            expected_ops=[{"op": "push", "value": "A"}], kg_node_name="栈", enabled=True))
        self.session.commit()
        course = SimpleNamespace(course_id=1, kg_id=6)
        scope = patch("app.services.course_scope.load_scope", AsyncMock(
            return_value=(course, {}, {"栈": {"name": "栈", "uid": "u-op"}})))
        sync = patch("app.services.mastery_service.MasteryService.sync_course_mastery",
                     AsyncMock(return_value={}))
        scope.start(); sync.start()
        self.addCleanup(scope.stop); self.addCleanup(sync.stop)
        result = await OperationService().submit(7, 1, [{"op": "push", "value": "A"}], self.db)
        self.assertTrue(result["is_correct"])
        self.assertTrue(result["mastery_recorded"], result)
        row = self.session.query(StudentAbilityMastery).filter_by(
            stu_id=7, dimension="operate").one()
        self.assertEqual(row.kg_node_uid, "u-op")
        self.assertEqual(row.status, "just_learned")
        self.assertEqual(row.independent_count, 1)


if __name__ == "__main__":
    unittest.main()
