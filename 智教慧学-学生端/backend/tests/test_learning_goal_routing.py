import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_routing import calibration, chosen, covered, expand_passages, finish, parse_route


class GoalRoutingToolTests(unittest.TestCase):
    def test_question_belongs_only_to_clarification(self):
        confirm = {"status": "confirm", "action": "calculate", "passage": "1.1:p01"}
        self.assertEqual(parse_route({"id": "M01", "decision": confirm}), confirm)
        for row in (dict(confirm, question=""), {"status": "reject", "question": "还要吗？"},
                    {"status": "clarify", "question": "说明原理", "action": "explain"}):
            self.assertIsNone(parse_route({"id": "M01", "decision": row}))
        question = {"status": "clarify", "question": "要手推步骤还是实现代码？"}
        self.assertEqual(parse_route({"id": "M01", "decision": question}), question)

    def test_window_has_formula_and_condition_without_crossing_section(self):
        passages = {key: {"id": key, "section": key.split(":")[0], "excerpt": excerpt} for key, excerpt in (
            ("4.2:p01", "对称矩阵只存下三角。"), ("4.2:p02", "这里是下标公式。"),
            ("4.3:p01", "这一句是广义表的定义。"),
        )}
        window = expand_passages(passages)["4.2:p02"]
        self.assertEqual(window["parts"], ["4.2:p01", "4.2:p02"])
        recall = covered({"section": "4.2", "support": ["4.2:p02", "4.2:p01"]}, {"passages": [window]})
        self.assertFalse(recall["single_complete"])
        self.assertTrue(recall["window_complete"])

    def test_calibration_rejects_all_negative_or_leaky_judge(self):
        controls = [{"id": str(i), "expected": "supported" if i < 4 else "missing_method"} for i in range(8)]
        all_negative = {str(i): "missing_method" for i in range(8)}
        self.assertFalse(calibration(controls, all_negative)["passed"])
        adequate = all_negative | {str(i): "supported" for i in range(3)}
        self.assertTrue(calibration(controls, adequate)["passed"])
        self.assertFalse(calibration(controls, adequate | {"7": "supported"})["passed"])
        adequate.pop("7")
        self.assertFalse(calibration(controls, adequate)["passed"])

    def test_confirmation_needs_this_goals_evidence_and_supporting_verdict(self):
        decision = {"status": "confirm", "action": "trace", "passage": "2.8:p01"}
        source = {"id": "2.8:p01", "section": "2.8", "excerpt": "两个游标依次取较小值。"}
        absent = chosen(decision, {"passages": [dict(source, id="2.8:p02")]})
        self.assertEqual(finish(decision, absent, "supported", "手推有序合并")["reason"], "selection")
        pending = finish(decision, source, None, "手推有序合并")
        self.assertEqual((pending["status"], pending["goal"]), ("needs_evidence", "手推有序合并"))
        self.assertEqual(finish(decision, source, "supported", "手推有序合并")["source"], source)


if __name__ == "__main__":
    unittest.main()
