"""自由目标范围判定：单节/章节/整门课与裸主题边界。"""
import unittest

from app.schemas.learning_goal import GoalSummary
from app.services.learning_goal_scope import classify_goal_scope
from app.services.learning_target_service import build_index


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
        {"id": "ch3", "name": "第3章 栈和队列", "type": "Chapter", "uid": "u-3"},
        {"id": "ch4", "name": "第4章 串、数组和广义表", "type": "Chapter", "uid": "u-4"},
        {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
        {"id": "s31", "name": "3.1 栈的定义与实现", "type": "Chapter", "uid": "u-3.1"},
    ]
    edges = [
        {"source": "root", "target": "ch3", "relationship_name": "包含"},
        {"source": "root", "target": "ch6", "relationship_name": "包含"},
        {"source": "ch3", "target": "s31", "relationship_name": "包含"},
    ]
    for index, (code, title) in enumerate((
        ("6.1", "图的定义与基本术语"), ("6.2", "图的存储结构"), ("6.3", "图的遍历"),
        ("6.4", "最小生成树"), ("6.5", "最短路径"), ("6.6", "拓扑排序与关键路径"),
    ), start=1):
        node_id = f"s6{index}"
        nodes.append({"id": node_id, "name": f"{code} {title}", "type": "Chapter", "uid": f"u-{code}"})
        edges.append({"source": "ch6", "target": node_id, "relationship_name": "包含"})
    nodes.append({"id": "n65", "name": "最短路径算法", "type": "DataStructure", "uid": "u-n65"})
    edges.append({"source": "s65", "target": "n65", "relationship_name": "包含"})
    nodes.append({"id": "n-bst", "name": "二叉搜索树", "type": "DataStructure", "uid": "u-bst"})
    edges.append({"source": "root", "target": "n-bst", "relationship_name": "包含"})
    return {"nodes": nodes, "edges": edges}


def _summary(obj="最短路径", action="计算最短路径"):
    return GoalSummary(status="intent", object=obj, action=action, constraints=[], uncovered=[], question="")


class GoalScopeTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index(_graph())

    def classify(self, text, summary=None):
        return classify_goal_scope(self.index, 1, text, summary or _summary())

    def test_section_code_wins_over_chapter_marker(self):
        scope = self.classify("第6章 6.5 最短路径", _summary("最短路径", "计算"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "section")
        self.assertEqual(scope.section_name, "6.5 最短路径")
        self.assertEqual(scope.reason, "section_code")

    def test_chapter_number_resolves_chapter(self):
        scope = self.classify("复习第6章 图", _summary("图", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapter")
        self.assertEqual(scope.chapter_name, "第6章 图")
        self.assertEqual(scope.reason, "chapter_marker")

    def test_chapter_suffix_resolves_chapter(self):
        scope = self.classify("图这一章怎么复习", _summary("图", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapter")
        self.assertEqual(scope.chapter_name, "第6章 图")

    def test_chapter_title_component_resolves_chapter(self):
        scope = self.classify("带我复习串这一章", _summary("串", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapter")
        self.assertEqual(scope.chapter_name, "第4章 串、数组和广义表")

    def test_chapter_uses_summary_object_when_sentence_has_no_title(self):
        scope = self.classify("带我复习这一章", _summary("串", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapter")
        self.assertEqual(scope.chapter_name, "第4章 串、数组和广义表")

    def test_unrelated_phrase_is_not_forced_to_a_chapter(self):
        scope = self.classify("图书这一章", _summary("图书", "复习"))
        self.assertEqual(scope.status, "needs_clarification")
        self.assertEqual(scope.reason, "chapter_ambiguous")

    def test_course_marker_resolves_course(self):
        scope = self.classify("两周复习完整本数据结构", _summary("数据结构", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "course")
        self.assertEqual(scope.reason, "course_marker")

    def test_named_whole_course_takes_priority_over_summary_topic(self):
        scope = self.classify(
            "带我复习整门数据结构课程", _summary("数据结构的基本概念", "复习")
        )
        self.assertEqual((scope.status, scope.kind, scope.reason), ("resolved", "course", "course_marker"))

    def test_multiple_chapters_resolve_as_multi_scope(self):
        scope = self.classify("第3章和第6章", _summary("栈和图", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapters")
        self.assertEqual([item.name for item in scope.options], ["第3章 栈和队列", "第6章 图"])
        self.assertIn("多章目标", scope.message)

    def test_partially_missing_chapters_need_clarification(self):
        scope = self.classify("第3章和第9章", _summary("栈和未知", "复习"))
        self.assertEqual(scope.status, "needs_clarification")
        self.assertEqual(scope.kind, "chapter")
        self.assertEqual([item.name for item in scope.options], ["第3章 栈和队列"])

    def test_ordered_chapters_preserve_sequence(self):
        scope = self.classify("先复习第6章，再复习第3章", _summary("图和栈", "复习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "chapters")
        self.assertEqual([item.name for item in scope.options], ["第6章 图", "第3章 栈和队列"])
        self.assertEqual(scope.reason, "sequence")

    def test_ordered_sections_preserve_sequence(self):
        scope = self.classify("先学6.2，再学6.1", _summary("图的存储与定义", "学习"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "sections")
        self.assertEqual([item.name for item in scope.options],
                         ["6.2 图的存储结构", "6.1 图的定义与基本术语"])
        self.assertEqual(scope.reason, "sequence")

    def test_ambiguous_sequence_is_not_guessed(self):
        scope = self.classify("先复习栈，再学图", _summary("栈和图", "复习"))
        self.assertEqual(scope.status, "unsupported")
        self.assertEqual(scope.reason, "sequence_ambiguous")

    def test_mixed_sequence_is_not_guessed(self):
        scope = self.classify("先复习第3章，再学6.2", _summary("栈和图", "复习"))
        self.assertEqual(scope.status, "unsupported")
        self.assertEqual(scope.reason, "sequence_mixed")

    def test_section_title_wins_inside_algorithm_name(self):
        scope = self.classify("最短路径算法", _summary("最短路径算法", "计算"))
        self.assertEqual(scope.status, "resolved")
        self.assertEqual(scope.kind, "section")
        self.assertEqual(scope.section_name, "6.5 最短路径")
        self.assertEqual(scope.reason, "section_title")

    def test_unlocated_course_node_is_not_outside_the_course(self):
        scope = self.classify("二叉搜索树", _summary("二叉搜索树", "学习"))
        self.assertEqual(scope.status, "needs_clarification")
        self.assertEqual(scope.reason, "section_unlocated")
        self.assertNotEqual(scope.kind, "chapter")
        self.assertIn("课程图谱", scope.message)

    def test_missing_section_code_reports_outline_boundary(self):
        scope = self.classify("9.9 不存在的章节", _summary("不存在", "学习"))
        self.assertEqual(scope.status, "unsupported")
        self.assertEqual(scope.reason, "section_not_in_outline")

    def test_duration_decimal_is_not_treated_as_section_code(self):
        scope = self.classify("我只有1.5小时学习栈", _summary("栈", "学习"))
        self.assertNotEqual(scope.reason, "section_not_in_outline")

    def test_missing_chapter_number_is_unsupported(self):
        scope = self.classify("第9章 没有这一章", _summary("不存在", "学习"))
        self.assertEqual(scope.status, "unsupported")
        self.assertEqual(scope.reason, "chapter_missing")


if __name__ == "__main__":
    unittest.main()
