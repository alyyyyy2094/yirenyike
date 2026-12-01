"""树、Floyd/Prim 和排序检查点的纯函数回归。"""
import unittest

from app.services.learning_checkpoint_coaching import checkpoint_issue, checkpoint_method, checkpoint_preview
from app.services.learning_verification_rules import generate_variants, instance_content


def _content(capability_id, method):
    instance = generate_variants(capability_id, 1, f"checkpoint:{method}", method=method, minimum=1)[0]
    return instance_content(instance)


def _section_content(capability_id, seed, suitable=None):
    instance = generate_variants(capability_id, 1, f"checkpoint:{seed}", minimum=1, suitable=suitable)[0]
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

    def test_heap_sort_reports_heap_write_back(self):
        content = _content("section.8.4", "heap_sort")
        self.assertEqual(checkpoint_method(content), "sort_trace")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertEqual(issue.skill, "sort:pointer")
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

    def test_doubly_pointer_locates_the_first_wrong_pointer_or_node(self):
        content = _content("section.2.4", "doubly_delete")
        self.assertEqual(checkpoint_method(content), "doubly_pointer")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertTrue(issue.skill.startswith(("ptr:", "seq:")), issue.skill)
        preview, _, correct = checkpoint_preview("doubly_pointer", issue, "stable", content=content)
        self.assertIn("双链表", preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_linked_insert_locates_head_or_first_different_node(self):
        content = _section_content("section.2.3", "linked")
        self.assertEqual(checkpoint_method(content), "linked_insert")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertIn(issue.skill.split(":", 1)[0], {"ptr", "seq"})
        preview, _, correct = checkpoint_preview("linked_insert", issue, "stable", content=content)
        self.assertIn("单链表", preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_stack_locates_top_or_first_different_element(self):
        content = _section_content("section.3.1", "stack")
        self.assertEqual(checkpoint_method(content), "stack_ops")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertIn(issue.skill, {"top", *{f"seq:{index}" for index in range(8)}})
        preview, _, correct = checkpoint_preview("stack_ops", issue, "stable", content=content)
        self.assertIn("栈", preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_threaded_inorder_locates_successor_or_predecessor(self):
        content = _content("section.5.3", "threaded_inorder")
        self.assertEqual(checkpoint_method(content), "threaded_inorder")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertIn(issue.skill, {"thread:successor", "thread:predecessor"})
        self.assertIn("中序", issue.label)
        preview, _, correct = checkpoint_preview("threaded_inorder", issue, "stable", content=content)
        self.assertIn("线索化", preview["question"])
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_sorting_checkpoints_cover_write_pointer_range_and_stability(self):
        cases = (
            ("section.8.2", None, "sort:write"),
            ("section.8.3", None, "sort:pointer"),
            ("section.8.4", None, "sort:write"),
            ("section.8.4", "heap_sort", "sort:pointer"),
            ("section.8.5", "merged", "sort:write"),
            ("section.8.5", "merge_sort_full", "sort:range"),
            ("section.8.6", None, "sort:stable"),
            ("section.8.6", "radix_sort_full", "sort:stable"),
            ("section.8.2", "shell_sort", "sort:pointer"),
        )
        for capability, method, expected_skill in cases:
            with self.subTest(capability=capability, method=method):
                if method == "merged":
                    content = _section_content(
                        capability, "sorting", suitable=lambda item: item.source["instance"].get("ask") == "merged")
                else:
                    content = _content(capability, method) if method else _section_content(capability, "sorting")
                self.assertEqual(checkpoint_method(content), "sort_trace")
                issue = checkpoint_issue(content, _wrong(content))
                self.assertIsNotNone(issue)
                self.assertEqual(issue.skill, expected_skill)
                self.assertTrue(issue.hint)
                preview, _, correct = checkpoint_preview("sort_trace", issue, "stable", content=content)
                self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_sort_stability_uses_the_stability_rule(self):
        content = _section_content("section.8.1", "stable")
        self.assertEqual(checkpoint_method(content), "sort_stability")
        issue = checkpoint_issue(content, _wrong(content))
        self.assertIsNotNone(issue)
        self.assertEqual(issue.skill, "stable")
        self.assertIn("稳定", issue.hint)
        preview, _, correct = checkpoint_preview("sort_stability", issue, "stable", content=content)
        self.assertIn(correct, {option["value"] for option in preview["options"]})

    def test_unknown_rule_has_no_checkpoint(self):
        content = {"source": {"kind": "verified_variant", "rule_id": "section.1.1.v1",
                              "rule_version": "v1", "instance": {}}}
        self.assertIsNone(checkpoint_method(content))
        self.assertIsNone(checkpoint_issue(content, "A"))


if __name__ == "__main__":
    unittest.main()
