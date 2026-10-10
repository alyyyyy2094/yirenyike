"""EvaluationAnalysisService / material_service 回归：AI 助学建议 upsert 契约、资料清单过滤与删除语义（切片删除 mock，不碰真实文件/JSONB 路径）。不用本机业务数据。"""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import BigInteger, Integer, MetaData, create_engine
from sqlalchemy.orm import Session

from app.models.evaluation_analysis import EvaluationAnalysis
from app.models.source_document import SourceDocument
from app.services.evaluation_service import EvaluationAnalysisService
from app.services import material_service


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
    _create_table(engine, EvaluationAnalysis)
    _create_table(engine, SourceDocument)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
    )


class EvaluationServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = EvaluationAnalysisService()

    async def asyncTearDown(self):
        self.session.close()

    async def test_upsert_inserts_then_updates_same_row(self):
        first = await self.svc.upsert_ai_analysis(1, "第一版建议", self.db)
        self.assertEqual(first.publisher_name, "AI")
        self.assertIsNone(first.publisher_id)

        second = await self.svc.upsert_ai_analysis(1, "第二版建议", self.db)
        self.assertEqual(second.ea_id, first.ea_id)          # 同学生同发布者 = 更新同一行
        rows = self.session.query(EvaluationAnalysis).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].ea_description, "第二版建议")

        # 学生隔离：另一学生各自一条
        await self.svc.upsert_ai_analysis(2, "他人建议", self.db)
        self.assertEqual(len(self.session.query(EvaluationAnalysis).all()), 2)

    async def test_get_returns_none_for_missing(self):
        self.assertIsNone(await self.svc.get_ai_analysis(42, self.db))
        await self.svc.upsert_ai_analysis(1, "建议", self.db)
        got = await self.svc.get_ai_analysis(1, self.db)
        self.assertEqual(got.ea_description, "建议")


class MaterialServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(SourceDocument(kg_graph_id=7, filename="笔记A.md", content="# 笔记A"))
        self.session.add(SourceDocument(kg_graph_id=8, filename="笔记B.md", content="# 笔记B"))
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()

    async def test_list_materials_filter_and_order(self):
        all_rows = await material_service.list_materials(self.db)
        self.assertEqual({r.filename for r in all_rows}, {"笔记A.md", "笔记B.md"})
        # 按基准图过滤
        only7 = await material_service.list_materials(self.db, kg_graph_id=7)
        self.assertEqual([r.filename for r in only7], ["笔记A.md"])

    async def test_get_material(self):
        row = self.session.query(SourceDocument).first()
        got = await material_service.get_material(self.db, row.id)
        self.assertEqual(got.filename, row.filename)
        self.assertIsNone(await material_service.get_material(self.db, 999))

    async def test_delete_material_removes_archive_and_counts_chunks(self):
        row = self.session.query(SourceDocument).filter_by(filename="笔记A.md").one()
        with patch.object(
            material_service, "delete_chunks_for_source", new=AsyncMock(return_value=5),
        ) as fake_delete:
            result = await material_service.delete_material(self.db, row.id)

        self.assertEqual(result, {"id": row.id, "deleted_chunks": 5})
        fake_delete.assert_awaited_once_with(self.db, 7, "笔记A.md")  # 切片删除按 (图, 文件名) 对齐
        self.assertIsNone(self.session.query(SourceDocument).filter_by(id=row.id).first())

        # 不存在的资料返回 None（零副作用）
        self.assertIsNone(await material_service.delete_material(self.db, 999))


if __name__ == "__main__":
    unittest.main()
