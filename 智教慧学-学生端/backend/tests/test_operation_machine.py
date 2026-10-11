"""结构操作状态机回归：单步转移 / 全序列复算 / 校验器 / 共享夹具漂移锚定。不用本机业务数据。

夹具 frontend/src/utils/operationFixtures.json 为前后端共享（前端 vitest 断言同一文件），
错误文案逐字比对——两端逻辑漂移在本测试期暴露（立项拍板记录四）。
种子题（operation_seeds）逐一过校验器，保证迁移内置数据自证可解。
"""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.operation import OperationQuestion, OperationRecord
from app.services.operation_seeds import OPERATION_SEEDS
from app.services.operation_service import (
    OperationService,
    apply_step,
    derive_values_pool,
    normalize_action,
    replay,
    validate_question_payload,
)

# 前后端共享夹具：backend/tests → 仓库根 → frontend/src/utils
FIXTURES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "operationFixtures.json"

STACK_EMPTY = {"type": "stack", "slots": [None, None], "top": -1}
QUEUE_EMPTY = {"type": "queue", "slots": [None, None], "front": 0, "rear": 0}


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

    def test_pure_function_no_mutation(self):
        import copy
        snapshot = copy.deepcopy(STACK_EMPTY)
        apply_step(STACK_EMPTY, {"op": "push", "value": "A"})
        self.assertEqual(STACK_EMPTY, snapshot)

    def test_normalize_action(self):
        self.assertEqual(normalize_action({"op": " push ", "value": 3}), {"op": "push", "value": "3"})
        self.assertIsNone(normalize_action({"op": "  "}))
        self.assertIsNone(normalize_action("push"))
        self.assertEqual(normalize_action({"op": "pop", "value": "x"}), {"op": "pop", "value": "x"})


class ReplaySharedFixturesTests(unittest.TestCase):
    """前后端共享夹具回归：复算结果与错误文案逐字锚定（TS 移植漂移在此暴露）。"""

    def setUp(self):
        self.data = json.loads(FIXTURES.read_text(encoding="utf-8"))

    def test_fixture_file_exists_with_cases(self):
        self.assertGreaterEqual(len(self.data["cases"]), 10)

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
                    self.assertEqual(result["final_state"]["slots"], run["final_slots"], case["name"])
                    for key, field in (("final_top", "top"), ("final_front", "front"), ("final_rear", "rear")):
                        if key in run:
                            self.assertEqual(result["final_state"][field], run[key], case["name"])
                    # 判定一致性：is_correct 为真时每个期望步骤最终都 ok
                    if result["is_correct"]:
                        self.assertTrue(all(s["ok"] for s in result["steps"]))

    def test_perfect_semantics(self):
        """一次通过 = is_correct 且无错步（first_wrong_idx 为空）；错步重试不算 perfect。"""
        clean = replay({"type": "stack", "slots": [None, None], "top": -1},
                       [{"op": "push", "value": "A"}], [{"op": "push", "value": "A"}])
        self.assertTrue(clean["is_correct"] and clean["first_wrong_idx"] is None)
        retried = replay({"type": "stack", "slots": [None, None], "top": -1},
                         [{"op": "push", "value": "A"}],
                         [{"op": "pop"}, {"op": "push", "value": "A"}])
        self.assertTrue(retried["is_correct"] and retried["first_wrong_idx"] == 0)

    def test_malformed_expected_raises(self):
        with self.assertRaises(ValueError):
            replay(STACK_EMPTY, ["push"], [])  # 非 dict 形态的期望步骤


class ValidatorTests(unittest.TestCase):
    def test_seeds_all_walkable(self):
        for seed in OPERATION_SEEDS:
            errors = validate_question_payload(seed["initial_state"], seed["expected_ops"], seed["values_pool"])
            self.assertEqual(errors, [], seed["title"])
            # 种子题 values_pool 必须覆盖全部入值（干扰项只能多不能少）
            self.assertTrue(set(derive_values_pool(seed["expected_ops"])) <= set(seed["values_pool"]), seed["title"])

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
            {"type": "queue", "slots": ["A", "B"], "front": 1, "rear": 2},   # front 之前非空
            {"type": "queue", "slots": ["A", "B"], "front": 0, "rear": 1},   # rear 之后非空
            {"type": "queue", "slots": [None, None], "front": 2, "rear": 1},  # front > rear
        ]
        for bad in cases:
            errors = validate_question_payload(bad, [{"op": "enqueue", "value": "X"}])
            self.assertEqual(len(errors), 1, str(bad))

    def test_reject_unimplemented_structure(self):
        errors = validate_question_payload({"type": "linked_list"}, [{"op": "insert"}])
        self.assertEqual(len(errors), 1)
        self.assertIn("未实现", errors[0])

    def test_reject_unknown_structure(self):
        self.assertEqual(len(validate_question_payload({"type": "heap"}, [])), 1)


def _seed_question(session: Session, qid: int, values_pool=None):
    session.add(OperationQuestion(
        id=qid, course_id=None, structure_type="stack", title=f"题{qid}",
        initial_state={"type": "stack", "slots": [None, None], "top": -1},
        expected_ops=[{"op": "push", "value": "A"}],
        values_pool=values_pool, enabled=True,
    ))


class OperationServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for table in (OperationQuestion, OperationRecord):
            table.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = OperationService()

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
        self.assertEqual(record.action_log, [{"op": "push", "value": "A"}])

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


if __name__ == "__main__":
    unittest.main()
