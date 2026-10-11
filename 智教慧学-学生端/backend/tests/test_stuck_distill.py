"""卡点归并（stuck distill）回归：预览分组/越权整组拒绝/确认执行落库；ai 归并解析容错。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.consolidation import StuckPoint
from app.services.consolidation_service import StuckPointService


class DistillServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        StuckPoint.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            scalars=AsyncMock(side_effect=self.session.scalars),
            add=self.session.add,
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add_point(self, pid, node, desc, student=7, status="open"):
        self.session.add(StuckPoint(id=pid, stu_id=student, kg_id=12, kg_node_name=node,
                                    description=desc, evidence="证据", status=status, source="chat",
                                    created_at=datetime(2026, 10, 9)))
        self.session.commit()

    async def test_distill_groups_only_same_node_pairs(self):
        self.add_point(1, "B树", "a")
        self.add_point(2, "B树", "b")
        self.add_point(3, "栈", "c")  # 单条不成组
        self.add_point(4, None, "d")  # 未挂接跳过
        groups = await StuckPointService().distill_groups(7, self.db)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["kg_node_name"], "B树")
        self.assertEqual([c["id"] for c in groups[0]["cards"]], [1, 2])

    async def test_confirm_resolves_and_creates(self):
        self.add_point(1, "B树", "a")
        self.add_point(2, "B树", "b")
        self.session.commit()
        stats = await StuckPointService().distill_confirm(7, self.db, [{
            "kg_node_name": "B树", "merged_description": "归并后的卡点",
            "merged_evidence": "证据", "source_ids": [1, 2],
        }])
        self.assertEqual(stats, {"groups_merged": 1, "cards_resolved": 2})
        rows = list(self.session.query(StuckPoint).order_by(StuckPoint.id).all())
        self.assertEqual(rows[0].status, "resolved")
        self.assertEqual(rows[1].status, "resolved")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2].description, "归并后的卡点")
        self.assertEqual(rows[2].status, "open")
        self.assertEqual(rows[2].kg_node_name, "B树")

    async def test_confirm_rejects_foreign_or_resolved_ids(self):
        self.add_point(1, "B树", "a")
        self.add_point(2, "B树", "b", student=8)  # 别人的
        self.session.commit()
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as error:
            await StuckPointService().distill_confirm(7, self.db, [{
                "kg_node_name": "B树", "merged_description": "x", "source_ids": [1, 2]}])
        self.assertEqual(error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as error:
            await StuckPointService().distill_confirm(7, self.db, [{
                "kg_node_name": "B树", "merged_description": "x", "source_ids": [1]}])
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(self.session.get(StuckPoint, 1).status, "open")

    async def test_same_name_other_graph_uid_and_overlapping_groups_rejected(self):
        from fastapi import HTTPException
        self.add_point(1, "B树", "a")
        self.add_point(2, "B树", "b")
        row = self.session.get(StuckPoint, 2)
        item = {"kg_node_name": "B树", "merged_description": "合并", "merged_evidence": "", "source_ids": [1, 2]}
        for field, value in [("kg_id", 13), ("kg_node_uid", "other"), ("status", "resolved")]:
            setattr(row, field, value)
            if field == "status": row.resolved_at = datetime(2026, 10, 9)
            self.session.commit()
            with self.assertRaises(HTTPException):
                await StuckPointService().distill_confirm(7, self.db, [item])
            self.assertEqual(self.session.get(StuckPoint, 1).status, "open")
            setattr(row, field, 12 if field == "kg_id" else None if field == "kg_node_uid" else "open")
            row.resolved_at = None
            self.session.commit()
        with self.assertRaises(HTTPException):
            await StuckPointService().distill_confirm(7, self.db, [item, item])
        self.assertEqual(self.session.get(StuckPoint, 1).status, "open")


class DistillApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def _ai_client(self, captured, merged):
        resp = MagicMock()
        resp.json.return_value = {"merged": merged}

        async def post(*args, **kwargs):
            captured.append(kwargs.get("json"))
            return resp

        client = MagicMock()
        client.post = post
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=client)
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    async def test_preview_forwards_groups_and_maps_result(self):
        groups = [{
            "kg_node_name": "B树", "kg_id": 12,
            "cards": [{"id": 1, "description": "a", "evidence": "e1"}, {"id": 2, "description": "b", "evidence": "e2"}],
        }]
        captured = []
        with patch.object(StuckPointService, "distill_groups", new=AsyncMock(return_value=groups)), \
             patch("app.api.consolidation.httpx.AsyncClient", return_value=self._ai_client(
                 captured, [{"kg_node_name": "B树", "merged_description": "m", "merged_evidence": "e"}])):
            resp = await self.client.post("/api/stuck-points/distill/preview")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["group_count"], 1)
        self.assertEqual(body["previews"][0]["source_ids"], [1, 2])
        self.assertEqual(captured[-1]["groups"][0]["kg_node_name"], "B树")

    async def test_preview_drops_unknown_node_names(self):
        groups = [{"kg_node_name": "B树", "kg_id": 12, "cards": [{"id": 1, "description": "a", "evidence": ""}]}]
        captured = []
        with patch.object(StuckPointService, "distill_groups", new=AsyncMock(return_value=groups)), \
             patch("app.api.consolidation.httpx.AsyncClient", return_value=self._ai_client(
                 captured, [{"kg_node_name": "编造的知识点", "merged_description": "m"}])):
            resp = await self.client.post("/api/stuck-points/distill/preview")
        self.assertEqual(resp.json()["previews"], [])


if __name__ == "__main__":
    unittest.main()
