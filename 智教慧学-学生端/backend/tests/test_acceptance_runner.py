"""A01～A15 整组验收运行器的元数据回归。"""
import unittest

from tools.run_acceptance_a01_a15 import EXTERNAL_BLOCKING, SCENARIOS


class AcceptanceRunnerTests(unittest.TestCase):
    def test_all_fifteen_scenarios_are_registered(self):
        self.assertEqual(sorted(SCENARIOS), [f"A{index:02d}" for index in range(1, 16)])

    def test_every_scenario_has_evidence_and_title(self):
        for code, spec in SCENARIOS.items():
            self.assertTrue(spec["title"], code)
            self.assertGreaterEqual(len(spec["tests"]), 3, code)
            self.assertTrue(all("::" in node for node in spec["tests"]), code)

    def test_external_blockers_are_explicit_subset(self):
        self.assertTrue(EXTERNAL_BLOCKING.issubset(SCENARIOS))
        self.assertEqual(EXTERNAL_BLOCKING, {"A03", "A09", "A10", "A11", "A14", "A15"})
