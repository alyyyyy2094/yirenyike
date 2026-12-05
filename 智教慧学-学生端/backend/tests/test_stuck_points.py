"""卡点真实内存SQL、API隔离、图谱核对与迁移回归，无模型调用。"""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
import test_mastery_batch
import httpx
from sqlalchemy import inspect, create_engine
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import Student, KgGraph, StuckPoint


class ApiSqlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as conn:
            for model in (Student, KgGraph, StuckPoint):
                model.__table__.create(conn)
        self.session = Session(self.engine, expire_on_commit=False)
        db = self.session
        db.add_all([Student(stu_id=7, stu_name="甲", stu_email="a@test", stu_pwd="unused"),
                    Student(stu_id=8, stu_name="乙", stu_email="b@test", stu_pwd="unused"),
                    KgGraph(is_public=True, id=12, graph_name="g", original_filename="test", status="completed"),
                    KgGraph(is_public=True, id=13, graph_name="other", original_filename="test", status="completed"),
                    KgGraph(is_public=True, id=14, graph_name="pending", original_filename="test", status="pending")])
        db.commit()
        self.student = 7
        async def user_override():
            return {"id": self.student, "user_type": "student"}
        async def db_override():
            # 只适配异步调用形式，所有SQL/提交/刷新实际由SQLite执行。
            yield SimpleNamespace(add=self.session.add,
                scalar=AsyncMock(side_effect=self.session.scalar), execute=AsyncMock(side_effect=self.session.execute),
                commit=AsyncMock(side_effect=self.session.commit), refresh=AsyncMock(side_effect=self.session.refresh),
                delete=AsyncMock(side_effect=self.session.delete))
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = user_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    async def create(self, **fields):
        return await self.client.post("/api/stuck-points", json={"confirmed": True, "description": "栈顶操作困惑", **fields})

    async def test_lifecycle_and_student_isolation(self):
        response = await self.create(evidence="提问原文", source="chat")
        self.assertEqual(response.status_code, 201)
        item = response.json()
        self.assertIsNone(item["kg_id"])
        self.assertIsNone(item["kg_node_uid"])
        self.assertNotIn("stu_id", item)
        url = f"/api/stuck-points/{item['id']}"
        self.student = 8
        self.assertEqual((await self.client.get("/api/stuck-points")).json(), {"total": 0, "items": []})
        self.assertEqual((await self.client.patch(url, json={"status": "resolved"})).status_code, 404)
        self.assertEqual((await self.client.delete(url)).status_code, 404)
        self.student = 7
        first = (await self.client.patch(url, json={"status": "resolved", "description": "已经理解"})).json()
        self.assertEqual(first["status"], "resolved")
        self.assertIsNotNone(first["resolved_at"])
        repeated = (await self.client.patch(url, json={"status": "resolved"})).json()
        self.assertEqual(repeated["resolved_at"], first["resolved_at"])
        self.assertEqual((await self.client.get("/api/stuck-points?status=open")).json()["total"], 0)
        reopened = (await self.client.patch(url, json={"status": "open", "evidence": ""})).json()
        self.assertIsNone(reopened["resolved_at"])
        self.assertEqual(reopened["created_at"], item["created_at"])
        self.assertEqual((await self.client.delete(url)).status_code, 204)
        self.assertEqual((await self.client.delete(url)).status_code, 404)

    async def test_unified_mapping_routes_and_mainline_alias(self):
        from app.models.consolidation import StuckPoint as MainlinePoint
        self.assertIs(MainlinePoint, StuckPoint)
        registered = []
        for route in app.routes:
            if getattr(route, "path", "").startswith("/api/stuck-points"):
                registered.extend((method, route.path) for method in route.methods)
        self.assertEqual(len(registered), len(set(registered)))
        with patch("app.services.stuck_point_service.StuckPointService.resolve_node",
                   new=AsyncMock(return_value=("栈", "uid"))):
            item = (await self.create(kg_id=12, kg_node_name="栈", source="review")).json()
        self.assertEqual(item["node_name"], item["kg_node_name"])
        response = await self.client.put(f"/api/stuck-points/{item['id']}", json={"status": "resolved"})
        self.assertIsNotNone(response.json()["resolved_at"])
        self.assertEqual((await self.client.get("/api/stuck-points?kg_node_name=队列")).json()["total"], 0)
        self.assertEqual((await self.create(kg_id=12, kg_node_name="队列", node_name="栈")).status_code, 422)

    async def test_confirmation_and_validation(self):
        for fields in [{"confirmed": False}, {"description": "   "}, {"stu_id": 8},
                       {"kg_node_uid": "fake"}, {"kg_id": 12}, {"node_name": "栈"}]:
            self.assertEqual((await self.create(**fields)).status_code, 422)
        self.assertEqual((await self.client.post("/api/stuck-points", json={"description": "困惑"})).status_code, 422)
        item = (await self.create()).json()
        for data in [{}, {"description": None}, {"status": None}, {"evidence": None}, {"status": "other"}, {"kg_id": 13}]:
            self.assertEqual((await self.client.patch(f"/api/stuck-points/{item['id']}", json=data)).status_code, 422)
        for query in ["limit=0", "offset=-1", "status=other", "kg_id=0"]:
            self.assertEqual((await self.client.get("/api/stuck-points?" + query)).status_code, 422)

    async def test_requires_login_for_all_operations(self):
        app.dependency_overrides.pop(get_current_user)
        for method, path, data in [("GET", "", None), ("POST", "", {"confirmed": True, "description": "困惑"}),
                                   ("PATCH", "/1", {"status": "resolved"}), ("DELETE", "/1", None)]:
            response = await self.client.request(method, "/api/stuck-points" + path, json=data)
            self.assertIn(response.status_code, (401, 403))

    async def test_linked_node_uses_graph_output_and_filters(self):
        def upstream(req):
            self.assertEqual(req.url.params["graph_name"], "g")
            return httpx.Response(200, json={"nodes": [{"name": "栈", "uid": "00000000-0000-0000-0000-000000000001"}]})
        fake_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        with patch("app.services.kg_node.httpx.AsyncClient", return_value=fake_client):
            response = await self.create(kg_id=12, node_name="栈")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["kg_node_uid"], "00000000-0000-0000-0000-000000000001")
        await self.create()
        filtered = (await self.client.get("/api/stuck-points?kg_id=12&limit=1")).json()
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["node_name"], "栈")
        self.assertEqual((await self.client.get("/api/stuck-points?kg_id=13")).json()["total"], 0)
        paged = (await self.client.get("/api/stuck-points?limit=1&offset=1")).json()
        self.assertEqual(paged["total"], 2)
        self.assertEqual(len(paged["items"]), 1)

    async def test_node_mismatch_and_upstream_failure_do_not_save(self):
        self.assertEqual((await self.create(kg_id=99, node_name="栈")).status_code, 404)
        self.assertEqual((await self.create(kg_id=14, node_name="栈")).status_code, 409)
        for body, expected in [({"nodes": [{"name": "队列"}]}, 422),
                               ({"nodes": [{"name": "栈"}, {"name": "栈"}]}, 409),
                               ({"nodes": [{"name": "栈"}]}, 409), ({}, 503)]:
            fake = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=body)))
            with patch("app.services.kg_node.httpx.AsyncClient", return_value=fake):
                self.assertEqual((await self.create(kg_id=12, node_name="栈")).status_code, expected)
        def unavailable(req):
            raise httpx.ConnectError("内部连接细节", request=req)
        fake = httpx.AsyncClient(transport=httpx.MockTransport(unavailable))
        with patch("app.services.kg_node.httpx.AsyncClient", return_value=fake):
            response = await self.create(kg_id=12, node_name="栈")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("内部连接细节", response.text)
        self.assertEqual((await self.client.get("/api/stuck-points")).json()["total"], 0)


class MigrationTests(unittest.TestCase):
    def test_revision_chain_has_unique_single_head(self):
        import ast
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        migrations = Path(__file__).resolve().parents[1] / "alembic"
        revisions = []
        for path in (migrations / "versions").glob("*.py"):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                targets = node.targets if isinstance(node, ast.Assign) else (
                    [node.target] if isinstance(node, ast.AnnAssign) else []
                )
                if any(isinstance(target, ast.Name) and target.id == "revision" for target in targets):
                    revisions.append(ast.literal_eval(node.value))
        self.assertEqual(len(revisions), len(set(revisions)), "迁移revision必须唯一")
        config = Config()
        config.set_main_option("script_location", str(migrations))
        scripts = ScriptDirectory.from_config(config)
        self.assertEqual(len(scripts.get_heads()), 1)
        self.assertEqual(scripts.get_revision("059").down_revision, "058")
        self.assertEqual(scripts.get_revision("058").down_revision, "057")
        self.assertEqual(scripts.get_revision("057").down_revision, "056")
        self.assertEqual(scripts.get_revision("056").down_revision, "055")
        self.assertEqual(scripts.get_revision("055").down_revision, "054")
        self.assertEqual(scripts.get_revision("054").down_revision, "053")
        self.assertEqual(scripts.get_revision("053").down_revision, "052")
        self.assertEqual(scripts.get_revision("052").down_revision, "051")
        self.assertEqual(scripts.get_revision("051").down_revision, "050")
        self.assertEqual(scripts.get_revision("050").down_revision, "049")
        self.assertEqual(scripts.get_revision("049").down_revision, "048")
        self.assertEqual(scripts.get_revision("047").down_revision, "046")
        self.assertEqual(scripts.get_revision("046").down_revision, "045")
        self.assertEqual(scripts.get_revision("045").down_revision, "044")
        self.assertEqual(scripts.get_revision("043").down_revision, "042")
        self.assertEqual(scripts.get_revision("044").down_revision, "043")
        self.assertEqual(scripts.get_revision("042").down_revision, "041")
        self.assertEqual(scripts.get_revision("041").down_revision, "040")
        self.assertEqual(scripts.get_revision("031").down_revision, "030")
        self.assertEqual(scripts.get_revision("030").down_revision, "029")
        self.assertEqual(scripts.get_revision("029").down_revision, "028")
        self.assertEqual(scripts.get_revision("013").down_revision, "012")
        self.assertEqual(scripts.get_revision("023").down_revision, "022")
        self.assertEqual(scripts.get_revision("022").down_revision, "021")
        self.assertEqual(scripts.get_revision("012").down_revision, "011")
        self.assertEqual(scripts.get_revision("011").down_revision, "010")
        self.assertEqual(scripts.get_revision("010").down_revision, "009")
        self.assertEqual(scripts.get_revision("009").down_revision, "008")
        self.assertEqual(scripts.get_revision("008").down_revision, "007")
        self.assertEqual(scripts.get_revision("007").down_revision, "006")
        self.assertEqual(scripts.get_revision("006").down_revision, "005")
        self.assertEqual(scripts.get_revision("005").down_revision, "004")
        self.assertEqual(len(list(scripts.walk_revisions())), len(revisions))

    def test_postgres_upgrade_sql_keeps_mainline_table(self):
        import io
        path = Path(__file__).resolve().parents[1] / "alembic/versions/022_unify_stuck_points.py"
        spec = importlib.util.spec_from_file_location("stuck_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        output = io.StringIO()
        context = MigrationContext.configure(dialect_name="postgresql", opts={
            "as_sql": True, "output_buffer": output})
        with Operations.context(context):
            migration.upgrade()
        sql = output.getvalue()
        self.assertNotIn("CREATE TABLE stuck_points", sql)
        self.assertIn("ADD COLUMN kg_node_uid", sql)
        self.assertIn("ON DELETE SET NULL", sql)
        self.assertIn("ON DELETE CASCADE", sql)
        self.assertIn("AT TIME ZONE 'UTC'", sql)
