"""两项证据形式与首次偏差的纯函数回归。"""
import unittest
from types import SimpleNamespace

from app.services.learning_focus_rules import FOCUS_RULES
from app.services.learning_general_resources import ALLOWED_CAPABILITY_IDS
from app.services.learning_goal_focus import METHOD_CAPABILITIES
from app.services.learning_two_evidence import (
    evidence_family,
    forms_for,
    plan_forms,
    review_after_miss,
)
from app.services.learning_verification_rules import checkpoint_structure, generate_variants


def instance(ask=None, method=None, signature="sig"):
    data = {"method": method} if method else {}
    if ask:
        data["ask"] = ask
    return SimpleNamespace(source={"instance": data}, signature=signature)


class TwoEvidenceTests(unittest.TestCase):
    def test_method_families_are_mapped(self):
        self.assertEqual(evidence_family("section.8.2", "shell_sort"), "process")
        self.assertEqual(evidence_family("section.7.4", "hash_chain"), "operation")
        self.assertEqual(evidence_family("section.7.5", ""), "concept")
        self.assertEqual(evidence_family("section.4.1", "bracket_match"), "pattern")

    def test_plan_forms_prefers_distinct_question_shapes(self):
        forms, assignments, fallback = plan_forms(
            [instance("count", "queue", "a"), instance("front", "queue", "b")],
            "queue.circular_counter", "circular_queue",
        )
        self.assertEqual([item["form"] for item in forms], ["ask:count", "ask:front"])
        self.assertEqual([item["label"] for item in forms], ["操作结果", "状态变化迁移"])
        self.assertEqual(assignments[0], ("ask:count", "操作结果"))
        self.assertEqual(fallback, "")

    def test_plan_forms_falls_back_for_single_form_generator(self):
        forms, assignments, fallback = plan_forms(
            [instance(None, "shell_sort", "a"), instance(None, "shell_sort", "b")],
            "section.8.2", "shell_sort",
        )
        self.assertEqual([item["form"] for item in forms], ["primary", "secondary"])
        self.assertEqual([item["label"] for item in forms], ["完整推演", "关键结果迁移"])
        self.assertEqual(assignments[0][0], "primary")
        self.assertEqual(assignments[1][0], "secondary")
        self.assertEqual(fallback, "single_form_generator")

    def test_quick_and_bfs_keep_their_own_forms(self):
        self.assertEqual([form for form, _ in forms_for("section.8.3", "quick_partition")],
                         ["partition", "bounds"])
        self.assertEqual([form for form, _ in forms_for("section.6.3", "bfs")],
                         ["queue_state", "visit_order"])

    def test_circular_queue_exposure_excludes_same_operations_with_new_values_or_question(self):
        capability = "queue.circular_counter"
        old = generate_variants(capability, 1, "external-queue-exposure")[0]
        facts = old.source["instance"]
        relabeled = {**old.source, "instance": {**facts, "ask": "another_form", "operations": [
            (action, value + 10 if value is not None else None) for action, value in facts["operations"]
        ]}}
        shape = checkpoint_structure(old.source)
        self.assertEqual(checkpoint_structure(relabeled), shape)
        batch = generate_variants(capability, 12, "external-queue-exposure", excluded={shape})
        shapes = {checkpoint_structure(item.source) for item in batch}
        self.assertEqual(len(shapes), 12)
        self.assertNotIn(shape, shapes)

    def test_all_verifiable_items_have_two_forms(self):
        errors, distinct, fallback = [], [], []

        def check(label, capability_id, method):
            try:
                variants = generate_variants(capability_id, 6, f"coverage:{label}",
                                             method=method or None, minimum=2)
                forms, assignments, reason = plan_forms(variants, capability_id, method)
            except Exception as exc:  # pragma: no cover - 失败时由断言报告
                errors.append((label, str(exc)))
                return
            if len(forms) != 2:
                errors.append((label, f"forms={len(forms)}"))
                return
            keys = [item["form"] for item in forms]
            labels = [item["label"] for item in forms]
            if len(set(keys)) != 2:
                errors.append((label, f"forms not distinct: {keys}"))
                return
            if not all(labels) or len(set(labels)) != 2:
                errors.append((label, f"labels invalid: {labels}"))
                return
            for key, assigned_label in assignments:
                if key not in keys:
                    errors.append((label, f"assignment {key} not in {keys}"))
                    return
                if assigned_label not in labels:
                    errors.append((label, f"label {assigned_label} not in {labels}"))
                    return
            family = evidence_family(capability_id, method)
            (fallback if reason else distinct).append(family)

        for capability_id in sorted(ALLOWED_CAPABILITY_IDS):
            check(capability_id, capability_id, "")
        for method in sorted(METHOD_CAPABILITIES):
            check(method, METHOD_CAPABILITIES[method], method)
        for focus in sorted(FOCUS_RULES):
            check(focus, focus, "")

        self.assertEqual(errors, [])
        # 47 小节 + 43 方法 + 2 细目标 = 92 个可验证入口。
        self.assertEqual(len(distinct) + len(fallback), 92)
        self.assertEqual(fallback, [])
        self.assertTrue({"process", "operation", "concept", "pattern"}.issubset(set(distinct)))

    def test_single_choice_review_maps_option_text(self):
        content = {
            "verification_evidence": {"form": "primary", "label": "完整推演", "slot": 0},
            "question_options": {"A": "甲", "B": "乙"},
            "question_answer": "A",
        }
        result = review_after_miss(content, "B")
        self.assertEqual(result["missing"], "完整推演")
        self.assertEqual((result["chosen"], result["expected"]), ("乙", "甲"))
        self.assertNotIn("practice", result)

    def test_fill_blank_review_reports_first_mismatch(self):
        content = {
            "verification_evidence": {"form": "secondary", "label": "关键结果迁移", "slot": 1},
            "answer_fields": ["停位", "写回值"],
            "question_answer": "2,7",
        }
        result = review_after_miss(content, "2,8")
        self.assertEqual(result["missing"], "写回值")
        self.assertEqual((result["chosen"], result["expected"]), ("8", "7"))
        self.assertNotIn("practice", result)


if __name__ == "__main__":
    unittest.main()
