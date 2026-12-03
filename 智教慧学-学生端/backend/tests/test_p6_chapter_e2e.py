"""A605 八章逐包服务层端到端与跨方法/跨章登记。"""
import unittest

from tools.runbook.run_p6_chapter_e2e import run


class P6ChapterE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run()

    def test_all_eight_chapters_pass(self):
        self.assertEqual(self.report["summary"]["chapters"], 8)
        self.assertEqual(self.report["summary"]["packages"], 8)
        self.assertEqual(self.report["summary"]["failures"], 0)
        self.assertEqual(self.report["summary"]["status"], "passed")
        self.assertEqual(len(self.report["packages"]), 8)

    def test_variants_are_structurally_valid_and_unseen(self):
        self.assertGreaterEqual(self.report["summary"]["variants"], 72)
        for package in self.report["packages"]:
            for case in package["cases"]:
                self.assertEqual(case["status"], "passed", case)
                for variant in case["variants"]:
                    self.assertTrue(variant["answer_valid"])
                    self.assertTrue(variant["unseen"])
                    self.assertTrue(variant["signature"])

    def test_cross_method_and_cross_chapter_are_bound(self):
        self.assertTrue(all(item["status"] == "passed" for item in self.report["cross_method"]))
        self.assertTrue(all(item["signatures_differ"] for item in self.report["cross_method"]))
        self.assertTrue(all(item["status"] == "passed" for item in self.report["cross_chapter"]))
        self.assertTrue(all(item["different_capability"] and item["different_rule"]
                            for item in self.report["cross_chapter"]))


if __name__ == "__main__":
    unittest.main()
