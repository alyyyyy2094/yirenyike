"""仪表盘"为你推荐"加权抽题回归：真实内存 SQL（薄弱优先/冷启动中值降级/未做过滤）。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.question import Question
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.services.practice_service import PracticeService


def _make_service_db(session: Session):
    return SimpleNamespace(execute=AsyncMock(side_effect=session.execute),
                           scalars=AsyncMock(side_effect=session.scalars))


class RecommendQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for table in (Course.__table__, Question.__table__, ExerciseRecord.__table__, StudentKnowledgeMastery.__table__):
            table.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(Course(course_id=9, course_name="数据结构"))
        self.session.commit()
        self.db = _make_service_db(self.session)
        self.service = PracticeService()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add_question(self, qid: int, node: str | None):
        self.session.add(Question(
            question_id=qid, course_id=9, question_type="single_choice", question_difficulty=2,
            question_description=f"题{qid}", question_answer="A", kg_node_name=node,
        ))

    def add_mastery(self, student: int, node: str, degree: float):
        self.session.add(StudentKnowledgeMastery(
            stu_id=student, course_id=9, kg_node_name=node, kg_degree=degree, answered_count=4,
        ))

    async def pick_n(self, student: int, n: int) -> list[int]:
        """连续抽 n 次（不落做题记录，抽题池不变）"""
        picks = []
        for _ in range(n):
            q = await self.service.get_random_new_question(student, 9, self.db)
            self.assertIsNotNone(q)
            picks.append(q.question_id)
        return picks

    async def test_weak_node_preferred_statistically(self):
        # 栈（掌握度 0.5/5 归一 0.1，薄弱）与队列（4.0/5 归一 0.8，已掌握）各 10 道未做题
        for i in range(1, 11):
            self.add_question(i, "栈")
            self.add_question(100 + i, "队列")
        self.add_mastery(7, "栈", 0.5)
        self.add_mastery(7, "队列", 4.0)
        self.session.commit()
        picks = await self.pick_n(7, 300)
        weak = sum(1 for pid in picks if pid <= 100)
        # 薄弱知识点（权重 0.9×rand）应显著多于已掌握知识点（权重 0.2×rand）
        self.assertGreater(weak / len(picks), 0.7, f"薄弱占比过低: {weak}/{len(picks)}")

    async def test_zero_mastery_cold_start_still_random(self):
        # 冷启动：无任何掌握度记录 → 全部落中值，退化为纯随机但仍可抽题
        for i in range(1, 6):
            self.add_question(i, "栈")
            self.add_question(100 + i, "队列")
        self.session.commit()
        picks = await self.pick_n(7, 50)
        self.assertTrue(set(picks) <= set(range(1, 6)) | {100 + i for i in range(1, 6)})

    async def test_unlinked_and_unmastered_nodes_fall_to_neutral(self):
        # 未挂接题（node NULL）与无掌握度记录节点同样参与抽题（中值权重）
        self.add_question(1, None)
        self.add_question(2, "陌生知识点")
        self.add_question(3, "栈")
        self.add_mastery(7, "栈", 5.0)  # 已满掌握：weight 恒 0，应几乎抽不到
        self.session.commit()
        picks = await self.pick_n(7, 100)
        self.assertNotIn(3, picks)

    async def test_done_questions_excluded_and_empty_returns_none(self):
        self.add_question(1, "栈")
        self.session.add(ExerciseRecord(do_id=1, question_id=1, stu_id=7, course_id=9,
            kg_node_name="栈", do_stu_answer="A", do_isTrue=True))
        self.session.commit()
        q = await self.service.get_random_new_question(7, 9, self.db)
        self.assertIsNone(q)

    async def test_current_graph_filter_and_uid_conflict_neutral(self):
        self.session.get(Course, 9).kg_id = 7
        self.add_question(1, "栈")
        self.add_question(2, "队列")
        self.session.flush()
        self.session.get(Question, 1).kg_id = 8
        self.session.get(Question, 2).kg_id = 7
        self.session.get(Question, 2).kg_node_uid = "current"
        self.add_mastery(7, "队列", 5)
        self.session.flush()
        row = self.session.query(StudentKnowledgeMastery).one()
        row.kg_id, row.kg_node_uid = 7, "old"
        self.session.commit()
        self.assertEqual(set(await self.pick_n(7, 10)), {2})

    async def test_legacy_weight_is_neutral_for_uid_conflict_or_zero_count(self):
        self.add_question(1, "栈")
        self.add_question(2, "队列")
        self.add_mastery(7, "栈", 5)
        self.add_mastery(7, "队列", 5)
        self.session.flush()
        self.session.get(Question, 1).kg_node_uid = "current"
        rows = {r.kg_node_name: r for r in self.session.query(StudentKnowledgeMastery).all()}
        rows["栈"].kg_node_uid = "old"
        rows["队列"].answered_count = 0
        self.session.commit()
        # 权重改在 Python 侧计算：固定 random.random()=1 → 两个中值 0.5 同权，按题号打破同权
        with patch("app.services.practice_service.random.random", return_value=1.0):
            q = await self.service.get_random_new_question(7, 9, self.db)
        self.assertEqual(q.question_id, 1)


if __name__ == "__main__":
    unittest.main()
