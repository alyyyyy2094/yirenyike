"""EP-4 错误规则覆盖/匹配/反馈隐私回归。"""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.ability_mastery import StudentAbilityMastery
from app.models.consolidation import UserPreference
from app.models.learning_process_event import LearningProcessEvent
from app.services.learning_error_rule_engine import match_candidates, simulate_rule
from app.services.learning_error_rules import rule_by_id, rules, rules_for_method, validate
from app.services.learning_methods.registry import METHOD_NAMES
from test_review_cards import make_db

RULES_FILE = Path(__file__).resolve().parents[1] / "app" / "services" / "learning_error_rules.json"


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (LearningProcessEvent, UserPreference, StudentAbilityMastery):
        table.__table__.create(engine)
    return engine


class ErrorRuleContentTests(unittest.TestCase):
    def test_coverage_and_validation(self):
        problems = validate()
        self.assertEqual(problems, [])
        items = rules()
        by_method = {method: rules_for_method(method) for method in METHOD_NAMES}
        self.assertEqual(len(METHOD_NAMES), 45)
        for method, method_rules in by_method.items():
            self.assertGreaterEqual(len(method_rules), 2, method)
            sim = [item for item in method_rules if item["kind"] == "simulate"]
            mis = [item for item in method_rules if item["kind"] == "misconception"]
            if not sim:
                self.assertGreaterEqual(len(mis), 2, method)
        simulated = [item for item in items if item["kind"] == "simulate"]
        self.assertGreaterEqual(len(simulated), 5)
        self.assertEqual(len({item["id"] for item in items}), len(items))
        # 引用存在：诊断来源可回查
        for item in items:
            if item["source"].startswith("learning_diagnostic_rules.json:"):
                _, skill_id, candidate_id = item["source"].split(":")
                self.assertTrue(skill_id and candidate_id)

    def test_simulate_rule_calls_existing_kernel_and_differs(self):
        rule = rule_by_id("err:bfs:bfs.mark_on_dequeue")
        result = simulate_rule(rule)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["differs"])
        self.assertIsNotNone(result["first_difference"])
        # 错误过程在共同邻点图上出现重复入队，正确过程每个顶点只入队一次
        def enqueue_counts(events):
            counts: dict[str, int] = {}
            for event in events or []:
                if event.get("action") == "enqueue":
                    counts[event["vertex"]] = counts.get(event["vertex"], 0) + 1
            return counts
        self.assertTrue(all(n == 1 for n in enqueue_counts(result["correct"]["events"]).values()))
        self.assertTrue(any(n > 1 for n in enqueue_counts(result["wrong"]["events"]).values()))
        # 非 simulate 规则不支持仿真
        non_sim = rule_by_id(rules_for_method("bfs")[0]["id"])
        self.assertEqual(simulate_rule(non_sim)["status"], "unsupported")
        # 每个 simulate 规则示例都能跑出差异
        for item in rules():
            if item["kind"] == "simulate":
                sim = simulate_rule(item)
                self.assertEqual(sim["status"], "ok", item["id"])
                self.assertTrue(sim["differs"], item["id"])

    def test_match_candidates_max_three_pure_and_no_false_positive(self):
        rule = rule_by_id("err:bfs:bfs.mark_on_dequeue")
        sim = simulate_rule(rule)
        uid = rule["kg_node_uid"]
        params = sim["input"]
        wrong_obs = {"input": params, "student_result": sim["wrong"]}
        matched = match_candidates("bfs", uid, wrong_obs)
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["rule_id"], rule["id"])
        self.assertIn("我猜你可能是这么想的", matched[0]["guess"])
        # 正确结果不会强行匹配
        correct_obs = {"input": params, "student_result": sim["correct"]}
        self.assertEqual(match_candidates("bfs", uid, correct_obs), [])
        # 方法/节点不对、观察为空都返回空
        self.assertEqual(match_candidates("not_a_method", uid, wrong_obs), [])
        self.assertEqual(match_candidates("bfs", "another-uid", wrong_obs), [])
        self.assertEqual(match_candidates("bfs", uid, None), [])
        # 误解卡只接受明确一致的行为文本，不做模糊归因
        misconception = next(item for item in rules_for_method("bfs")
                             if item["kind"] == "misconception")
        self.assertEqual(match_candidates("bfs", uid, {"answer": "随便猜的"}), [])
        hit = match_candidates("bfs", uid, {"wrong_behavior": misconception["wrong_behavior"]})
        self.assertTrue(any(item["rule_id"] == misconception["id"] for item in hit))
        # 返回集合上限 3
        class_rule = next(item for item in rules_for_method("bfs") if item["kind"] == "misconception")
        big = {"wrong_behavior": "", "behavior": ""}
        self.assertLessEqual(len(match_candidates("bfs", uid, big)), 3)
        self.assertLessEqual(len(match_candidates("bfs", uid, {"rule_id": class_rule["id"]})), 3)


class MisconceptionApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(UserPreference(stu_id=7, process_recording_enabled=True))
        self.session.commit()

        async def db_override():
            yield self.db

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.rule = rule_by_id("err:bfs:bfs.mark_on_dequeue")
        self.sim = simulate_rule(self.rule)

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    async def test_http_match_candidates_none_and_no_ability_write(self):
        wrong = await self.client.post("/api/learning/misconception/match", json={
            "method": "bfs", "kg_node_uid": self.rule["kg_node_uid"],
            "observation": {"input": self.sim["input"], "student_result": self.sim["wrong"]},
        })
        self.assertEqual(wrong.status_code, 200, wrong.text)
        body = wrong.json()
        self.assertEqual(body["status"], "candidates")
        self.assertEqual(body["candidates"][0]["rule_id"], self.rule["id"])
        self.assertLessEqual(len(body["candidates"]), 3)
        none = await self.client.post("/api/learning/misconception/match", json={
            "method": "bfs", "kg_node_uid": self.rule["kg_node_uid"],
            "observation": {"input": self.sim["input"], "student_result": self.sim["correct"]},
        })
        self.assertEqual(none.json()["status"], "none")
        self.assertIn("证据不够", none.json()["message"])
        self.assertEqual(self.session.query(StudentAbilityMastery).count(), 0)
        # 节点名可推断方法（广度优先搜索 → bfs）
        inferred = await self.client.post("/api/learning/misconception/match", json={
            "kg_node_name": "广度优先搜索",
            "observation": {"input": self.sim["input"], "student_result": self.sim["wrong"]},
        })
        self.assertEqual(inferred.json()["status"], "candidates")

    async def test_http_feedback_events_other_privacy_and_no_public_rule_change(self):
        before = RULES_FILE.read_text(encoding="utf-8")
        resp = await self.client.post("/api/learning/misconception/feedback", json={
            "course_id": 1, "kg_node_uid": self.rule["kg_node_uid"],
            "kg_node_name": "广度优先搜索", "method": "bfs",
            "rule_ids": [self.rule["id"]], "choice": "confirmed",
        })
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertTrue(resp.json()["recorded"])
        events = self.session.query(LearningProcessEvent).filter_by(stu_id=7).all()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "misconception_feedback")
        self.assertEqual(events[0].payload["choice"], "confirmed")
        self.assertEqual(events[0].payload["rule_ids"], [self.rule["id"]])
        self.assertEqual(self.session.query(StudentAbilityMastery).count(), 0)

        # other 个人想法只在本人的事件 payload 里，且 ≤500 字；不会改公共规则
        other = await self.client.post("/api/learning/misconception/feedback", json={
            "course_id": 1, "kg_node_uid": self.rule["kg_node_uid"],
            "rule_ids": [], "choice": "other", "own_words": "a" * 500,
        })
        self.assertEqual(other.status_code, 200, other.text)
        self.assertTrue(other.json()["own_words_saved"])
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 2)
        self.assertEqual(RULES_FILE.read_text(encoding="utf-8"), before)
        # 跨账号不可见本人事件
        app.dependency_overrides[get_current_user] = lambda: {"id": 8, "user_type": "student"}
        summary = await self.client.get("/api/learning/process-summary")
        self.assertEqual(summary.json()["total"], 0)
        # 原用户 summary 不含 payload/原话
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        summary7 = await self.client.get("/api/learning/process-summary")
        self.assertEqual(summary7.json()["total"], 2)
        self.assertNotIn("own_words", summary7.text)

        # 超 500 字拒绝 422
        too_long = await self.client.post("/api/learning/misconception/feedback", json={
            "choice": "other", "own_words": "b" * 501,
        })
        self.assertEqual(too_long.status_code, 422)
        # confirmed/rejected 不允许携带个人想法
        non_other_words = await self.client.post("/api/learning/misconception/feedback", json={
            "choice": "confirmed", "own_words": "我的想法",
        })
        self.assertEqual(non_other_words.status_code, 422)
        # 不存在/不属于当前方法的候选规则拒绝
        unknown_rule = await self.client.post("/api/learning/misconception/feedback", json={
            "choice": "confirmed", "rule_ids": ["err:unknown"],
        })
        self.assertEqual(unknown_rule.status_code, 422)
        wrong_method = await self.client.post("/api/learning/misconception/feedback", json={
            "method": "dfs", "choice": "confirmed", "rule_ids": [self.rule["id"]],
        })
        self.assertEqual(wrong_method.status_code, 422)
        # 额外字段拒绝
        extra = await self.client.post("/api/learning/misconception/feedback", json={
            "choice": "other", "other_field": 1,
        })
        self.assertEqual(extra.status_code, 422)

    async def test_feedback_when_process_recording_off_is_quiet(self):
        self.session.add(UserPreference(stu_id=8, process_recording_enabled=False))
        self.session.commit()
        app.dependency_overrides[get_current_user] = lambda: {"id": 8, "user_type": "student"}
        resp = await self.client.post("/api/learning/misconception/feedback", json={
            "rule_ids": [self.rule["id"]], "choice": "rejected",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["recorded"])
        self.assertEqual(self.session.query(LearningProcessEvent).count(), 0)


if __name__ == "__main__":
    unittest.main()
