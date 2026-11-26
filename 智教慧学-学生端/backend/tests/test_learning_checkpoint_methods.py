"""树、Floyd/Prim 和排序检查点的纯函数回归。"""
import unittest

from app.services.learning_checkpoint_coaching import checkpoint_issue, checkpoint_method, checkpoint_preview
from app.services.learning_verification_rules import generate_variants, instance_content


def _content(capability_id, method):
    instance = generate_variants(capability_id, 1, f"checkpoint:{method}", method=method, minimum=1)[0]
    return instance_content(instance)


def _wrong(content):
    return next(key for key in content["question_options"] if key != content["question_answer"])


class MethodCheckpointTests(unittest.TestCase):
    def test_inorder_reports_first_different_visit(self):
        content = _content("section.5.3", "inorder")
        self.assertEqual(checkpoint_method(content), "tree_order")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertTrue(issue.label.startswith("第 "))
        self.assertIn("左根右", issue.hint)
        preview, _, correct = checkpoint_preview("tree_order", issue, "stable", content=content)
        self.assertIn(issue.label, preview["question"])
        self.assertNotIn(content["source"]["instance"]["tree"], preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_floyd_locates_first_different_matrix_cell(self):
        content = _content("section.6.5", "floyd")
        self.assertEqual(checkpoint_method(content), "floyd")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertIn("D[", issue.label)
        self.assertIn("上一轮矩阵", issue.hint)
        preview, _, correct = checkpoint_preview("floyd", issue, "stable", content=content)
        self.assertIn("本轮只经", preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_prim_locates_first_different_edge_or_total(self):
        content = _content("section.6.4", "prim")
        self.assertEqual(checkpoint_method(content), "prim")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertTrue("条选入的边" in issue.label or "权值" in issue.label)
        self.assertIn("最小", issue.hint)
        preview, _, correct = checkpoint_preview("prim", issue, "stable", content=content)
        self.assertNotEqual(preview["question"], content["question_description"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_hash_wrap_preview_has_new_keys_and_recomputable_answer(self):
        from app.services.learning_checkpoint_coaching import CheckpointIssue

        issue = CheckpointIssue("原题落点", "wrap", "", "", "4", expected=0)
        preview, _, correct = checkpoint_preview("hash_probe", issue, "stable")
        self.assertIn("依次线性探测插入", preview["question"])
        self.assertEqual(next(item["text"] for item in preview["options"] if item["value"] == correct), "0")

    def test_heap_sort_reports_first_different_element(self):
        content = _content("section.8.4", "heap_sort")
        self.assertEqual(checkpoint_method(content), "sequence")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertIn("个元素", issue.label)
        self.assertIn("堆", issue.hint)

    def test_merge_preview_preserves_the_comparison_question_form(self):
        variant = generate_variants("section.8.5", 1, "merge-comparisons",
                                    suitable=lambda item: item.source["instance"].get("ask") == "comparisons")[0]
        content = instance_content(variant)
        issue = checkpoint_issue(content, _wrong(content))
        self.assertEqual(issue.label, "比较次数")
        preview, _, _ = checkpoint_preview("sequence", issue, "stable", content=content)
        self.assertIn("比较", preview["question"])
        self.assertNotEqual(preview["question"], content["question_description"])

    def test_unknown_rule_has_no_checkpoint(self):
        content = {"source": {"kind": "verified_variant", "rule_id": "section.1.1.v1",
                              "rule_version": "v1", "instance": {}}}
        self.assertIsNone(checkpoint_method(content))
        self.assertIsNone(checkpoint_issue(content, "A"))


if __name__ == "__main__":
    unittest.main()
