"""结构操作状态机回归：单步转移 / 全序列复算 / 校验器 / 共享夹具漂移锚定 / 账本闭环。不用本机业务数据。

夹具 frontend/src/utils/operationFixtures.json 为前后端共享（前端 vitest 断言同一文件），
错误文案逐字比对——两端逻辑漂移在本测试期暴露（立项拍板记录四）。
种子题（operation_seeds 含 M3 树遍历）逐一过校验器，保证迁移内置数据自证可解。
账本闭环：做对按客观题口径入掌握度；错步产出卡点候选（source='operation'，确认制在前端）。
"""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.models.operation import OperationQuestion, OperationRecord
from app.services.operation_seeds import OPERATION_SEEDS, TREE_SEEDS
from app.services.operation_service import (
    OperationService,
    apply_step,
    compute_traversal,
    derive_values_pool,
    normalize_action,
    replay,
    validate_question_payload,
)

# 前后端共享夹具：backend/tests → 仓库根 → frontend/src/utils
FIXTURES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "operationFixtures.json"

STACK_EMPTY = {"type": "stack", "slots": [None, None], "top": -1}
QUEUE_EMPTY = {"type": "queue", "slots": [None, None], "front": 0, "rear": 0}
LIST_ABC = {"type": "linked_list", "slots": ["A", "B", "C"]}
TREE_INORDER = {
    "type": "tree_traversal", "traversal": "inorder",
    "tree": {"value": "B",
             "left": {"value": "A", "left": None, "right": None},
             "right": {"value": "C", "left": None, "right": None}},
}


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        scalar=AsyncMock(side_effect=session.scalar),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        flush=AsyncMock(side_effect=session.flush),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
    )


class ApplyStepTests(unittest.TestCase):
    def test_stack_push_pop(self):
        state, err = apply_step(STACK_EMPTY, {"op": "push", "value": "A"})
        self.assertIsNone(err)
        self.assertEqual(state, {"type": "stack", "slots": ["A", None], "top": 0})
        state2, err = apply_step(state, {"op": "pop"})
        self.assertIsNone(err)
        self.assertEqual(state2, {"type": "stack", "slots": [None, None], "top": -1})

    def test_stack_errors(self):
        _, err = apply_step(STACK_EMPTY, {"op": "pop"})
        self.assertEqual(err, "对空栈执行 pop")
        full = {"type": "stack", "slots": ["A", "B"], "top": 1}
        _, err = apply_step(full, {"op": "push", "value": "C"})
        self.assertEqual(err, "栈满，无法再 push")
        _, err = apply_step(STACK_EMPTY, {"op": "delete"})
        self.assertEqual(err, "栈不支持操作「delete」")

    def test_queue_enqueue_dequeue(self):
        state, err = apply_step(QUEUE_EMPTY, {"op": "enqueue", "value": "A"})
        self.assertIsNone(err)
        self.assertEqual(state, {"type": "queue", "slots": ["A", None], "front": 0, "rear": 1})
        state2, err = apply_step(state, {"op": "dequeue"})
        self.assertIsNone(err)
        self.assertEqual(state2, {"type": "queue", "slots": [None, None], "front": 1, "rear": 1})

    def test_queue_errors(self):
        _, err = apply_step(QUEUE_EMPTY, {"op": "dequeue"})
        self.assertEqual(err, "对空队执行 dequeue")
        full = {"type": "queue", "slots": ["A", "B"], "front": 0, "rear": 2}
        _, err = apply_step(full, {"op": "enqueue", "value": "C"})
        self.assertEqual(err, "队满，无法再 enqueue")
        _, err = apply_step(QUEUE_EMPTY, {"op": "delete"})
        self.assertEqual(err, "队列不支持操作「delete」")

    def test_linked_list_insert_delete(self):
        state, err = apply_step(LIST_ABC, {"op": "insert_at", "pos": 2, "value": "X"})
        self.assertIsNone(err)
        self.assertEqual(state["slots"], ["A", "X", "B", "C"])  # 插入后位号后移
        state2, err = apply_step(state, {"op": "delete_at", "pos": 4})
        self.assertIsNone(err)
        self.assertEqual(state2["slots"], ["A", "X", "B"])
        state3, err = apply_step(state2, {"op": "delete_value", "value": "X"})
        self.assertIsNone(err)
        self.assertEqual(state3["slots"], ["A", "B"])

    def test_linked_list_errors(self):
        _, err = apply_step(LIST_ABC, {"op": "insert_at", "pos": 9, "value": "X"})
        self.assertEqual(err, "插入位置非法（当前长度 3，有效 1~4）")
        _, err = apply_step(LIST_ABC, {"op": "delete_at", "pos": 0})
        self.assertEqual(err, "删除位置非法（当前长度 3，有效 1~3）")
        _, err = apply_step(LIST_ABC, {"op": "delete_value", "value": "Z"})
        self.assertEqual(err, "链表中不存在值为「Z」的节点")
        _, err = apply_step(LIST_ABC, {"op": "push", "value": "A"})
        self.assertEqual(err, "链表不支持操作「push」")

    def test_tree_pick_no_state_change(self):
        state, err = apply_step(TREE_INORDER, {"op": "pick", "value": "A"})
        self.assertIsNone(err)
        self.assertEqual(state, TREE_INORDER)  # 无状态转移
        _, err = apply_step(TREE_INORDER, {"op": "push", "value": "A"})
        self.assertEqual(err, "遍历不支持操作「push」")

    def test_pure_function_no_mutation(self):
        import copy
        snapshot = copy.deepcopy(LIST_ABC)
        apply_step(LIST_ABC, {"op": "delete_at", "pos": 1})
        self.assertEqual(LIST_ABC, snapshot)

    def test_normalize_action(self):
        self.assertEqual(normalize_action({"op": " push ", "value": 3}), {"op": "push", "value": "3", "pos": None})
        self.assertEqual(normalize_action({"op": "insert_at", "pos": "2", "value": "X"}),
                         {"op": "insert_at", "value": "X", "pos": 2})
        self.assertIsNone(normalize_action({"op": "insert_at", "pos": True, "value": "X"})["pos"])  # bool 位号非法
        self.assertIsNone(normalize_action({"op": "  "}))
        self.assertIsNone(normalize_action("push"))


class ReplaySharedFixturesTests(unittest.TestCase):
    """前后端共享夹具回归：复算结果与错误文案逐字锚定（TS 移植漂移在此暴露）。"""

    def setUp(self):
        self.data = json.loads(FIXTURES.read_text(encoding="utf-8"))

    def test_fixture_file_exists_with_cases(self):
        self.assertGreaterEqual(len(self.data["cases"]), 16)

    def test_all_runs_match_expected_results(self):
        for case in self.data["cases"]:
            for run in case["runs"]:
                with self.subTest(case=case["name"]):
                    result = replay(case["initial_state"], case["expected_ops"], run["actions"])
                    self.assertEqual(result["is_correct"], run["is_correct"], case["name"])
                    self.assertEqual(result["first_wrong_idx"], run["first_wrong_idx"], case["name"])
                    self.assertEqual([s["attempts"] for s in result["steps"]], run["attempts"], case["name"])
                    self.assertEqual([s["error"] for s in result["steps"]], run["errors"], case["name"])
                    self.assertEqual(result["overflow_actions"], run.get("overflow_actions", []), case["name"])
                    if "final_slots" in run:
                        self.assertEqual(result["final_state"]["slots"], run["final_slots"], case["name"])
                        for key, field in (("final_top", "top"), ("final_front", "front"), ("final_rear", "rear")):
                            if key in run:
                                self.assertEqual(result["final_state"][field], run[key], case["name"])
                    else:
                        # 树遍历无状态转移：终态深等于初始态
                        self.assertEqual(result["final_state"], case["initial_state"], case["name"])
                    if result["is_correct"]:
                        self.assertTrue(all(s["ok"] for s in result["steps"]))

    def test_perfect_semantics(self):
        """一次通过 = is_correct 且无错步（first_wrong_idx 为空）；错步重试不算 perfect。"""
        clean = replay(STACK_EMPTY, [{"op": "push", "value": "A"}], [{"op": "push", "value": "A"}])
        self.assertTrue(clean["is_correct"] and clean["first_wrong_idx"] is None)
        retried = replay(STACK_EMPTY, [{"op": "push", "value": "A"}],
                         [{"op": "pop"}, {"op": "push", "value": "A"}])
        self.assertTrue(retried["is_correct"] and retried["first_wrong_idx"] == 0)

    def test_malformed_expected_raises(self):
        with self.assertRaises(ValueError):
            replay(STACK_EMPTY, ["push"], [])  # 非 dict 形态的期望步骤


class ValidatorTests(unittest.TestCase):
    def test_all_seeds_walkable(self):
        for seed in OPERATION_SEEDS + TREE_SEEDS:
            errors = validate_question_payload(seed["initial_state"], seed["expected_ops"], seed["values_pool"])
            self.assertEqual(errors, [], seed["title"])
            if seed["values_pool"]:
                # 种子题 values_pool 必须覆盖全部入值（干扰项只能多不能少）
                self.assertTrue(set(derive_values_pool(seed["expected_ops"])) <= set(seed["values_pool"]),
                                seed["title"])

    def test_accept_linked_list_walkable(self):
        errors = validate_question_payload(LIST_ABC, [{"op": "insert_at", "pos": 4, "value": "X"}], ["X", "Y"])
        self.assertEqual(errors, [])

    def test_reject_unwalkable_expected(self):
        errors = validate_question_payload(STACK_EMPTY, [{"op": "pop"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("走不通", errors[0])

    def test_reject_unknown_op(self):
        errors = validate_question_payload(QUEUE_EMPTY, [{"op": "push", "value": "A"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("不支持", errors[0])

    def test_reject_insert_without_value(self):
        errors = validate_question_payload(STACK_EMPTY, [{"op": "push"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("缺少入值", errors[0])

    def test_reject_insert_without_pos(self):
        errors = validate_question_payload(LIST_ABC, [{"op": "insert_at", "value": "X"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("缺少位号", errors[0])

    def test_reject_value_outside_pool(self):
        errors = validate_question_payload(STACK_EMPTY, [{"op": "push", "value": "Z"}], ["A"])
        self.assertEqual(len(errors), 1)
        self.assertIn("values_pool", errors[0])

    def test_reject_stack_invariant_violation(self):
        bad = {"type": "stack", "slots": ["A", "B"], "top": 0}  # top 之上还有非空槽位
        errors = validate_question_payload(bad, [{"op": "pop"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("不变量", errors[0])

    def test_reject_queue_invariant_violations(self):
        cases = [
            {"type": "queue", "slots": ["A", "B"], "front": 1, "rear": 2},    # front 之前非空
            {"type": "queue", "slots": ["A", "B"], "front": 0, "rear": 1},    # rear 之后非空
            {"type": "queue", "slots": [None, None], "front": 2, "rear": 1},  # front > rear
        ]
        for bad in cases:
            errors = validate_question_payload(bad, [{"op": "enqueue", "value": "X"}])
            self.assertEqual(len(errors), 1, str(bad))

    def test_reject_oversized_structures(self):
        big_list = {"type": "linked_list", "slots": list("ABCDEFGHI")}
        self.assertIn("不得超过", validate_question_payload(big_list, [{"op": "delete_at", "pos": 1}])[0])
        big_tree = {"type": "tree_traversal", "traversal": "preorder",
                    "tree": self._chain_tree(8)}
        self.assertIn("不得超过", validate_question_payload(big_tree, [{"op": "pick", "value": "A"}])[0])

    def test_reject_unknown_structure(self):
        self.assertEqual(len(validate_question_payload({"type": "heap"}, [])), 1)

    # ---------------- 树遍历专项 ----------------

    def test_compute_traversal_orders(self):
        tree = TREE_INORDER["tree"]
        self.assertEqual(compute_traversal(tree, "inorder"), ["A", "B", "C"])
        self.assertEqual(compute_traversal(tree, "preorder"), ["B", "A", "C"])
        self.assertEqual(compute_traversal(tree, "postorder"), ["A", "C", "B"])

    def test_tree_expected_must_match_traversal(self):
        bad_ops = [{"op": "pick", "value": "B"}, {"op": "pick", "value": "A"}, {"op": "pick", "value": "C"}]
        errors = validate_question_payload(TREE_INORDER, bad_ops)
        self.assertEqual(len(errors), 1)
        self.assertIn("遍历序不一致", errors[0])

    def test_tree_rejects_duplicate_values(self):
        dup = {"type": "tree_traversal", "traversal": "preorder",
               "tree": {"value": "A",
                        "left": {"value": "A", "left": None, "right": None},
                        "right": None}}
        errors = validate_question_payload(dup, [{"op": "pick", "value": "A"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("唯一", errors[0])

    def test_tree_rejects_bad_traversal_mode(self):
        bad = {"type": "tree_traversal", "traversal": "levelorder",
               "tree": {"value": "A", "left": None, "right": None}}
        self.assertEqual(len(validate_question_payload(bad, [{"op": "pick", "value": "A"}])), 1)

    @staticmethod
    def _chain_tree(n: int) -> dict:
        node = {"value": "V0", "left": None, "right": None}
        for i in range(1, n):
            node = {"value": f"V{i}", "left": node, "right": None}
        return node


def _seed_question(session: Session, qid: int, values_pool=None, kg_node_name=None,
                   course_id=None, structure_type="stack"):
    session.add(OperationQuestion(
        id=qid, course_id=course_id, structure_type=structure_type, title=f"题{qid}",
        initial_state={"type": "stack", "slots": [None, None], "top": -1},
        expected_ops=[{"op": "push", "value": "A"}],
        values_pool=values_pool, kg_node_name=kg_node_name, enabled=True,
    ))


class OperationServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for table in (KgGraph, OperationQuestion, OperationRecord, Course, StudentKnowledgeMastery, StudentCourseMastery):
            table.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = OperationService()
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data", AsyncMock(return_value={"nodes": [{"name": "栈", "uid": "stack"}, {"name": "单链表", "uid": "list"}]}))
        graph.start()
        self.addCleanup(graph.stop)
        self.session.add(KgGraph(id=7, graph_name="operation_graph", original_filename="test.md"))
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_submit_correct_persists_record(self):
        _seed_question(self.session, 1)
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "push", "value": "A"}], db=self.db)
        self.assertTrue(result["is_correct"])
        self.assertTrue(result["perfect"])
        self.assertIsNone(result["first_wrong_idx"])
        self.assertEqual(result["final_state"]["slots"], ["A", None])
        record = self.session.get(OperationRecord, result["record_id"])
        self.assertIsNotNone(record)
        self.assertTrue(record.is_correct)
        self.assertEqual(record.action_log, [{"op": "push", "value": "A", "pos": None}])

    async def test_submit_retry_keeps_first_wrong(self):
        _seed_question(self.session, 1)
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "pop"}, {"op": "push", "value": "A"}], db=self.db)
        self.assertTrue(result["is_correct"])
        self.assertFalse(result["perfect"])
        self.assertEqual(result["first_wrong_idx"], 0)
        self.assertEqual(result["steps"][0]["attempts"], 2)

    async def test_submit_unknown_question(self):
        with self.assertRaises(LookupError):
            await self.svc.submit(stu_id=7, question_id=999, actions=[{"op": "pop"}], db=self.db)

    async def test_submit_rejects_empty_actions(self):
        _seed_question(self.session, 1)
        self.session.commit()
        with self.assertRaises(ValueError):
            await self.svc.submit(stu_id=7, question_id=1, actions=[], db=self.db)

    async def test_status_latest_record_wins(self):
        _seed_question(self.session, 1)
        _seed_question(self.session, 2)
        _seed_question(self.session, 3)  # 未做
        self.session.commit()
        # 题 1：先错后对（取最新 → right）；题 2：错
        self.session.add(OperationRecord(stu_id=7, question_id=1, action_log=[],
                                         step_results=[], is_correct=False))
        self.session.commit()
        await self.svc.submit(stu_id=7, question_id=1, actions=[{"op": "push", "value": "A"}], db=self.db)
        self.session.add(OperationRecord(stu_id=8, question_id=2, action_log=[],
                                         step_results=[], is_correct=True))  # 别的学生不影响
        self.session.add(OperationRecord(stu_id=7, question_id=2, action_log=[],
                                         step_results=[], is_correct=False))
        self.session.commit()
        status = await self.svc.status(stu_id=7, db=self.db)
        self.assertEqual(status["total"], 3)
        self.assertEqual(status["right"], 1)
        self.assertEqual(status["wrong"], 1)
        self.assertEqual(status["untouched"], 1)
        self.assertEqual(status["per_question"], {"1": "right", "2": "wrong"})  # str 键，前端按字符串题 id 取用

    async def test_list_questions_derives_pool(self):
        _seed_question(self.session, 1, values_pool=["A", "B"])
        _seed_question(self.session, 2, values_pool=None)
        self.session.commit()
        rows = await self.svc.list_questions(self.db)
        self.assertEqual(rows[0]["values_pool"], ["A", "B"])
        self.assertEqual(rows[1]["values_pool"], ["A"])  # 缺省从期望序列推导

    # ---------------- 账本闭环（M3） ----------------

    async def test_submit_correct_records_mastery(self):
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        _seed_question(self.session, 1, kg_node_name="栈", course_id=1)
        row = self.session.get(OperationQuestion, 1)
        row.initial_state = {**row.initial_state, "_learning_identity": {"kg_id": 7, "uid": "stack"}}
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "push", "value": "A"}], db=self.db)
        self.assertTrue(result["mastery_recorded"])
        self.assertEqual(result["stuck_candidates"], [])
        mastery = self.session.get(StudentKnowledgeMastery, (7, 1, "栈"))
        self.assertIsNotNone(mastery)
        self.assertAlmostEqual(float(mastery.kg_degree), 4.0)  # 客观题口径：难度1 → 做对 4.00

    async def test_submit_wrong_step_emits_stuck_candidate(self):
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        _seed_question(self.session, 1, kg_node_name="栈", course_id=1)
        row = self.session.get(OperationQuestion, 1)
        row.initial_state = {**row.initial_state, "_learning_identity": {"kg_id": 7, "uid": "stack"}}
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "pop"}, {"op": "push", "value": "A"}], db=self.db)
        self.assertTrue(result["is_correct"])
        # 练习式语义：错步重试走通即入账（与做题闭环同口径），同时首错产出卡点候选
        self.assertTrue(result["mastery_recorded"])
        self.assertEqual(len(result["stuck_candidates"]), 1)
        cand = result["stuck_candidates"][0]
        self.assertEqual(cand["source"], "operation")
        self.assertEqual(cand["kg_node_name"], "栈")
        self.assertIn("第 1 步出错", cand["description"])
        mastery = self.session.get(StudentKnowledgeMastery, (7, 1, "栈"))
        self.assertAlmostEqual(float(mastery.kg_degree), 3.0)  # 难度1 一次通过=4.0；错步后通过 −1.0

    async def test_submit_without_node_skips_ledger(self):
        _seed_question(self.session, 1)  # 无 kg_node_name
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "pop"}, {"op": "push", "value": "A"}], db=self.db)
        self.assertFalse(result["mastery_recorded"])
        self.assertEqual(result["stuck_candidates"], [])  # 无挂接知识点不产卡点

    async def test_mastery_falls_back_to_first_course(self):
        self.session.add(Course(course_id=5, course_name="数据结构", kg_id=None))
        _seed_question(self.session, 1, kg_node_name="链表", course_id=None)  # 通用题
        self.session.commit()
        result = await self.svc.submit(stu_id=7, question_id=1,
                                       actions=[{"op": "push", "value": "A"}], db=self.db)
        self.assertFalse(result["mastery_recorded"])
        self.assertIsNone(self.session.get(StudentKnowledgeMastery, (7, 5, "链表")))

    # ---------------- AI 草稿（M2/M3） ----------------

    def test_validate_draft_gates(self):
        good = {
            "title": "按位插入", "description": "链表 [A, B] 依次执行：在第 3 位插入 X → 删除第 1 位。",
            "structure_type": "linked_list",
            "initial_state": {"type": "linked_list", "slots": ["A", "B"]},
            "expected_ops": [{"op": "insert_at", "pos": 3, "value": "X"}],
            "values_pool": ["X"],
        }
        self.assertEqual(OperationService.validate_draft(good), [])
        no_title = {**good, "title": "  "}
        self.assertIn("标题", OperationService.validate_draft(no_title)[0])
        no_desc = {**good, "description": "  "}
        # 题面陈述强制非空（模拟执行型拍板：期望序列必须由题面明示，否则=猜谜）
        self.assertIn("题面陈述", OperationService.validate_draft(no_desc)[0])
        mismatch = {**good, "structure_type": "tree_traversal"}
        self.assertIn("不一致", OperationService.validate_draft(mismatch)[0])
        stack_type = {**good, "structure_type": "stack",
                      "initial_state": {"type": "stack", "slots": [None, None], "top": -1},
                      "expected_ops": [{"op": "push", "value": "A"}]}
        self.assertIn("只支持", OperationService.validate_draft(stack_type)[0])
        unwalkable = {**good, "expected_ops": [{"op": "insert_at", "pos": 9, "value": "X"}]}
        self.assertIn("走不通", OperationService.validate_draft(unwalkable)[0])

    async def test_ingest_drafts_validates_and_inserts(self):
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.commit()
        good = {
            "title": "按位插入", "description": "链表 [A, B] 依次执行：在第 3 位插入 X。",
            "structure_type": "linked_list",
            "initial_state": {"type": "linked_list", "slots": ["A", "B"]},
            "expected_ops": [{"op": "insert_at", "pos": 3, "value": "X"}],
            "values_pool": ["X"], "hint": " ", "difficulty": 9, "kg_node_name": "单链表",
        }
        bad_title = {**good, "title": "坏题", "expected_ops": [{"op": "insert_at", "pos": 9, "value": "X"}]}
        bad_desc = {**good, "title": "没题面的题", "description": "  "}
        result = await self.svc.ingest_drafts([good, bad_title, bad_desc], db=self.db)
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["skipped"], 2)
        row = self.session.get(OperationQuestion, result["ids"][0])
        self.assertEqual(row.structure_type, "linked_list")
        self.assertEqual(row.difficulty, 5)  # clamp 上限
        self.assertIsNone(row.hint)  # 空白提示归一为 None
        self.assertIn("依次执行", row.description)  # 题面陈述落库
        self.assertEqual(row.kg_node_name, "单链表")

    async def test_ingest_rejects_bad_batch(self):
        with self.assertRaises(ValueError):
            await self.svc.ingest_drafts([], db=self.db)
        with self.assertRaises(ValueError):
            await self.svc.ingest_drafts([{"x": 1}] * 11, db=self.db)


if __name__ == "__main__":
    unittest.main()
