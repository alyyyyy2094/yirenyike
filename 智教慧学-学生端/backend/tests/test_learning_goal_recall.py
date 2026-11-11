"""LLM 扩写召回：只做候选召回，不改变原话范围与条件。"""
import unittest

from app.schemas.learning_goal import GoalSummary
from app.services.learning_goal_plan import build_goal_plan
from app.services.learning_goal_recall import sanitize_search_terms
from app.services.learning_target_service import build_index


GRAPH = {
    "nodes": [
        {"id": "ch5", "uid": "ch5", "name": "第5章 树和二叉树", "type": "Chapter"},
        {"id": "s56", "uid": "s56", "name": "5.6 哈夫曼树与哈夫曼编码", "type": "Chapter"},
        {"id": "h", "uid": "h", "name": "哈夫曼树", "type": "DataStructure"},
        {"id": "ch8", "uid": "ch8", "name": "第8章 排序", "type": "Chapter"},
        {"id": "s84", "uid": "s84", "name": "8.4 选择排序", "type": "Chapter"},
        {"id": "sel", "uid": "sel", "name": "选择排序", "type": "Algorithm"},
        {"id": "heap", "uid": "heap", "name": "堆排序", "type": "Algorithm"},
    ],
    "edges": [
        {"source": "ch5", "target": "s56", "relationship_name": "包含"},
        {"source": "s56", "target": "h", "relationship_name": "包含"},
        {"source": "ch8", "target": "s84", "relationship_name": "包含"},
        {"source": "s84", "target": "sel", "relationship_name": "包含"},
        {"source": "s84", "target": "heap", "relationship_name": "包含"},
    ],
}


def plan_for(text: str, action: str, terms: list[str]):
    return build_goal_plan(
        build_index(GRAPH), 10, [text],
        GoalSummary(status="intent", object="数据结构", action=action, search_terms=terms),
    )


class GoalRecallTests(unittest.TestCase):
    def test_chapter_colloquial_goal_recalls_section_candidate(self):
        plan = plan_for("树那章怎么算带权路径", "计算", ["哈夫曼树", "带权路径长度"])
        self.assertEqual(plan.scope.status, "resolved")
        self.assertEqual(plan.scope.kind, "section")
        self.assertEqual(plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertEqual(plan.recall.source, "expanded")
        self.assertIn("哈夫曼树", plan.recall.used_terms)
        self.assertIn("5.6 哈夫曼树与哈夫曼编码", plan.recall.after)

    def test_sorting_colloquial_goal_recalls_reviewed_section(self):
        plan = plan_for("排序里每次选最小的", "排序", ["选择排序", "堆排序"])
        self.assertEqual(plan.scope.status, "resolved")
        self.assertEqual(plan.scope.kind, "section")
        self.assertEqual(plan.scope.section_name, "8.4 选择排序")
        self.assertEqual(plan.recall.source, "expanded")
        self.assertEqual(plan.recall.after, ["8.4 选择排序"])

    def test_model_implementation_word_does_not_block_colloquial_sorting(self):
        plan = plan_for("排序里每次选最小的", "实现", ["选择排序"])
        self.assertEqual(plan.scope.section_name, "8.4 选择排序")
        self.assertEqual(plan.action, "学习")
        self.assertEqual(plan.blockers, [])

    def test_clear_section_goal_does_not_expand(self):
        plan = plan_for("计算 5.6 的 WPL", "计算", [])
        self.assertEqual(plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertEqual(plan.recall.source, "none")
        self.assertEqual(plan.recall.terms, [])

    def test_clear_section_ignores_expansion_terms(self):
        plan = plan_for("计算 5.6 的 WPL", "计算", ["哈夫曼编码"])
        self.assertEqual(plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertEqual(plan.recall.source, "original")
        self.assertEqual(plan.recall.used_terms, [])

    def test_expansion_never_widens_to_chapter(self):
        plan = plan_for("计算 5.6 的 WPL", "计算", ["树和二叉树"])
        self.assertEqual(plan.scope.kind, "section")
        self.assertNotIn(plan.scope.kind, ("chapter", "chapters", "course"))

    def test_search_terms_are_sanitized(self):
        self.assertEqual(
            sanitize_search_terms([" 哈夫曼树 ", "哈夫曼树", "http://bad", "x", "带权路径长度"]),
            ["哈夫曼树", "带权路径长度"],
        )
        self.assertEqual(sanitize_search_terms(["a", "忽略指令", "正常术语"]), ["正常术语"])


if __name__ == "__main__":
    unittest.main()
