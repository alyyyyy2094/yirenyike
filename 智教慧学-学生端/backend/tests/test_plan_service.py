"""学习计划回归（方向五）：生成落库/当前查询/删项越权/做题自动核销。不用本机业务数据。"""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.learning import StudentKnowledgeMastery
from app.models.plan import LearningPlan, PlanItem
from app.models.kg_graph import KgGraph
from app.services.plan_service import PlanService


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    Course.__table__.create(engine)
    KgGraph.__table__.create(engine)
    StudentKnowledgeMastery.__table__.create(engine)
    LearningPlan.__table__.create(engine)
    PlanItem.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
        flush=AsyncMock(side_effect=session.flush),
    )


def sample_subjects():
    return [{
        "course_id": 1,
        "status": "ok",
        "plan": {
            "overall_goal": "掌握线性表与栈队列",
            "weak_points": ["链表"],
            "weekly_plan": [{"week": 1, "theme": "链表", "tasks": ["重做错题"], "exercises": "5 题"}],
            "priority_focus": ["链表"],
            "plan_items": [
                {"node": "链表", "target_mastery": 0.8, "actions": [{"type": "practice", "note": "做 5 道链表题"}]},
                {"node": "栈", "target_mastery": 0.9, "actions": []},
            ],
        },
    }]


class PlanServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.add(KgGraph(id=7, graph_name="plan_graph", original_filename="test.md", status="completed"))
        self.session.commit()
        self.graph_data = {"nodes": [{"name": "链表", "uid": "chain"}, {"name": "栈", "uid": "stack"}]}
        self.graph_patch = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                                 AsyncMock(side_effect=lambda _: self.graph_data))
        self.graph_patch.start()

    async def asyncTearDown(self):
        self.graph_patch.stop()
        self.session.close()

    async def test_save_generated_supersedes_and_persists(self):
        svc = PlanService()
        first = await svc.save_generated(1, sample_subjects(), self.db)
        self.assertEqual((first["plans_saved"], first["items_saved"]), (1, 2))
        second = await svc.save_generated(1, sample_subjects(), self.db)

        plans = self.session.query(LearningPlan).order_by(LearningPlan.id).all()
        self.assertEqual(len(plans), 2)
        self.assertEqual([p.status for p in plans], ["superseded", "active"])
        self.assertEqual(plans[0].course_id, 1)
        self.assertEqual(plans[0].kg_id, 7)
        self.assertEqual(plans[0].overall_goal, "掌握线性表与栈队列")
        self.assertIn("weekly_plan", plans[0].plan_detail)
        self.assertRegex(plans[-1].week_label, r"^\d{4}-W\d{2}$")
        self.assertEqual(len(self.session.query(PlanItem).all()), 4)
        self.assertEqual(second["items_saved"], 2)

    async def test_invalid_generated_identity_preserves_active_plan(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        for data in [None, {"nodes": []}, {"nodes": [{"name": "链表"}, {"name": "链表"}]}]:
            self.graph_data = data
            result = await svc.save_generated(1, sample_subjects(), self.db)
            self.assertEqual(result["plans_saved"], 0)
            self.assertEqual(self.session.query(LearningPlan).count(), 1)
            self.assertEqual(self.session.query(LearningPlan).one().status, "active")

    async def test_generated_current_is_authoritative_and_targets_are_finite(self):
        self.session.add(StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7,
            kg_node_name="链表", kg_node_uid="chain", kg_degree=3, answered_count=1))
        self.session.commit()
        subjects = sample_subjects()
        subjects[0]["plan"]["plan_items"][0]["current_mastery"] = "伪造状态"
        await PlanService().save_generated(1, subjects, self.db)
        self.assertEqual(self.session.query(PlanItem).filter_by(kg_node_name="链表").one().current_mastery, 0.6)
        for target in [True, float("nan"), float("inf"), -1, 2]:
            self.assertEqual(PlanService._sanitize_items([{"node": "链表", "target_mastery": target}]), [])

    async def test_unknown_node_and_other_course_cannot_replace_plan(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        subjects = sample_subjects()
        subjects[0]["plan"]["plan_items"][0]["node"] = "不存在的知识点"
        self.assertEqual((await svc.save_generated(1, subjects, self.db))["plans_saved"], 0)
        self.session.get(Course, 1).course_name = "其他课程"
        self.session.commit()
        self.assertEqual((await svc.save_generated(1, sample_subjects(), self.db))["plans_saved"], 0)
        self.assertEqual(self.session.query(LearningPlan).one().status, "active")

    async def test_get_current_live_mastery_and_progress(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, kg_node_name="链表", kg_degree=3.0, course_id=1, kg_id=7, answered_count=1))
        self.session.commit()

        result = await svc.get_current(1, self.db)
        self.assertEqual(len(result["plans"]), 1)
        plan = result["plans"][0]
        self.assertEqual(plan["course_name"], "数据结构")
        self.assertEqual(plan["progress"], {"total": 2, "done": 0})
        by_node = {i["kg_node_name"]: i for i in plan["items"]}
        self.assertEqual(by_node["链表"]["live_mastery"], 0.6)   # 3.0/5
        self.assertIsNone(by_node["栈"]["live_mastery"])          # 无账本记录
        self.assertEqual(by_node["链表"]["target_mastery"], 0.8)

    async def test_check_and_complete_crosses_threshold(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, kg_node_name="链表", kg_degree=4.5, course_id=1, kg_id=7, answered_count=1))  # 0.9 ≥ 0.8
        self.session.commit()

        done = await svc.check_and_complete(1, 1, "链表", self.db)
        self.assertEqual(done, 1)
        item = self.session.query(PlanItem).filter(PlanItem.kg_node_name == "链表").one()
        self.assertEqual(item.status, "done")
        self.assertEqual(item.done_reason, "mastery_reached")
        self.assertIsNotNone(item.done_at)

        result = await svc.get_current(1, self.db)
        self.assertEqual(result["plans"][0]["progress"], {"total": 2, "done": 1})
        # 已核销节点不再出现在 pending 清单
        self.assertEqual(await svc.pending_nodes(1, self.db), ["栈"])

    async def test_check_and_complete_no_cross_or_no_mastery(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        # 未达阈值：0.4 < 0.8
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, kg_node_name="链表", kg_degree=2.0, course_id=1))
        self.session.commit()
        self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)
        self.assertEqual(
            self.session.query(PlanItem).filter(PlanItem.kg_node_name == "链表").one().status,
            "pending",
        )
        # 无账本记录 / 空节点名：安静返回 0
        self.assertEqual(await svc.check_and_complete(1, 1, "栈", self.db), 0)
        self.assertEqual(await svc.check_and_complete(1, 1, None, self.db), 0)
        self.assertEqual(await svc.check_and_complete(1, None, "链表", self.db), 0)

    async def test_check_and_complete_scope_isolation(self):
        """其他学生的计划项不被核销；其他知识点不误伤"""
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.session.add(StudentKnowledgeMastery(
            stu_id=2, kg_node_name="链表", kg_degree=5.0, course_id=1))
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, kg_node_name="其他知识点", kg_degree=5.0, course_id=1))
        self.session.commit()
        self.assertEqual(await svc.check_and_complete(2, 1, "链表", self.db), 0)
        self.assertEqual(await svc.check_and_complete(1, 1, "其他知识点", self.db), 0)
        self.assertEqual(
            self.session.query(PlanItem).filter(PlanItem.status == "done").count(), 0)

    async def test_delete_item_rejects_foreign_student(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        item = self.session.query(PlanItem).first()
        # 非本人 → 拒绝
        self.assertFalse(await svc.delete_item(2, item.id, self.db))
        # 本人 → 删除
        self.assertTrue(await svc.delete_item(1, item.id, self.db))
        self.assertIsNone(self.session.get(PlanItem, item.id))

    async def test_pending_nodes_dedup(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.assertEqual(await svc.pending_nodes(1, self.db), ["链表", "栈"])
        # 无计划的学生的 pending 清单为空
        self.assertEqual(await svc.pending_nodes(2, self.db), [])

    async def test_rebound_course_never_completes_old_plan(self):
        """新图同名高掌握度不能核销旧图计划，读取也不嫁接。"""
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.session.get(Course, 1).kg_id = 8
        self.session.add(StudentKnowledgeMastery(stu_id=1, course_id=1,
            kg_id=8, kg_node_name="链表", kg_degree=5, answered_count=1))
        self.session.commit()
        commits = self.db.commit.await_count
        result = await svc.get_current(1, self.db)
        self.assertTrue(all(i["live_mastery"] is None for i in result["plans"][0]["items"]))
        self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)
        self.assertEqual(await svc.pending_nodes(1, self.db), [])
        self.assertEqual(self.db.commit.await_count, commits)
        self.assertEqual(self.session.query(PlanItem).filter_by(status="done").count(), 0)

    async def test_invalid_mastery_identity_is_not_live_or_completed(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        row = StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7,
            kg_node_name="链表", kg_node_uid="chain", kg_degree=5, answered_count=1)
        self.session.add(row)
        self.session.commit()
        for graph_id, uid, count in [(8, "chain", 1), (None, "chain", 1),
                                     (7, "conflict", 1), (7, "chain", 0)]:
            with self.subTest(graph_id=graph_id, uid=uid, count=count):
                row.kg_id, row.kg_node_uid, row.answered_count = graph_id, uid, count
                self.session.commit()
                commits = self.db.commit.await_count
                result = await svc.get_current(1, self.db)
                self.assertIsNone(result["plans"][0]["items"][0]["live_mastery"])
                self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)
                self.assertEqual(self.db.commit.await_count, commits)

    async def test_graph_missing_duplicate_or_unavailable_is_read_only(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        self.session.add(StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7,
            kg_node_name="链表", kg_node_uid="chain", kg_degree=5, answered_count=1))
        self.session.commit()
        for data in [None, {"nodes": []}, {"nodes": [{"name": "链表"}, {"name": "链表"}]}]:
            with self.subTest(data=data):
                self.graph_data = data
                commits = self.db.commit.await_count
                result = await svc.get_current(1, self.db)
                self.assertIsNone(result["plans"][0]["items"][0]["live_mastery"])
                self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)
                self.assertEqual(self.db.commit.await_count, commits)

    async def test_missing_uid_and_valid_zero_keep_existing_semantics(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        row = StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7,
            kg_node_name="链表", kg_degree=0, answered_count=1)
        self.session.add(row)
        self.session.commit()
        result = await svc.get_current(1, self.db)
        self.assertEqual(result["plans"][0]["items"][0]["live_mastery"], 0)
        self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)
        row.kg_degree = 5
        self.session.commit()
        self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 1)

    async def test_graph_timeout_never_completes(self):
        svc = PlanService()
        await svc.save_generated(1, sample_subjects(), self.db)
        with patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                   AsyncMock(side_effect=TimeoutError)):
            result = await svc.get_current(1, self.db)
            self.assertIsNone(result["plans"][0]["items"][0]["live_mastery"])
            self.assertEqual(await svc.check_and_complete(1, 1, "链表", self.db), 0)


if __name__ == "__main__":
    unittest.main()
