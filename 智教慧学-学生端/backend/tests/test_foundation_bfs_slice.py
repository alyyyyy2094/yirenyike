"""EP-5 BFS 端到端样板：过程记录/有效时间 → 能力格 → 错误候选确认/反例 → 下一题 → 证据总线。

使用隔离内存数据库与显式替身（图数据/每日画像失效）；不连接业务库、不调用模型。
"""
from datetime import timedelta
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.ability_mastery import StudentAbilityMastery
from app.models.consolidation import ReviewGradeLog, ReviewItem, UserPreference
from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.models.learning_process_event import LearningProcessEvent
from app.models.learning_run import LearningReflection, LearningStrategyAttempt
from app.models.mistake_pattern import MistakePattern
from app.models.operation import OperationQuestion, OperationRecord
from app.models.personal_attachment import PersonalKgAttachment
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.models.study_time import StudyTimeLog
from app.schemas.learning_process import ProcessEventIn
from app.schemas.misconception import MisconceptionFeedbackRequest
from app.schemas.practice import ExerciseRecordCreate
from app.services.ability_mastery_service import AbilityMasteryService
from app.services.consolidation_service import _utcnow
from app.services.insights_service import InsightsService
from app.services.learning_ability_dimensions import dimensions_for_node
from app.services.learning_counterexample import find_counterexample
from app.services.learning_course_status_service import _load_evidence_rows, _section_evidence
from app.services.learning_error_rule_engine import simulate_rule
from app.services.learning_error_rules import rule_by_id
from app.services.learning_process_service import LearningProcessService
from app.services.misconception_service import MisconceptionService
from app.services.practice_service import PracticeService
from test_review_cards import make_db

BFS_RULE = rule_by_id("err:bfs:bfs.mark_on_dequeue")
BFS_UID = BFS_RULE["kg_node_uid"]
BFS_NAME = BFS_RULE["kg_node_name"]
COURSE = Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True)


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (
        Course, KgGraph, Question, ExerciseRecord, StudentKnowledgeMastery,
        StudentCourseMastery, ReviewItem, ReviewGradeLog, UserPreference,
        LearningProcessEvent, StudentAbilityMastery, StudyTimeLog,
        OperationQuestion, OperationRecord, StuckPoint, MistakePattern,
        ExamPaper, ExamQuestion, LearningReflection, LearningStrategyAttempt,
        PersonalKgAttachment, SourceDocument,
    ):
        table.__table__.create(engine)
    return engine


class FoundationBfsSliceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(KgGraph(id=6, graph_name="bfs-slice", original_filename="x", is_public=True))
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True))
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=True))
        for qid in (1, 2, 3, 4):
            self.session.add(Question(
                question_id=qid, is_public=True, question_description=f"BFS 题 {qid}",
                question_answer="B", question_options={"A": "甲", "B": "乙"},
                question_type="single_choice", question_difficulty=1,
                course_id=1, kg_id=6, kg_node_name=BFS_NAME, kg_node_uid=BFS_UID,
            ))
        self.session.add(OperationQuestion(
            id=10, owner_id=7, is_public=False, course_id=1, structure_type="queue",
            title="BFS 队列", initial_state={}, expected_ops=[], kg_node_name=BFS_NAME))
        self.session.add(OperationRecord(
            id=1, stu_id=7, question_id=10, action_log=[], step_results=[],
            is_correct=True, first_wrong_idx=None, created_at=_utcnow(),
            learning_source={"course_id": 1, "kg_id": 6, "node_uid": BFS_UID,
                             "node_name": BFS_NAME}))
        self.session.commit()
        graph = patch(
            "app.services.mastery_service.MasteryService._fetch_graph_data",
            AsyncMock(return_value={"nodes": [{"name": BFS_NAME, "uid": BFS_UID, "type": "KnowledgePoint"}],
                                    "edges": []}),
        )
        graph.start()
        self.addCleanup(graph.stop)
        daily = patch.object(PracticeService, "_invalidate_daily_profile", AsyncMock())
        daily.start()
        self.addCleanup(daily.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def payload(self, qid: int, answer: str, **kwargs):
        base = dict(question_id=qid, course_id=1, kg_node_name=BFS_NAME,
                    question_type="single_choice", question_difficulty=1, do_stu_answer=answer)
        base.update(kwargs)
        return ExerciseRecordCreate(**base)

    async def test_bfs_day_change_reverification_downgrade_and_isolation(self):
        now = _utcnow()
        # 独立做对一次 → 刚会；同日同题再做对 → 仍刚会
        await PracticeService().submit_exercise(7, self.payload(1, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "just_learned")
        self.assertEqual(rows["operate"].status, "just_learned")
        await PracticeService().submit_exercise(7, self.payload(1, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "just_learned")
        # 隔天独立复验（UTC 日期不同，测试时间控制）→ steady
        with patch("app.services.ability_mastery_service._utcnow",
                   return_value=now + timedelta(days=1)):
            await PracticeService().submit_exercise(7, self.payload(1, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "steady")
        self.assertEqual(rows["operate"].status, "steady")
        self.assertEqual(rows["operate"].independent_count, 3)
        # 独立做错降一档且保留历史次数
        with patch("app.services.ability_mastery_service._utcnow",
                   return_value=now + timedelta(days=2)):
            await PracticeService().submit_exercise(7, self.payload(1, "A"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "just_learned")
        self.assertEqual(rows["operate"].status, "just_learned")
        self.assertEqual(rows["operate"].independent_count, 3)

        # 有效时间：封顶行单列且不计入有效秒数；总停留另记
        await InsightsService().record_time(7, self.db, [{
            "scene": "practice", "duration_seconds": 180, "question_id": 1,
            "effective_seconds": 120, "effective_capped": False,
            "started_at": now, "ended_at": now + timedelta(seconds=180),
        }, {
            "scene": "practice", "duration_seconds": 1200, "question_id": 2,
            "effective_seconds": 900, "effective_capped": False,
            "started_at": now, "ended_at": now + timedelta(seconds=1200),
        }])
        log_rows = self.session.query(StudyTimeLog).order_by(StudyTimeLog.id).all()
        self.assertEqual((log_rows[0].duration_seconds, log_rows[0].effective_seconds,
                          log_rows[0].effective_capped), (180, 120, False))
        self.assertEqual((log_rows[1].duration_seconds, log_rows[1].effective_seconds,
                          log_rows[1].effective_capped), (1200, 600, True))
        # 跳过题不污染作答统计
        await PracticeService().skip_question(7, 4, self.db)
        evidence_rows = await _load_evidence_rows(self.db, 7, COURSE)
        evidence, flags, _ = _section_evidence(
            evidence_rows, {"uid": "section.6.3", "name": BFS_NAME}, None, [], _utcnow(), 30)
        self.assertEqual(evidence.study_time_seconds, 120)
        self.assertEqual(evidence.study_time_capped_total, 1)
        self.assertEqual(evidence.process_event_total, 0)
        self.assertFalse(flags.missing_records)

        # 跨账号：其他学生看不到本人事件、能力和证据
        self.assertEqual((await LearningProcessService().summary(8, self.db))["total"], 0)
        other_rows = await _load_evidence_rows(self.db, 8, COURSE)
        self.assertTrue(all(value == 0 for value in other_rows.source_counts.values()))
        other_profile = await AbilityMasteryService().get_profile(self.db, 8, course_id=1)
        self.assertEqual(other_profile["items"], [])
        self.assertEqual(self.session.query(LearningProcessEvent).filter_by(stu_id=8).count(), 0)

        # 反例找不到时明说 not_found，且不虚报最小
        not_found = find_counterexample(BFS_RULE, {
            "min_vertices": 3, "max_vertices": 3, "max_edges": 2,
        })
        self.assertEqual(not_found["status"], "not_found")
        self.assertFalse(not_found["is_minimal"])

    async def test_bfs_full_slice(self):
        now = _utcnow()
        # 1) 记录题目打开/改答案与有效停留（EP-1 事件 + 有效时间）
        opening_events = [
            ProcessEventIn(
                event_type="question_opened", client_event_id="bfs-open-1",
                occurred_at=now, source_type="practice", source_id="1", course_id=1,
                kg_id=6, kg_node_uid=BFS_UID, kg_node_name=BFS_NAME,
                payload={"question_id": 1, "view": "practice"},
            ),
            ProcessEventIn(
                event_type="answer_changed", client_event_id="bfs-change-1",
                occurred_at=now + timedelta(seconds=10), source_type="practice",
                source_id="1", course_id=1, kg_id=6, kg_node_uid=BFS_UID,
                kg_node_name=BFS_NAME, payload={"change_count": 1},
            ),
        ]
        result = await LearningProcessService().submit_events(7, self.db, opening_events)
        self.assertEqual(result, {"accepted": 2, "ignored": 0, "rejected": 0})
        await InsightsService().record_time(7, self.db, [{
            "scene": "practice", "duration_seconds": 180, "question_id": 1,
            "effective_seconds": 120, "effective_capped": False,
            "started_at": now, "ended_at": now + timedelta(seconds=180),
        }])
        self.assertEqual(self.session.query(StudyTimeLog).count(), 1)

        # 2) 独立做错：不升能力格（只能落 helped，独立做对次数为 0）
        await PracticeService().submit_exercise(7, self.payload(1, "A"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        applicable = set(dimensions_for_node(BFS_UID, BFS_NAME))
        self.assertEqual(set(rows), {"understand", "operate"}.intersection(applicable))
        for dim in rows:
            self.assertEqual(rows[dim].status, "helped")
            self.assertEqual(rows[dim].independent_count, 0)

        # 3) 看提示（EP-1 hint_viewed 事件）→ 补救做对：结合事件判受助，只写 helped
        await LearningProcessService().submit_events(7, self.db, [ProcessEventIn(
            event_type="hint_viewed", client_event_id="bfs-hint-1",
            occurred_at=_utcnow(), source_type="practice", source_id="1", course_id=1,
            kg_id=6, kg_node_uid=BFS_UID, kg_node_name=BFS_NAME, payload={"level": 1},
        )])
        await PracticeService().submit_exercise(7, self.payload(1, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "helped")
        self.assertEqual(rows["understand"].independent_count, 0)
        self.assertEqual(rows["understand"].helped_count, 1)

        # 4) 换一道题独立做对：just_learned（此前无独立做对）
        await PracticeService().submit_exercise(7, self.payload(2, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "just_learned")
        self.assertEqual(rows["operate"].status, "just_learned")
        self.assertEqual(rows["operate"].independent_count, 1)

        # 5) 再换一道题独立做对：steady（换题/新题条件）
        await PracticeService().submit_exercise(7, self.payload(3, "B"), self.db)
        rows = {row.dimension: row for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7)}
        self.assertEqual(rows["understand"].status, "steady")
        self.assertEqual(rows["operate"].status, "steady")
        self.assertEqual(rows["operate"].independent_count, 2)

        # 6) 跳过一题：只落 __skipped__，不应污染作答/正确/能力/证据
        await PracticeService().skip_question(7, 4, self.db)
        skipped_record = self.session.query(ExerciseRecord).filter_by(question_id=4, stu_id=7).one()
        self.assertEqual(skipped_record.do_stu_answer, "__skipped__")

        # 7) 匹配 BFS 迟标错误候选（程序复算错误结果 → 学生确认/否认/其他）
        simulated = simulate_rule(BFS_RULE)
        self.assertEqual(simulated["status"], "ok")
        self.assertTrue(simulated["differs"])
        match = await MisconceptionService().match(
            method="bfs", kg_node_uid=BFS_UID, kg_node_name=BFS_NAME,
            observation={"input": simulated["input"], "student_result": simulated["wrong"]},
        )
        self.assertEqual(match["status"], "candidates")
        self.assertEqual(match["candidates"][0]["rule_id"], BFS_RULE["id"])
        self.assertIn("重复入队", match["candidates"][0]["wrong_behavior"])

        ability_before = [
            (row.dimension, row.status, row.evidence_count, row.independent_count, row.helped_count)
            for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7).order_by(
                StudentAbilityMastery.dimension)
        ]
        for index, (choice, words) in enumerate((
            ("confirmed", None), ("rejected", None), ("other", "我忘了入队时就标记"),
        )):
            feedback = await MisconceptionService().feedback(
                7,
                MisconceptionFeedbackRequest(
                    course_id=1, kg_id=6, kg_node_uid=BFS_UID, kg_node_name=BFS_NAME,
                    method="bfs", rule_ids=[BFS_RULE["id"]] if choice != "other" else [],
                    choice=choice, own_words=words, client_event_id=f"bfs-feedback-{index}",
                ),
                self.db,
            )
            self.assertTrue(feedback["recorded"], feedback)
        feedback_events = self.session.query(LearningProcessEvent).filter_by(
            stu_id=7, event_type="misconception_feedback").all()
        self.assertEqual(len(feedback_events), 3)
        other_event = next(e for e in feedback_events if e.payload["choice"] == "other")
        self.assertEqual(other_event.payload["own_words"], "我忘了入队时就标记")
        # 反馈不改能力档、不改公共规则
        ability_after = [
            (row.dimension, row.status, row.evidence_count, row.independent_count, row.helped_count)
            for row in self.session.query(StudentAbilityMastery).filter_by(stu_id=7).order_by(
                StudentAbilityMastery.dimension)
        ]
        self.assertEqual(ability_after, ability_before)

        # 8) 程序反例：能找到真实小反例，且不虚报最小
        counterexample = find_counterexample(BFS_RULE)
        self.assertEqual(counterexample["status"], "found")
        self.assertFalse(counterexample["is_minimal"])
        self.assertNotEqual(counterexample["correct"], counterexample["wrong"])
        self.assertIsNotNone(counterexample["difference"])

        # 9) 确认后下一题：已做对的不再推荐，落到跳过档
        next_question = await PracticeService().get_next_question(7, 1, self.db)
        self.assertEqual(next_question["question"].question_id, 4)
        self.assertEqual(next_question["stats"]["served_tier"], "skipped")
        self.assertEqual(next_question["stats"]["wrong"], 0)

        # 10) 能力只读视图：适用格补齐 unseen，只读不写
        profile = await AbilityMasteryService().get_profile(
            self.db, 7, course_id=1, kg_node_uid=BFS_UID)
        by_dim = {item["dimension"]: item for item in profile["items"]}
        self.assertEqual(set(by_dim), applicable)
        self.assertEqual(by_dim["understand"]["status"], "steady")
        self.assertEqual(by_dim["operate"]["status"], "steady")
        self.assertEqual(by_dim["transfer"]["status"], "unseen")
        self.assertEqual(by_dim["explain"]["status"], "unseen")
        count_before = self.session.query(StudentAbilityMastery).count()
        await AbilityMasteryService().get_profile(self.db, 7, course_id=1, kg_node_uid=BFS_UID)
        self.assertEqual(self.session.query(StudentAbilityMastery).count(), count_before)
        other_student = await AbilityMasteryService().get_profile(self.db, 8, course_id=1)
        self.assertEqual(other_student["items"], [])

        # 11) 学情/证据总线读得到过程事件、有效时长、操作题；跳过不污染作答/正确
        rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertEqual(rows.source_counts["learning_process_event"], 6)
        self.assertEqual(rows.source_counts["study_time_log"], 1)
        self.assertEqual(rows.source_counts["operation_record"], 1)
        self.assertEqual(rows.source_counts["exercise_record"], 3)  # q4 skip excluded
        self.assertEqual(rows.study_time_seconds, 120)
        self.assertEqual(len(rows.records.get(BFS_NAME, [])), 3)
        evidence, flags, _ = _section_evidence(
            rows, {"uid": "section.6.3", "name": BFS_NAME}, None, [], _utcnow(), 30)
        self.assertEqual(evidence.answered, 4)  # 账本作答次数（q1 两次 + q2 + q3），不含跳过
        self.assertEqual(evidence.operation_total, 1)
        self.assertEqual(evidence.study_time_seconds, 120)
        self.assertEqual(evidence.process_event_total, 6)
        self.assertEqual(evidence.process_event_counts.get("question_opened"), 1)
        self.assertEqual(evidence.process_event_counts.get("hint_viewed"), 1)
        self.assertEqual(evidence.process_event_counts.get("misconception_feedback"), 3)
        self.assertFalse(flags.missing_records)


if __name__ == "__main__":
    unittest.main()
