"""PR3 个人资料挂接与个人状态：确认制、逐字引文、UID 优先与跨账号隔离。"""
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.account_scope import actor_id
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.course import Course
from app.models.document_chunk import DocumentChunkRow
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.mistake_pattern import MistakePattern
from app.models.personal_attachment import PersonalKgAttachment
from app.models.source_document import SourceDocument
from app.models.stuck_point import StuckPoint
from app.services import personal_attach_service
from app.services.personal_state_service import PersonalStateService
from app.services.course_scope import ScopeNodes
from app.services.kg_identity import GraphIdentityIndex
from app.services.teaching_runtime.p4.coordinator import CoordinatorError, validate_decision
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.state import add_evidence, empty_state
from app.api.kg_gateway import _resolve_merge_target
from fastapi import HTTPException


def async_db(session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        flush=AsyncMock(side_effect=session.flush),
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
    )


def _graph_data():
    return {
        "nodes": [
            {"id": "bfs", "uid": "u-bfs", "name": "广度优先搜索", "type": "Algorithm"},
            {"id": "queue", "uid": "u-queue", "name": "队列", "type": "DataStructure"},
            {"id": "quick", "uid": "u-quick", "name": "快速排序", "type": "Algorithm"},
        ],
        "edges": [],
    }


class PersonalAttachTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (
            KgGraph, Course, SourceDocument, DocumentChunkRow,
            PersonalKgAttachment, ExerciseRecord, MistakePattern, StuckPoint,
        ):
            model.__table__.create(self.engine)
        with Session(self.engine) as db:
            db.add(KgGraph(id=6, graph_name="base", original_filename="教材.md",
                           status="completed", is_public=True, scope="base",
                           owner_id=None, course_id=None))
            db.add(KgGraph(id=7, graph_name="private_a", original_filename="a.md",
                           status="completed", is_public=False, scope="material",
                           owner_id=66, course_id=1))
            db.add(KgGraph(id=8, graph_name="private_b", original_filename="b.md",
                           status="completed", is_public=False, scope="material",
                           owner_id=67, course_id=1))
            db.add(Course(course_id=1, course_name="数据结构", kg_id=6, is_public=True))
            db.add(SourceDocument(id=10, kg_graph_id=7, filename="a.md", owner_id=66,
                                  is_public=False, content="# 我的笔记\n广度优先搜索用队列"))
            db.add(SourceDocument(id=11, kg_graph_id=8, filename="b.md", owner_id=67,
                                  is_public=False, content="私有 B"))
            db.add(DocumentChunkRow(id=101, kg_graph_id=7, owner_id=66, chunk_text="广度优先搜索用队列保存待访问节点，队首先出。",
                                    chunk_metadata={"source": "a.md"}))
            db.add(DocumentChunkRow(id=102, kg_graph_id=8, owner_id=67, chunk_text="B 的资料：广度优先搜索",
                                    chunk_metadata={"source": "b.md"}))
            db.add(ExerciseRecord(do_id=1, question_id=1, stu_id=66, kg_id=6, course_id=1,
                                  kg_node_name="排队旧名", kg_node_uid="u-queue", do_stu_answer="错",
                                  do_isTrue=False, do_score=0.0, question_difficulty=1))
            db.add(MistakePattern(id=1, stu_id=66, course_id=1, kg_id=6, kg_node_uid="u-queue",
                                  kg_node_name="队列", description="误区", suggestion="", evidence=""))
            db.add(StuckPoint(id=1, stu_id=66, kg_id=6, kg_node_uid="u-queue",
                              kg_node_name="队列", description="卡点", evidence=""))
            db.commit()
        self.uid = 66
        app.dependency_overrides[get_current_user] = lambda: {"id": self.uid, "user_type": "student"}
        async def db_dependency():
            with Session(self.engine) as session:
                yield async_db(session)
        app.dependency_overrides[get_db] = db_dependency
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.engine.dispose()

    @asynccontextmanager
    async def session_factory(self):
        with Session(self.engine) as session:
            yield async_db(session)

    async def test_suggest_only_creates_suggested_with_verbatim_quote(self):
        token = actor_id.set(66)
        try:
            with patch("app.services.personal_attach_service.load_scope",
                       new=AsyncMock(return_value=(SimpleNamespace(course_id=1, kg_id=6), _graph_data(),
                                                   ScopeNodes(GraphIdentityIndex(_graph_data()["nodes"]))))):
                with Session(self.engine) as session:
                    rows = await personal_attach_service.suggest_for_material(async_db(session), 66, 10)
        finally:
            actor_id.reset(token)
        self.assertTrue(rows)
        bfs = next(row for row in rows if row["base_node_name"] == "广度优先搜索")
        self.assertEqual(bfs["status"], "suggested")
        self.assertIn(bfs["quote"], "广度优先搜索用队列保存待访问节点，队首先出。")
        with Session(self.engine) as db:
            stored = db.scalars(select(PersonalKgAttachment)).all()
            self.assertTrue(all(row.status == "suggested" for row in stored))
            self.assertFalse(any(row.status == "confirmed" for row in stored))

    async def test_confirm_reject_cross_account_and_delete_stale(self):
        with Session(self.engine) as db:
            candidate = PersonalKgAttachment(
                owner_id=66, is_public=False, course_id=1, base_graph_id=6,
                base_node_uid="u-bfs", base_node_name="广度优先搜索",
                material_graph_id=7, source_document_id=10, chunk_id="101",
                entity_text="广度优先搜索", quote="广度优先搜索用队列保存待访问节点，队首先出。",
                match_type="exact_name", match_score=1.0, status="suggested",
            )
            db.add(candidate)
            db.commit()
            cid = candidate.id
        self.uid = 67
        self.assertEqual((await self.client.post(f"/api/materials/attachments/{cid}/confirm")).status_code, 404)
        self.assertEqual((await self.client.post(f"/api/materials/attachments/{cid}/reject")).status_code, 404)
        self.uid = 66
        with patch("app.services.personal_attach_service._standard_graph",
                   new=AsyncMock(return_value=_graph_data())):
            resp = await self.client.post(f"/api/materials/attachments/{cid}/confirm", json={})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["item"]["status"], "confirmed")
        # 删除资料后挂接失效且列表不再展示为已挂接
        resp = await self.client.delete("/api/materials/10")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["stale_attachments"], 1)
        with Session(self.engine) as db:
            row = db.get(PersonalKgAttachment, cid)
            self.assertEqual(row.status, "stale")
        listed = (await self.client.get("/api/materials/attachments")).json()
        self.assertEqual(listed["items"][0]["status"], "stale")

    async def test_merge_target_only_own_private_prefers_material(self):
        with Session(self.engine) as db:
            db.add(KgGraph(id=12, graph_name="private_base_66", original_filename="base.md",
                           status="completed", is_public=False, scope="base",
                           owner_id=66, course_id=1))
            db.commit()
        token = actor_id.set(66)
        try:
            with Session(self.engine) as db:
                target = await _resolve_merge_target(async_db(db), {"id": 66}, None)
            self.assertEqual(target.id, 7)
            for explicit in (6, 8):
                with Session(self.engine) as db:
                    with self.assertRaises(HTTPException) as ctx:
                        await _resolve_merge_target(async_db(db), {"id": 66}, explicit)
                self.assertEqual(ctx.exception.status_code, 404)
        finally:
            actor_id.reset(token)
        token = actor_id.set(67)
        try:
            with Session(self.engine) as db:
                with self.assertRaises(HTTPException):
                    await _resolve_merge_target(async_db(db), {"id": 67}, 7)
        finally:
            actor_id.reset(token)

    async def test_wrong_state_uid_priority_and_pack_personal_limit(self):
        service = PersonalStateService()
        with Session(self.engine) as db:
            stats = await service.wrong_node_stats(
                async_db(db), 66, 1, graph_data=_graph_data(), kg_id=6,
            )
        # 旧名字“排队旧名”不会按名误挂；UID 优先挂到队列
        self.assertIn("u-queue", stats)
        queue = stats["u-queue"]
        self.assertEqual((queue["wrong_count"], queue["mistake_active"], queue["stuck_open"]), (1, 1, 1))
        self.assertNotIn("u-bfs", stats)
        # 跨账号：67 看不到 66 的统计
        with Session(self.engine) as db:
            other = await service.wrong_node_stats(
                async_db(db), 67, 1, graph_data=_graph_data(), kg_id=6,
            )
        self.assertEqual(other, {})
        with Session(self.engine) as db:
            db.add(PersonalKgAttachment(
                owner_id=66, is_public=False, course_id=1, base_graph_id=6,
                base_node_uid="u-bfs", base_node_name="广度优先搜索",
                material_graph_id=7, source_document_id=10, chunk_id="101",
                entity_text="广度优先搜索", quote="广度优先搜索用队列保存待访问节点，队首先出。",
                match_type="exact_name", match_score=1.0, status="confirmed",
            ))
            db.add(PersonalKgAttachment(
                owner_id=66, is_public=False, course_id=1, base_graph_id=6,
                base_node_uid="u-queue", base_node_name="队列",
                material_graph_id=7, source_document_id=10, chunk_id="101",
                entity_text="队列", quote="广度优先搜索用队列保存待访问节点，队首先出。",
                match_type="exact_name", match_score=1.0, status="confirmed",
            ))
            db.commit()
            pack = {"current": {"node_uid": "u-bfs", "node_name": "广度优先搜索"},
                    "prerequisites": [], "neighbors": [], "counterparts": []}
            personal = await service.personal_for_pack(
                async_db(db), 66, 1, pack, _graph_data(),
            )
        self.assertEqual(personal["status"], "ok")
        self.assertLessEqual(len(personal["attachments"]), 3)
        self.assertEqual(personal["attachments"][0]["filename"], "a.md")
        self.assertEqual(personal["attachments"][0]["quote"], "广度优先搜索用队列保存待访问节点，队首先出。")


class PersonalValidationTests(unittest.TestCase):
    def _pack(self, personal):
        return {
            "schema_version": "knowledge-pack.v1",
            "status": "ok",
            "course_id": 1,
            "graph": {"name": "base", "snapshot_version": "sha256:x", "stale": None},
            "current": {"node_uid": "u-bfs", "node_name": "广度优先搜索", "card": {"tier": "full", "summary": "按层遍历"}},
            "prerequisites": [], "neighbors": [], "counterparts": [],
            "allowed_actions": ["explain", "practice"],
            "evidence_refs": [{"id": "ev:1", "kind": "card_quote", "node_uid": "u-bfs",
                               "quote": "按层扩展", "chunk_id": "101"}],
            "personal": personal,
            "limits": {"max_json_bytes": 6144},
        }

    def _check(self, reply, personal):
        state = empty_state()
        add_evidence(state, kind="tool", ref="state-ev", summary="已有证据")
        decision = TeachingDecision.model_validate({
            "kind": "respond", "strategy": "explain", "reply": reply,
            "evidence_refs": ["ev:1"],
            "answer_basis": {"mode": "graph_verified", "note": ""},
        })
        validate_decision(
            decision, state=state, message="广度优先搜索怎么学",
            available_tool_names=set(),
            remaining={"model_calls": 3, "expert_calls": 1, "tool_calls": 4, "steps": 5},
            independent_check=False, knowledge_pack=self._pack(personal),
        )

    def test_personal_none_rejects_personal_claim(self):
        with self.assertRaises(CoordinatorError) as ctx:
            self._check("你的资料里说广度优先搜索用队列。", {"status": "none", "attachments": [], "wrong_nodes": []})
        self.assertIn("PERSONAL", str(ctx.exception))

    def test_personal_confirmed_quote_and_fabricated_quote(self):
        packed = {
            "status": "ok",
            "attachments": [{
                "node_uid": "u-bfs", "node_name": "广度优先搜索", "filename": "a.md",
                "quote": "广度优先搜索用队列保存待访问节点，队首先出。", "chunk_id": "101",
            }],
            "wrong_nodes": [{"node_uid": "u-queue", "node_name": "队列", "wrong_count": 1,
                             "mistake_active": 1, "stuck_open": 1}],
        }
        self._check(
            "教材：图的遍历按层扩展。你的资料（a.md）：“广度优先搜索用队列保存待访问节点，队首先出。”",
            packed,
        )
        with self.assertRaises(CoordinatorError) as ctx:
            self._check("你的资料（a.md）：“广度优先搜索不需要队列。”", packed)
        self.assertIn("PERSONAL", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
