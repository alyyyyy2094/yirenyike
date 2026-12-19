"""EP-4 反例搜索回归：BFS 真实小反例、not_found、unsupported、is_minimal 不虚报。"""
import unittest
from unittest.mock import patch

import test_mastery_batch  # noqa: F401

from app.services.learning_counterexample import find_counterexample
from app.services.learning_error_rules import rule_by_id, rules_for_method


class CounterexampleTests(unittest.TestCase):
    def setUp(self):
        self.bfs = rule_by_id("err:bfs:bfs.mark_on_dequeue")

    def test_bfs_found_real_small_counterexample_with_process_difference(self):
        result = find_counterexample(self.bfs)
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["rule_id"], self.bfs["id"])
        self.assertFalse(result["is_minimal"])  # 未穷举更小输入，绝不宣称最小
        self.assertEqual(result["minimality"], "not_proven")
        self.assertIn("edges", result["input"])
        self.assertLessEqual(len(result["input"]["vertices"]), 4)
        self.assertLessEqual(len(result["input"]["edges"]), 4)
        self.assertNotEqual(result["correct"], result["wrong"])
        self.assertIsNotNone(result["difference"])
        self.assertIn("path", result["difference"])
        # 错误过程确有重复入队，正确过程每个顶点只入队一次
        def counts(result_side):
            out = {}
            for event in result_side['events']:
                if event.get('action') == 'enqueue':
                    out[event['vertex']] = out.get(event['vertex'], 0) + 1
            return out
        self.assertTrue(all(n == 1 for n in counts(result["correct"]).values()))
        self.assertTrue(any(n > 1 for n in counts(result["wrong"]).values()))

    def test_not_found_when_bounds_exclude_cycle_and_is_minimal_false(self):
        result = find_counterexample(self.bfs, {"min_vertices": 3, "max_vertices": 3, "max_edges": 2})
        self.assertEqual(result["status"], "not_found")
        self.assertFalse(result["is_minimal"])
        self.assertEqual(result["minimality"], "not_proven")

    def test_unsupported_for_non_simulate_other_adapter_out_of_range_and_timeout(self):
        misconception = rules_for_method("bfs")[0]
        self.assertEqual(find_counterexample(misconception)["status"], "unsupported")
        dfs = rule_by_id("err:dfs:sim_directed_only")
        out = find_counterexample(dfs)
        self.assertEqual(out["status"], "unsupported")
        self.assertEqual(out["reason"], "no_counterexample_enumerator")
        too_big = find_counterexample(self.bfs, {"max_vertices": 5})
        self.assertEqual(too_big["status"], "unsupported")
        self.assertEqual(too_big["reason"], "bounds_out_of_supported_range")
        # 超时返回 unsupported，不编造 partial 结果
        with patch("app.services.learning_counterexample.time.monotonic", side_effect=[0.0, 1.0]):
            timeout = find_counterexample(
                self.bfs, {"min_vertices": 3, "max_vertices": 4, "max_edges": 4,
                           "time_limit_seconds": 0.5})
        self.assertEqual(timeout["status"], "unsupported")
        self.assertEqual(timeout["reason"], "timeout")
        self.assertNotIn("correct", timeout)


if __name__ == "__main__":
    unittest.main()
