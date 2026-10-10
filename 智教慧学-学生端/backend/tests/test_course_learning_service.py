"""CourseService / LearningService 回归：课程 CRUD、两级掌握度 set+get 的 upsert 契约。不用本机业务数据。"""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import BigInteger, Integer, MetaData, create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.schemas.course import CourseCreate, CourseUpdate
from app.schemas.learning import StudentCourseMasteryCreate, StudentKnowledgeMasteryCreate
from app.services.course_service import CourseService
from app.services.learning_service import LearningService


def _create_table(engine, model):
    """BigInteger 单主键在 SQLite 不自增（rowid 别名仅认 INTEGER PRIMARY KEY）；
    用改过列类型的表副本建表，ORM 按表名映射 DML 不受影响（服务插入不显式给 id）"""
    meta = MetaData()
    t = model.__table__.to_metadata(meta)
    # 副本剥离外键（引用表不在测试库，SQLite 默认也不强制外键）
    for fk in list(t.foreign_key_constraints):
        t.constraints.discard(fk)
        for col_fk in fk.elements:
            col_fk.parent.constraints.discard(col_fk)
    for col in t.primary_key.columns:
        if isinstance(col.type, BigInteger):
            col.type = Integer()
    t.create(engine)


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    _create_table(engine, Course)
    StudentCourseMastery.__table__.create(engine)
    StudentKnowledgeMastery.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
    )


class CourseServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = CourseService()

    async def asyncTearDown(self):
        self.session.close()

    async def test_create_get_list_update_delete(self):
        created = await self.svc.create_course(
            CourseCreate(course_name="数据结构", course_description="单科", kg_id=7), self.db,
        )
        self.assertEqual(created.course_name, "数据结构")
        self.assertEqual(created.kg_id, 7)

        got = await self.svc.get_course_by_id(created.course_id, self.db)
        self.assertEqual(got.course_description, "单科")
        self.assertIsNone(await self.svc.get_course_by_id(999, self.db))

        await self.svc.create_course(CourseCreate(course_name="第二门"), self.db)
        self.assertEqual(len(await self.svc.list_courses(self.db)), 2)

        updated = await self.svc.update_course(
            created.course_id, CourseUpdate(course_description="改过的描述"), self.db,
        )
        self.assertEqual(updated.course_description, "改过的描述")
        self.assertEqual(updated.course_name, "数据结构")     # 未传字段不动

        self.assertTrue(await self.svc.delete_course(created.course_id, self.db))
        self.assertFalse(await self.svc.delete_course(created.course_id, self.db))  # 二次删除不存在
        self.assertEqual(len(await self.svc.list_courses(self.db)), 1)


class LearningServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = LearningService()

    async def asyncTearDown(self):
        self.session.close()

    async def test_course_mastery_upsert_and_list(self):
        data = StudentCourseMasteryCreate(course_id=1, course_degree=2.5)
        first = await self.svc.set_course_mastery(1, data, self.db)
        self.assertEqual(first.course_degree, 2.5)

        # 同键再写为更新而非新增
        await self.svc.set_course_mastery(1, StudentCourseMasteryCreate(course_id=1, course_degree=4.0), self.db)
        rows = await self.svc.get_student_course_mastery(1, self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].course_degree, 4.0)

    async def test_knowledge_mastery_upsert_scoped_by_node(self):
        await self.svc.set_knowledge_mastery(
            1, StudentKnowledgeMasteryCreate(course_id=1, kg_node_name="链表", kg_degree=1.0), self.db)
        await self.svc.set_knowledge_mastery(
            1, StudentKnowledgeMasteryCreate(course_id=1, kg_node_name="栈", kg_degree=3.0), self.db)
        # 同节点覆写
        await self.svc.set_knowledge_mastery(
            1, StudentKnowledgeMasteryCreate(course_id=1, kg_node_name="链表", kg_degree=2.0), self.db)

        rows = {r.kg_node_name: r.kg_degree for r in await self.svc.get_student_knowledge_mastery(1, self.db)}
        self.assertEqual(rows, {"链表": 2.0, "栈": 3.0})

        # 学生隔离：学生 2 看不到学生 1 的记录
        self.assertEqual(await self.svc.get_student_knowledge_mastery(2, self.db), [])


if __name__ == "__main__":
    unittest.main()
