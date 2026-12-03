import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_alignment import calibrated, claim, derive_verdict


class GoalAlignmentToolTests(unittest.TestCase):
    def setUp(self):
        self.item = claim("T01", "用列优先计算数组元素地址", "calculate",
                          [{"excerpt": "行优先公式。"}, {"excerpt": "列优先公式。"}])
        self.row = {"id": "T01", "action": "match",
                    "method": {"phrase": "计算数组元素地址", "relation": "supported", "sentence": "S2"},
                    "condition": {"phrase": "列优先", "relation": "supported", "sentence": "S2"}}

    def test_cross_case_sentence_and_generated_phrase_are_rejected(self):
        self.assertIsNone(derive_verdict(dict(self.row, condition=dict(self.row["condition"], sentence="S3")), self.item))
        self.assertIsNone(derive_verdict(dict(self.row, condition=dict(self.row["condition"], phrase="列主序")), self.item))

    def test_match_requires_supported_method_and_conditions(self):
        self.assertEqual(derive_verdict(self.row, self.item), "supported")
        contradiction = dict(self.row, condition=dict(self.row["condition"], relation="contradicted", sentence="S1"))
        self.assertEqual(derive_verdict(contradiction, self.item), "missing_method")
        self.assertEqual(derive_verdict(dict(self.row, action="different"), self.item), "wrong_action")
        self.assertIsNone(derive_verdict(dict(self.row, method=dict(self.row["method"], relation="missing")), self.item))

    def test_calibration_checks_condition_sentence_not_just_verdict(self):
        labels = [{"id": str(i), "condition": "列优先", "sources": ["row", "column"],
                   "condition_source": "column", "expected": "supported" if i < 6 else "missing_method"}
                  for i in range(12)]
        verdicts = {r["id"]: r["expected"] for r in labels}
        traces = {r["id"]: self.row for r in labels[:6]}
        self.assertTrue(calibrated(labels, verdicts, traces)["passed"])
        wrong_source = dict(self.row, condition=dict(self.row["condition"], sentence="S1"))
        traces.update({"1": wrong_source, "2": wrong_source})
        self.assertFalse(calibrated(labels, verdicts, traces)["passed"])
        self.assertFalse(calibrated(labels, verdicts | {"11": "supported"})["passed"])


if __name__ == "__main__":
    unittest.main()
