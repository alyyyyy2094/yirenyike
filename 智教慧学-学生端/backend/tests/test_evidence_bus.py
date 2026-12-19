"""EP-2 统一证据总线回归：多源接入、跳过排除、跨账号、截断与版本变化。"""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.consolidation import ReviewGradeLog, ReviewItem
from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.learning_process_event import LearningProcessEvent
from app.models.learning_run import LearningReflection, LearningStrategyAttempt
from app.models.mistake_pattern import MistakePattern
from app.models.operation import OperationQuestion, OperationRecord
from app.models.personal_attachment import PersonalKgAttachment
from app.models.question import Question
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.models.study_time import StudyTimeLog
from app.schemas.learning_course_status import ChapterStatus, CourseStatus
from app.services.learning_course_status_service import (
    _load_evidence_rows, _section_evidence, build_course_status,
)

CAPTURED = datetime(2026, 12, 18, 8, 0, 0)
NODE = "6.3 图的遍历"
SECTION_UID = "u-6.3"
COURSE = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (
        StudentKnowledgeMastery, ExerciseRecord, Question, StuckPoint, MistakePattern,
        ReviewItem, ReviewGradeLog, OperationQuestion, OperationRecord,
        ExamPaper, ExamQuestion, StudyTimeLog, LearningProcessEvent,
        LearningReflection, LearningStrategyAttempt, PersonalKgAttachment,
        SourceDocument, Course, KgGraph,
    ):
        table.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        scalar=AsyncMock(side_effect=session.scalar),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
        flush=AsyncMock(side_effect=session.flush),
        refresh=AsyncMock(side_effect=session.refresh),
    )


def add_question(session, qid, *, course=1, node=NODE, uid="uid-6.3"):
    session.add(Question(
        question_id=qid, is_public=True, question_description=f"题{qid}",
        question_answer="A", question_type="single_choice", question_difficulty=1,
        course_id=course, kg_id=6, kg_node_name=node, kg_node_uid=uid,
    ))
    session.commit()


class EvidenceBusTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_empty_course_has_zero_counts_and_no_truncation(self):
        rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertEqual(rows.source_counts["operation_record"], 0)
        self.assertEqual(rows.source_counts["exercise_record"], 0)
        self.assertFalse(rows.truncated)
        self.assertEqual(rows.truncated_sources, [])
        status = build_course_status(
            COURSE, [], CAPTURED, 30,
            source_counts=rows.source_counts,
            truncated_sources=rows.truncated_sources,
            source_last=rows.source_last,
            study_time_days=rows.study_time_days,
            study_time_seconds=rows.study_time_seconds,
            study_time_capped_total=rows.study_time_capped_total,
        )
        CourseStatus.model_validate(status.model_dump())
        self.assertEqual(status.source_counts["operation_record"], 0)
        self.assertFalse(status.truncated)

    async def test_new_sources_enter_evidence_bus_and_skip_excluded(self):
        s = self.session
        # 题目与跳过/已判分记录
        add_question(s, 201)
        add_question(s, 202, course=2, node="别的课程节点")
        s.add_all([
            ExerciseRecord(
                question_id=201, stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE,
                kg_node_uid="uid-6.3", do_stu_answer="A", do_isTrue=True, created_at=CAPTURED - timedelta(days=1)),
            ExerciseRecord(
                question_id=201, stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE,
                kg_node_uid="uid-6.3", do_stu_answer="__skipped__", do_isTrue=None,
                do_score=None, created_at=CAPTURED),
            # 其他账号归档记录
            StudentKnowledgeMastery(
                stu_id=8, course_id=1, kg_id=6, kg_node_name=NODE, kg_node_uid="uid-6.3",
                kg_degree=5.0, answered_count=3, correct_count=3),
        ])
        # 操作题（本人 + 其他账号 + 其他课程）
        s.add_all([
            OperationQuestion(
                id=1, owner_id=7, is_public=False, course_id=1, structure_type="queue",
                title="循环队列入队", initial_state={}, expected_ops=[], kg_node_name=NODE),
            OperationQuestion(
                id=2, owner_id=8, is_public=False, course_id=1, structure_type="queue",
                title="别人的", initial_state={}, expected_ops=[], kg_node_name=NODE),
            OperationRecord(
                id=1, stu_id=7, question_id=1, action_log=[], step_results=[],
                is_correct=False, first_wrong_idx=0, created_at=CAPTURED - timedelta(hours=3),
                learning_source={"course_id": 1, "node_name": NODE}),
            OperationRecord(
                id=2, stu_id=7, question_id=1, action_log=[], step_results=[],
                is_correct=True, first_wrong_idx=None, created_at=CAPTURED - timedelta(hours=1),
                learning_source={"course_id": 1, "node_name": NODE}),
            OperationRecord(
                id=3, stu_id=8, question_id=1, action_log=[], step_results=[],
                is_correct=True, created_at=CAPTURED - timedelta(minutes=1)),
            OperationRecord(
                id=4, stu_id=7, question_id=2, action_log=[], step_results=[],
                is_correct=False, created_at=CAPTURED - timedelta(minutes=2)),
        ])
        # 试卷：已完成本人卷计入；待确认卷 / 其他账号卷不计入
        s.add_all([
            ExamPaper(
                id=1, owner_id=7, is_public=False, original_filename="卷A", file_path="x",
                kg_graph_id=6, status="completed"),
            ExamPaper(
                id=2, owner_id=7, is_public=False, original_filename="卷B", file_path="x",
                kg_graph_id=6, status="pending_confirm"),
            ExamPaper(
                id=3, owner_id=8, is_public=False, original_filename="卷C", file_path="x",
                kg_graph_id=6, status="completed"),
            ExamQuestion(
                id=1, paper_id=1, question_no="1", content="BFS 序列选择题",
                kg_node_name=NODE, kg_node_uid="uid-6.3", created_at=CAPTURED - timedelta(days=2)),
            ExamQuestion(
                id=2, paper_id=2, question_no="1", content="未确认卷题",
                kg_node_name=NODE, created_at=CAPTURED - timedelta(days=2)),
            ExamQuestion(
                id=3, paper_id=3, question_no="1", content="别人卷题",
                kg_node_name=NODE, created_at=CAPTURED - timedelta(days=2)),
        ])
        # 学习时长：有效优先、封顶不计入秒数、旧 duration 兼容、跨课程排除
        s.add_all([
            StudyTimeLog(
                stu_id=7, scene="practice", duration_seconds=300, question_id=201,
                effective_seconds=200, effective_capped=False,
                started_at=CAPTURED - timedelta(hours=2), ended_at=CAPTURED - timedelta(hours=2) + timedelta(seconds=300)),
            StudyTimeLog(
                stu_id=7, scene="practice", duration_seconds=700, question_id=201,
                effective_seconds=600, effective_capped=True,
                started_at=CAPTURED - timedelta(hours=1), ended_at=CAPTURED - timedelta(minutes=50)),
            StudyTimeLog(
                stu_id=7, scene="review", duration_seconds=120, question_id=201,
                effective_seconds=None, effective_capped=False,
                started_at=CAPTURED - timedelta(minutes=30), ended_at=CAPTURED - timedelta(minutes=28)),
            StudyTimeLog(
                stu_id=7, scene="practice", duration_seconds=999, question_id=202,
                effective_seconds=999,
                started_at=CAPTURED - timedelta(minutes=20), ended_at=CAPTURED - timedelta(minutes=5)),
            StudyTimeLog(
                stu_id=8, scene="practice", duration_seconds=999, question_id=201,
                effective_seconds=999,
                started_at=CAPTURED - timedelta(minutes=10), ended_at=CAPTURED - timedelta(minutes=5)),
        ])
        # 复习评分流水 + 复习项映射
        s.add_all([
            ReviewItem(
                id=1, stu_id=7, target_type="node", kg_node_name=NODE, due_date=CAPTURED),
            ReviewGradeLog(
                stu_id=7, review_item_id=1, target_type="node", grade="good",
                course_id=1, created_at=CAPTURED - timedelta(hours=4)),
            ReviewGradeLog(
                stu_id=7, review_item_id=1, target_type="node", grade="forget",
                course_id=2, created_at=CAPTURED - timedelta(hours=4)),
            ReviewGradeLog(
                stu_id=8, review_item_id=1, target_type="node", grade="good",
                course_id=1, created_at=CAPTURED - timedelta(hours=4)),
        ])
        # 反思 / 策略尝试
        s.add_all([
            LearningReflection(
                stu_id=7, course_id=1, section_uid=SECTION_UID, phase="after",
                response="这次先想队列再写", feedback={}, created_at=CAPTURED - timedelta(hours=5)),
            LearningReflection(
                stu_id=8, course_id=1, section_uid=SECTION_UID, phase="after",
                response="别人的反思", feedback={}, created_at=CAPTURED - timedelta(hours=5)),
            LearningStrategyAttempt(
                stu_id=7, course_id=1, section_uid=SECTION_UID, strategy="contrast",
                outcome="improved", created_at=CAPTURED - timedelta(hours=6)),
        ])
        # 过程事件（课程/图谱过滤 + 缺节点不崩）
        s.add_all([
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE, kg_node_uid="uid-6.3",
                source_type="practice", event_type="hint_viewed", client_event_id="p1",
                occurred_at=CAPTURED - timedelta(hours=7), payload={"level": 1}),
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE,
                source_type="practice", event_type="answer_changed", client_event_id="p2",
                occurred_at=CAPTURED - timedelta(hours=7, minutes=10)),
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=None,
                source_type="study", event_type="question_opened", client_event_id="p3",
                occurred_at=CAPTURED - timedelta(hours=8)),
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=99, kg_node_name=NODE,
                source_type="practice", event_type="hint_viewed", client_event_id="p4",
                occurred_at=CAPTURED - timedelta(hours=7)),
            LearningProcessEvent(
                stu_id=7, course_id=2, kg_id=6, kg_node_name=NODE,
                source_type="practice", event_type="hint_viewed", client_event_id="p5",
                occurred_at=CAPTURED - timedelta(hours=7)),
        ])
        # 个人资料：确认挂接 + 本人合并存档；未确认/其他账号/无 UID 处理
        s.add_all([
            SourceDocument(
                id=1, owner_id=7, is_public=False, kg_graph_id=9, filename="BFS笔记.md",
                content="x", created_at=CAPTURED - timedelta(days=3)),
            PersonalKgAttachment(
                id=1, owner_id=7, is_public=False, course_id=1, base_graph_id=6,
                base_node_uid=None, base_node_name=NODE, material_graph_id=9,
                source_document_id=1, entity_text="BFS 表格", quote="入队即标记",
                status="confirmed", confirmed_at=CAPTURED - timedelta(days=2)),
            PersonalKgAttachment(
                id=2, owner_id=7, is_public=False, course_id=1, base_graph_id=6,
                base_node_name=NODE, material_graph_id=9, entity_text="未确认",
                status="suggested"),
            PersonalKgAttachment(
                id=3, owner_id=8, is_public=False, course_id=1, base_graph_id=6,
                base_node_name=NODE, material_graph_id=9, entity_text="别人资料",
                status="confirmed", confirmed_at=CAPTURED),
            PersonalKgAttachment(
                id=4, owner_id=7, is_public=False, course_id=1, base_graph_id=6,
                base_node_name="", material_graph_id=9, entity_text="未挂节点",
                status="confirmed", confirmed_at=CAPTURED - timedelta(days=1)),
        ])
        s.commit()

        rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertEqual(rows.source_counts["exercise_record"], 1)  # 跳过行不计
        self.assertEqual(rows.source_counts["operation_record"], 2)
        self.assertEqual(rows.source_counts["exam_question"], 1)
        self.assertEqual(rows.source_counts["study_time_log"], 3)  # 跨课程/跨账号排除
        self.assertEqual(rows.source_counts["review_grade_log"], 1)
        self.assertEqual(rows.source_counts["learning_reflection"], 1)
        self.assertEqual(rows.source_counts["learning_strategy_attempt"], 1)
        self.assertEqual(rows.source_counts["learning_process_event"], 3)  # 含缺节点；其他课程/图谱排除
        self.assertEqual(rows.source_counts["personal_kg_attachment"], 2)  # suggested/别人排除
        self.assertEqual(rows.source_counts["source_document"], 1)
        self.assertEqual(rows.study_time_seconds, 320)  # 200 + 旧 duration 120；封顶不计
        self.assertEqual(rows.study_time_capped_total, 1)
        day_key = (CAPTURED - timedelta(hours=2)).date().isoformat()
        self.assertEqual(rows.study_time_days[day_key], 320)
        self.assertEqual(len(rows.records.get(NODE, [])), 1)

        evidence, flags, _ = _section_evidence(
            rows, {"uid": SECTION_UID, "name": NODE}, None, [], CAPTURED, 30,
        )
        self.assertEqual(evidence.answered, 1)
        self.assertEqual(evidence.correct, 1)
        self.assertEqual(evidence.wrong_total, 0)
        self.assertEqual(evidence.operation_total, 2)
        self.assertEqual(evidence.operation_correct, 1)
        self.assertEqual(evidence.operation_wrong, 1)
        self.assertEqual(evidence.operation_independent_correct, 1)
        self.assertEqual(evidence.operation_helped_correct, 0)
        self.assertEqual(evidence.operation_first_wrong_total, 1)
        self.assertEqual(evidence.operation_last_at, CAPTURED - timedelta(hours=1))
        self.assertEqual(evidence.exam_question_total, 1)
        self.assertEqual(evidence.study_time_seconds, 320)
        self.assertEqual(evidence.study_time_capped_total, 1)
        self.assertEqual(evidence.review_grade_total, 1)
        self.assertEqual(evidence.reflection_total, 1)
        self.assertEqual(evidence.strategy_attempt_total, 1)
        self.assertEqual(evidence.process_event_total, 2)
        self.assertEqual(evidence.process_event_counts, {"hint_viewed": 1, "answer_changed": 1})
        self.assertEqual(evidence.personal_evidence_total, 1)  # 未挂节点不计入该节
        self.assertEqual(evidence.personal_items[0].title, "BFS笔记.md")
        for source_id in (
            "operation_record", "exam_question", "study_time_log", "review_grade_log",
            "learning_reflection", "learning_strategy_attempt", "learning_process_event",
            "personal_kg_attachment", "source_document",
        ):
            self.assertIn(source_id, evidence.sources)
            self.assertGreater(evidence.source_counts[source_id], 0)
        self.assertFalse(flags.missing_records)
        self.assertTrue(flags.pending_verification)
        self.assertTrue(flags.observed_difficulty)

        chapters = [ChapterStatus(
            chapter_uid="u-6", chapter_name="第6章 图",
            sections=[],  # 仅验证整课新元数据与版本
        )]
        status = build_course_status(
            COURSE, chapters, CAPTURED, 30,
            source_counts=rows.source_counts, truncated_sources=rows.truncated_sources,
            source_last=rows.source_last, study_time_days=rows.study_time_days,
            study_time_seconds=rows.study_time_seconds,
            study_time_capped_total=rows.study_time_capped_total,
        )
        self.assertIn("operation_record", [source.id for source in status.sources])
        self.assertEqual(status.source_counts["operation_record"], 2)
        self.assertEqual(status.study_time_days[day_key], 320)
        self.assertIn("learning_process_event", status.source_counts)
        self.assertEqual(status.learner.operation_total, 0)  # 无章节时按章节投影
        # 来源计数变化会改变 evidence_version
        changed = build_course_status(
            COURSE, chapters, CAPTURED, 30,
            source_counts={**rows.source_counts, "learning_process_event": 99},
            truncated_sources=rows.truncated_sources,
        )
        self.assertNotEqual(status.evidence_version, changed.evidence_version)

    async def test_single_source_limit_truncation_and_version_fields(self):
        for i in range(5):
            self.session.add(StuckPoint(
                stu_id=7, kg_node_name=NODE, description=f"卡点{i}", status="open"))
        self.session.add(LearningProcessEvent(
            stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE, source_type="practice",
            event_type="hint_viewed", client_event_id="limit-1", occurred_at=CAPTURED))
        self.session.commit()
        with patch("app.services.learning_course_status_service.EVIDENCE_LIST_LIMIT", 2):
            rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertIn("stuck_point", rows.truncated_sources)
        self.assertEqual(rows.source_counts["stuck_point"], 2)
        self.assertTrue(rows.truncated)
        status = build_course_status(
            COURSE, [], CAPTURED, 30,
            source_counts=rows.source_counts, truncated_sources=rows.truncated_sources,
        )
        self.assertTrue(status.truncated)
        self.assertIn("stuck_point", status.truncated_sources)
        by_id = {source.id: source for source in status.sources}
        self.assertTrue(by_id["stuck_point"].truncated)

    async def test_operation_helped_correct_and_uid_resolved_process_attachment(self):
        from app.services.learning_ability_dimensions import known_complete_nodes
        bfs_uid, bfs_name = next(
            (uid, name) for uid, name in known_complete_nodes().items()
            if name == "广度优先搜索")
        self.session.add_all([
            OperationQuestion(
                id=10, owner_id=7, is_public=False, course_id=1, structure_type="queue",
                title="UID 操作题", initial_state={}, expected_ops=[], kg_node_name=None),
            OperationRecord(
                id=20, stu_id=7, question_id=10, action_log=[], step_results=[],
                is_correct=True, first_wrong_idx=1, created_at=CAPTURED - timedelta(hours=1),
                learning_source={"course_id": 1, "kg_id": 6, "node_uid": bfs_uid, "node_name": None}),
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=None, kg_node_uid=bfs_uid,
                source_type="practice", event_type="hint_viewed", client_event_id="uid-only",
                occurred_at=CAPTURED - timedelta(minutes=30), payload={"level": 1}),
            PersonalKgAttachment(
                id=30, owner_id=7, is_public=False, course_id=1, base_graph_id=6,
                base_node_name="", base_node_uid=bfs_uid, material_graph_id=9,
                entity_text="UID 资料", quote="入队即标记", status="confirmed",
                confirmed_at=CAPTURED - timedelta(minutes=10)),
        ])
        self.session.commit()
        rows = await _load_evidence_rows(self.db, 7, COURSE)
        evidence, _, _ = _section_evidence(
            rows, {"uid": "u-bfs", "name": bfs_name}, None, [], CAPTURED, 30)
        self.assertEqual(evidence.operation_total, 1)
        self.assertEqual(evidence.operation_correct, 1)
        self.assertEqual(evidence.operation_independent_correct, 0)
        self.assertEqual(evidence.operation_helped_correct, 1)
        self.assertEqual(evidence.operation_first_wrong_total, 1)
        self.assertEqual(evidence.operation_last_at, CAPTURED - timedelta(hours=1))
        self.assertEqual(evidence.process_event_total, 1)
        self.assertEqual(evidence.process_event_counts, {"hint_viewed": 1})
        self.assertEqual(evidence.personal_evidence_total, 1)
        self.assertEqual(evidence.personal_items[0].title, "UID 资料")

    async def test_new_source_truncation_and_version_changes_with_real_source(self):
        rows_empty = await _load_evidence_rows(self.db, 7, COURSE)
        status_empty = build_course_status(
            COURSE, [], CAPTURED, 30,
            source_counts=rows_empty.source_counts,
            truncated_sources=rows_empty.truncated_sources,
            study_time_days=rows_empty.study_time_days,
        )
        self.session.add_all([
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=NODE, source_type="practice",
                event_type="hint_viewed", client_event_id=f"tr-{i}", occurred_at=CAPTURED)
            for i in range(3)
        ] + [
            OperationQuestion(
                id=11, owner_id=7, is_public=False, course_id=1, structure_type="queue",
                title="截断操作", initial_state={}, expected_ops=[], kg_node_name=NODE),
            *[
                OperationRecord(
                    id=30 + i, stu_id=7, question_id=11, action_log=[], step_results=[],
                    is_correct=False, first_wrong_idx=0, created_at=CAPTURED,
                    learning_source={"course_id": 1, "node_name": NODE})
                for i in range(3)
            ],
            *[
                StudyTimeLog(
                    stu_id=7, scene="practice", duration_seconds=60, effective_seconds=30,
                    started_at=CAPTURED - timedelta(minutes=i + 1),
                    ended_at=CAPTURED - timedelta(minutes=i))
                for i in range(3)
            ],
        ])
        self.session.commit()
        with patch("app.services.learning_course_status_service.EVIDENCE_LIST_LIMIT", 2), \
                patch("app.services.learning_course_status_service.EVIDENCE_RECORD_LIMIT", 2):
            rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertIn("learning_process_event", rows.truncated_sources)
        self.assertIn("operation_record", rows.truncated_sources)
        self.assertIn("study_time_log", rows.truncated_sources)
        self.assertEqual(rows.source_counts["learning_process_event"], 2)
        self.assertEqual(rows.source_counts["operation_record"], 2)
        self.assertEqual(rows.source_counts["study_time_log"], 2)
        status = build_course_status(
            COURSE, [], CAPTURED, 30,
            source_counts=rows.source_counts, truncated_sources=rows.truncated_sources,
            study_time_days=rows.study_time_days, study_time_seconds=rows.study_time_seconds,
        )
        self.assertTrue(status.truncated)
        self.assertIn("learning_process_event", status.truncated_sources)
        self.assertNotEqual(status.evidence_version, status_empty.evidence_version)
        by_id = {source.id: source for source in status.sources}
        self.assertTrue(by_id["learning_process_event"].truncated)
        self.assertEqual(status.source_counts["learning_process_event"], 2)

    async def test_missing_uid_and_unmapped_rows_do_not_crash_or_leak(self):
        # 缺节点名的附件/事件仍计入课程级 source_counts，但不能冒充任何小节证据。
        self.session.add_all([
            LearningProcessEvent(
                stu_id=7, course_id=1, kg_id=6, kg_node_name=None, kg_node_uid=None,
                source_type="study", event_type="question_opened", client_event_id="u-none",
                occurred_at=CAPTURED),
            PersonalKgAttachment(
                id=10, owner_id=7, is_public=False, course_id=1, base_graph_id=6,
                base_node_uid=None, base_node_name="", material_graph_id=9,
                entity_text="无节点资料", status="confirmed", confirmed_at=CAPTURED),
        ])
        self.session.commit()
        rows = await _load_evidence_rows(self.db, 7, COURSE)
        self.assertEqual(rows.source_counts["learning_process_event"], 1)
        self.assertEqual(rows.source_counts["personal_kg_attachment"], 1)
        evidence, flags, _ = _section_evidence(
            rows, {"uid": SECTION_UID, "name": NODE}, None, [], CAPTURED, 30,
        )
        self.assertEqual(evidence.process_event_total, 0)
        self.assertEqual(evidence.personal_evidence_total, 0)
        # 有课程级来源但无该节来源：该节仍为缺记录；整课 has_records 由 source_counts 兜底。
        self.assertTrue(flags.missing_records)
        status = build_course_status(
            COURSE, [ChapterStatus(chapter_uid="c", chapter_name="章", sections=[])],
            CAPTURED, 30, source_counts=rows.source_counts,
        )
        self.assertTrue(status.learner.has_records)


if __name__ == "__main__":
    unittest.main()
