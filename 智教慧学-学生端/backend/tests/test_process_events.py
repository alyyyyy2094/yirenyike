"""EP-1 过程事件与有效时间回归：白名单/幂等/隔离/限额/开关/有效时间封顶。"""
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.account_scope import actor_id
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.consolidation import UserPreference
from app.models.learning_process_event import LearningProcessEvent
from app.models.study_time import StudyTimeLog
from app.schemas.learning_process import ProcessEventIn
from app.services.insights_service import InsightsService
from app.services.learning_process_service import LearningProcessService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (LearningProcessEvent, UserPreference, StudyTimeLog):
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


def make_event(**overrides):
    base = dict(
        event_type="question_opened",
        client_event_id="evt-1",
        occurred_at=_utcnow(),
        source_type="practice",
        source_id="101",
        course_id=1,
        kg_id=2,
        kg_node_uid="uid-bfs",
        kg_node_name="广度优先搜索",
        payload={"question_id": 101},
    )
    base.update(overrides)
    return ProcessEventIn(**base)


class ProcessEventServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = LearningProcessService()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_whitelist_validation_and_idempotency(self):
        items = [
            make_event(client_event_id="e-ok"),
            make_event(client_event_id="e-ok"),  # 同批重复 → ignored
            make_event(client_event_id="e-bad-type", event_type="mouse_move"),
            make_event(client_event_id="e-bad-source", source_type="unknown"),
            make_event(client_event_id="x" * 65),
            make_event(client_event_id="e-big-payload", payload={"text": "x" * 1100}),
            make_event(client_event_id="e-long-words", payload={"own_words": "字" * 501}),
            make_event(client_event_id="e-future", occurred_at=_utcnow() + timedelta(minutes=6)),
        ]
        result = await self.svc.submit_events(7, self.db, items)
        self.assertEqual(result, {"accepted": 1, "ignored": 1, "rejected": 6})
        rows = self.session.query(LearningProcessEvent).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].stu_id, 7)
        self.assertEqual(rows[0].event_type, "question_opened")
        self.assertEqual(rows[0].payload, {"question_id": 101})
        # 跨批重复幂等 → ignored
        again = await self.svc.submit_events(7, self.db, [make_event(client_event_id="e-ok")])
        self.assertEqual(again, {"accepted": 0, "ignored": 1, "rejected": 0})
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 1)
        # 同 client_event_id 对另一学生独立
        other = await self.svc.submit_events(8, self.db, [make_event(client_event_id="e-ok")])
        self.assertEqual(other, {"accepted": 1, "ignored": 0, "rejected": 0})
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 2)

    async def test_payload_size_own_words_and_future_boundaries(self):
        # <=1024 字节、own_words<=500 字、未来<=5分钟接受；恰好边界
        ok = make_event(
            client_event_id="e-bound", event_type="misconception_feedback",
            occurred_at=_utcnow() + timedelta(minutes=4),
            payload={"choice": "other", "rule_ids": [], "own_words": "a" * 500},
        )
        result = await self.svc.submit_events(7, self.db, [ok])
        self.assertEqual(result["accepted"], 1)
        # 500 个汉字超过 1024 字节 payload 上限，同样拒绝（两个限制都成立才算合法）
        long_cn = make_event(
            client_event_id="e-cn", event_type="misconception_feedback",
            payload={"choice": "other", "rule_ids": [], "own_words": "字" * 500},
        )
        result = await self.svc.submit_events(7, self.db, [long_cn])
        self.assertEqual(result["rejected"], 1)
        too_big_just_over = make_event(
            client_event_id="e-size", event_type="misconception_feedback",
            payload={"choice": "other", "rule_ids": [], "own_words": "字" * 400},
        )
        self.assertGreater(
            len(json.dumps(too_big_just_over.payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
            1024,
        )
        result = await self.svc.submit_events(7, self.db, [too_big_just_over])
        self.assertEqual(result["rejected"], 1)

    async def test_payload_key_whitelist_and_own_words_only_for_other(self):
        items = [
            # 非白名单键：不放答案/原题/按键内容等任意字段
            make_event(client_event_id="p-extra", payload={"question_id": 1, "answer": "A"}),
            make_event(client_event_id="p-raw", event_type="answer_changed",
                       payload={"change_count": 1, "raw_key": "x"}),
            # own_words 只允许 misconception_feedback 且 choice=other
            make_event(client_event_id="p-words-open", event_type="misconception_feedback",
                       payload={"choice": "other", "rule_ids": [], "own_words": "我的想法"}),
            make_event(client_event_id="p-words-confirmed", event_type="misconception_feedback",
                       payload={"choice": "confirmed", "rule_ids": [], "own_words": "我的想法"}),
            make_event(client_event_id="p-words-question", payload={"own_words": "我的想法"}),
            make_event(client_event_id="p-bad-choice", event_type="misconception_feedback",
                       payload={"choice": "maybe", "rule_ids": []}),
            make_event(client_event_id="p-bad-rules", event_type="misconception_feedback",
                       payload={"choice": "confirmed", "rule_ids": ["a", "b", "c", "d"]}),
            # 白名单小字段接受
            make_event(client_event_id="p-review-ok", event_type="review_rated",
                       source_type="review", payload={"rating": "good"}),
            make_event(client_event_id="p-check-ok", event_type="ability_check",
                       source_type="study", payload={"dimension": "remember", "result": "helped",
                                                     "hit_key_points": 1}),
        ]
        result = await self.svc.submit_events(7, self.db, items)
        self.assertEqual(result, {"accepted": 3, "ignored": 0, "rejected": 6})
        rows = {row.client_event_id: row for row in self.session.query(LearningProcessEvent).all()}
        self.assertEqual(set(rows), {"p-words-open", "p-review-ok", "p-check-ok"})
        self.assertEqual(rows["p-words-open"].payload["own_words"], "我的想法")
        self.assertEqual(rows["p-review-ok"].payload, {"rating": "good"})
        self.assertEqual(rows["p-check-ok"].payload["hit_key_points"], 1)

    async def test_preference_off_ignores_events_and_effective_time(self):
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=False))
        self.session.commit()
        result = await self.svc.submit_events(7, self.db, [make_event(client_event_id="e-off")])
        self.assertEqual(result, {"accepted": 0, "ignored": 1, "rejected": 0})
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 0)

        log = {
            "scene": "practice", "duration_seconds": 300, "question_id": 101,
            "effective_seconds": 120, "effective_capped": False,
            "started_at": _utcnow(), "ended_at": _utcnow() + timedelta(seconds=300),
        }
        self.assertEqual(await InsightsService().record_time(7, self.db, [log]), 1)
        row = self.session.query(StudyTimeLog).one()
        self.assertEqual(row.duration_seconds, 300)
        self.assertIsNone(row.question_id)
        self.assertIsNone(row.effective_seconds)
        self.assertFalse(row.effective_capped)

    async def test_global_foundation_off_only_disables_new_recording(self):
        with patch.object(settings, "LEARNING_FOUNDATION_ENABLED", False):
            result = await self.svc.submit_events(7, self.db, [make_event(client_event_id="e-global-off")])
            self.assertEqual(result, {"accepted": 0, "ignored": 1, "rejected": 0})
            log = {
                "scene": "practice", "duration_seconds": 60,
                "question_id": 101, "effective_seconds": 30,
                "started_at": _utcnow(), "ended_at": _utcnow() + timedelta(seconds=60),
            }
            await InsightsService().record_time(7, self.db, [log])
            row = self.session.query(StudyTimeLog).one()
            self.assertEqual(row.duration_seconds, 60)
            self.assertIsNone(row.effective_seconds)
            self.assertIsNone(row.question_id)
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 0)

    async def test_effective_time_clamp_cap_and_old_request_compat(self):
        now = _utcnow()
        items = [
            # 超过 600 → 封顶并标 capped
            {"scene": "practice", "duration_seconds": 1200, "question_id": 101,
             "effective_seconds": 900, "started_at": now, "ended_at": now + timedelta(seconds=1200)},
            # 正常有效时间且不超过上限
            {"scene": "review", "duration_seconds": 300, "question_id": 102,
             "effective_seconds": 120, "started_at": now, "ended_at": now + timedelta(seconds=300)},
            # 旧请求（无新字段）兼容
            {"scene": "knowledge", "duration_seconds": 600,
             "started_at": now, "ended_at": now + timedelta(seconds=600)},
            # 负值 clamp 0；duration 仍按旧闸 clamp 3600
            {"scene": "practice", "duration_seconds": 99999, "question_id": 103,
             "effective_seconds": -5, "started_at": now, "ended_at": now + timedelta(seconds=99999)},
        ]
        self.assertEqual(await InsightsService().record_time(7, self.db, items), 4)
        rows = self.session.query(StudyTimeLog).order_by(StudyTimeLog.id).all()
        self.assertEqual(rows[0].effective_seconds, 600)
        self.assertTrue(rows[0].effective_capped)
        self.assertEqual(rows[0].duration_seconds, 1200)
        self.assertEqual(rows[0].question_id, 101)
        self.assertEqual(rows[1].effective_seconds, 120)
        self.assertFalse(rows[1].effective_capped)
        self.assertIsNone(rows[2].effective_seconds)
        self.assertFalse(rows[2].effective_capped)
        self.assertIsNone(rows[2].question_id)
        self.assertEqual(rows[3].effective_seconds, 0)
        self.assertFalse(rows[3].effective_capped)
        self.assertEqual(rows[3].duration_seconds, 3600)

    async def test_summary_scoped_and_no_payload_leak(self):
        await self.svc.submit_events(7, self.db, [
            make_event(client_event_id="s1", event_type="question_opened", source_type="practice", course_id=1,
                       payload={"question_id": 101}),
            make_event(client_event_id="s2", event_type="hint_viewed", source_type="practice", course_id=2,
                       payload={"level": 1}),
        ])
        await self.svc.submit_events(8, self.db, [make_event(client_event_id="s8", course_id=1)])
        summary = await self.svc.summary(7, self.db)
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["by_event_type"], {"question_opened": 1, "hint_viewed": 1})
        self.assertEqual(summary["by_source_type"], {"practice": 2})
        self.assertIsNotNone(summary["last_event_at"])
        self.assertNotIn("payload", summary)
        course_summary = await self.svc.summary(7, self.db, course_id=1)
        self.assertEqual(course_summary["total"], 1)
        other = await self.svc.summary(8, self.db)
        self.assertEqual(other["total"], 1)


class ProcessEventApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)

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

    def _body(self, **event):
        row = {
            "event_type": "question_opened",
            "client_event_id": "api-1",
            "occurred_at": _utcnow().isoformat(),
            "source_type": "practice",
            "course_id": 1,
            "kg_node_name": "栈",
            "payload": {"question_id": 1},
        }
        row.update(event)
        return {"events": [row]}

    async def test_http_batch_idempotent_rejected_and_summary(self):
        resp = await self.client.post("/api/learning/process-events", json=self._body())
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"accepted": 1, "ignored": 0, "rejected": 0})
        again = await self.client.post("/api/learning/process-events", json=self._body())
        self.assertEqual(again.json(), {"accepted": 0, "ignored": 1, "rejected": 0})
        bad = await self.client.post("/api/learning/process-events",
                                     json=self._body(client_event_id="api-bad", event_type="scroll"))
        self.assertEqual(bad.status_code, 200)
        self.assertEqual(bad.json(), {"accepted": 0, "ignored": 0, "rejected": 1})
        # 额外 stu_id 不生效：身份只来自登录
        forged = await self.client.post("/api/learning/process-events",
                                        json=self._body(client_event_id="api-forged", stu_id=8))
        self.assertEqual(forged.status_code, 200)
        rows = self.session.query(LearningProcessEvent).all()
        self.assertEqual({r.stu_id for r in rows}, {7})
        summary = await self.client.get("/api/learning/process-summary", params={"course_id": 1})
        self.assertEqual(summary.status_code, 200)
        body = summary.json()
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["by_event_type"]["question_opened"], 2)
        self.assertNotIn("payload", body)
        # 批次上限 50 / 非空校验
        too_many = {"events": [self._body()["events"][0] | {"client_event_id": f"e{i}"} for i in range(51)]}
        self.assertEqual((await self.client.post("/api/learning/process-events", json=too_many)).status_code, 422)
        self.assertEqual((await self.client.post("/api/learning/process-events", json={"events": []})).status_code, 422)

    async def test_http_requires_auth_and_time_log_new_fields(self):
        app.dependency_overrides.pop(get_current_user)
        resp = await self.client.post("/api/learning/process-events", json=self._body(client_event_id="no-auth"))
        self.assertIn(resp.status_code, (401, 403))
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        now = _utcnow()
        body = {"logs": [{
            "scene": "practice", "duration_seconds": 60, "question_id": 1,
            "effective_seconds": 30, "effective_capped": False,
            "started_at": now.isoformat(), "ended_at": (now + timedelta(seconds=60)).isoformat(),
        }]}
        resp = await self.client.post("/api/learning/time-log", json=body)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"recorded": 1})
        row = self.session.query(StudyTimeLog).one()
        self.assertEqual((row.question_id, row.effective_seconds), (1, 30))

    async def test_sql_actor_filter_cross_account_isolation(self):
        self.session.add_all([
            LearningProcessEvent(
                stu_id=7, source_type="practice", event_type="question_opened",
                client_event_id="acc-7", occurred_at=_utcnow()),
            LearningProcessEvent(
                stu_id=8, source_type="practice", event_type="question_opened",
                client_event_id="acc-8", occurred_at=_utcnow()),
        ])
        self.session.commit()
        token = actor_id.set(7)
        try:
            visible = self.session.query(LearningProcessEvent).all()
            self.assertEqual([r.client_event_id for r in visible], ["acc-7"])
            self.session.add(LearningProcessEvent(
                stu_id=8, source_type="practice", event_type="question_opened",
                client_event_id="acc-7-forged", occurred_at=_utcnow()))
            with self.assertRaises(Exception) as ctx:
                self.session.commit()
            self.assertEqual(getattr(ctx.exception, "status_code", None), 403)
            self.session.rollback()
        finally:
            actor_id.reset(token)


if __name__ == "__main__":
    unittest.main()
