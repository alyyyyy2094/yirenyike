"""SRL 反思：确定性反馈、记录读写和账号隔离。"""
import unittest

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, Student
from app.schemas.learning_personalization import ReflectionCreate
from app.services.learning_reflection import LearningReflectionService, feedback_for


class ReflectionFeedbackTests(unittest.TestCase):
    def test_complete_before_reflection_scores_full(self):
        feedback = feedback_for("before", "目标是弄懂 BFS 标记，先做一道小题，预计 15 分钟，最后独立验证。")
        self.assertEqual(feedback.score, 3)
        self.assertTrue(all(item.met for item in feedback.checklist))
        self.assertIn("开始后", feedback.next_prompt)

    def test_incomplete_during_reflection_points_missing_item(self):
        feedback = feedback_for("during", "我不会。")
        self.assertLessEqual(feedback.score, 1)
        self.assertTrue(any("预测" in item.item for item in feedback.checklist))
        self.assertIn("还缺", feedback.suggestion)

    def test_low_self_rating_reduces_score(self):
        text = "目标是弄懂 BFS，先看一个例子，最后独立做对。"
        self.assertEqual(feedback_for("before", text).score, 3)
        self.assertEqual(feedback_for("before", text, self_rating=1).score, 2)


class ReflectionServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="反思甲"),
                Student(stu_id=102, stu_name="反思乙"),
                Course(course_id=10, course_name="数据结构", kg_id=None, is_public=True),
            ])
            await db.commit()

    async def test_create_and_list_owner_only(self):
        async with self.sessions() as db:
            service = LearningReflectionService()
            saved = await service.create(db, 101, ReflectionCreate(
                course_id=10, phase="after", run_id="run-1",
                response="原来我错在把出队当标记，现在用入队时标记区分；还不确定空图。",
            ))
            self.assertEqual(saved.phase, "after")
            self.assertGreaterEqual(saved.feedback.score, 2)
            rows = await service.list(db, 101, 10)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].run_id, "run-1")
            self.assertEqual(await service.list(db, 102, 10), [])
            recent = await service.recent(db, 101, 10)
            self.assertEqual(recent[0].id, saved.id)


if __name__ == "__main__":
    unittest.main()
