"""全章节通用学习任务 Phase 1：只读目标解析单测。"""
import unittest

from app.schemas.learning_target import ResolveTarget, TargetLearner
from app.services.learning_target_service import (
    _practice_match,
    build_index,
    build_resolution,
    match_target,
)
from app.services.learning_capabilities import capability_for_node


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
        {"id": "ch3", "name": "第3章 栈和队列", "type": "Chapter", "uid": "u-ch3"},
        {"id": "s33", "name": "3.3 队列的定义与实现", "type": "Chapter", "uid": "u-33"},
        {"id": "q", "name": "循环队列", "type": "DataStructure", "uid": "u-q"},
        {"id": "q2", "name": "假溢出", "type": "Concept", "uid": "u-q2"},
        {"id": "ch5", "name": "第5章 树和二叉树", "type": "Chapter", "uid": "u-ch5"},
        {"id": "s56", "name": "5.6 哈夫曼树与哈夫曼编码", "type": "Chapter", "uid": "u-56"},
        {"id": "s57", "name": "5.7 并查集", "type": "Chapter", "uid": "u-57"},
        {"id": "h", "name": "哈夫曼树", "type": "DataStructure", "uid": "u-h"},
        {"id": "h2", "name": "哈夫曼编码", "type": "Algorithm", "uid": "u-h2"},
        {"id": "u", "name": "并查集", "type": "DataStructure", "uid": "u-u"},
        {"id": "ch7", "name": "第7章 查找", "type": "Chapter", "uid": "u-ch7"},
        {"id": "s72", "name": "7.2 线性表上的查找", "type": "Chapter", "uid": "u-72"},
        {"id": "b", "name": "折半查找", "type": "Algorithm", "uid": "u-b"},
        {"id": "ch8", "name": "第8章 排序", "type": "Chapter", "uid": "u-ch8"},
        {"id": "s82", "name": "8.2 插入排序", "type": "Chapter", "uid": "u-82"},
        {"id": "s31", "name": "3.1 栈的定义与实现", "type": "Chapter", "uid": "u-31"},
        {"id": "linkedstack", "name": "链栈", "type": "DataStructure", "uid": "u-lstack"},
        {"id": "s34", "name": "3.4 栈与队列的比较", "type": "Chapter", "uid": "u-34"},
        {"id": "s35", "name": "3.5 队列与栈的综合应用", "type": "Chapter", "uid": "u-35"},
        {"id": "stack", "name": "栈", "type": "DataStructure", "uid": "u-stack"},
        {"id": "ext", "name": "常见二叉树类型", "type": "Chapter", "uid": "u-ext"},
        {"id": "bst", "name": "二叉搜索树", "type": "DataStructure", "uid": "u-bst"},
        {"id": "s13", "name": "1.3 算法及其特性", "type": "Chapter", "uid": "u-13"},
        {"id": "algo", "name": "算法", "type": "Concept", "uid": "u-algo"},
        {"id": "s14", "name": "1.4 时间复杂度", "type": "Chapter", "uid": "u-14"},
        {"id": "tc", "name": "时间复杂度", "type": "Concept", "uid": "u-tc"},
        {"id": "s65", "name": "6.5 最短路径", "type": "Chapter", "uid": "u-65"},
        {"id": "extsp", "name": "图的最短路径补充", "type": "Chapter", "uid": "u-extsp"},
        {"id": "sp", "name": "最短路径", "type": "Concept", "uid": "u-sp"},
        {"id": "dij", "name": "Dijkstra算法", "type": "Algorithm", "uid": "u-dij"},
    ]
    edges = [
        {"source": "root", "target": "ch3", "relationship_name": "包含"},
        {"source": "ch3", "target": "s33", "relationship_name": "包含"},
        {"source": "s33", "target": "q", "relationship_name": "包含"},
        {"source": "s33", "target": "q2", "relationship_name": "包含"},
        {"source": "root", "target": "ch5", "relationship_name": "包含"},
        {"source": "ch5", "target": "s56", "relationship_name": "包含"},
        {"source": "ch5", "target": "s57", "relationship_name": "包含"},
        {"source": "s56", "target": "h", "relationship_name": "包含"},
        {"source": "s56", "target": "h2", "relationship_name": "包含"},
        {"source": "s57", "target": "u", "relationship_name": "包含"},
        {"source": "root", "target": "ch7", "relationship_name": "包含"},
        {"source": "ch7", "target": "s72", "relationship_name": "包含"},
        {"source": "s72", "target": "b", "relationship_name": "包含"},
        {"source": "root", "target": "ch8", "relationship_name": "包含"},
        {"source": "ch8", "target": "s82", "relationship_name": "包含"},
        {"source": "s82", "target": "b", "relationship_name": "包含"},
        {"source": "ch3", "target": "s31", "relationship_name": "包含"},
        {"source": "s31", "target": "linkedstack", "relationship_name": "包含"},
        {"source": "ch3", "target": "s34", "relationship_name": "包含"},
        {"source": "ch3", "target": "s35", "relationship_name": "包含"},
        {"source": "s31", "target": "stack", "relationship_name": "包含"},
        {"source": "s34", "target": "stack", "relationship_name": "包含"},
        {"source": "s35", "target": "stack", "relationship_name": "包含"},
        {"source": "root", "target": "ext", "relationship_name": "包含"},
        {"source": "ext", "target": "bst", "relationship_name": "包含"},
        {"source": "root", "target": "s13", "relationship_name": "包含"},
        {"source": "s13", "target": "algo", "relationship_name": "包含"},
        {"source": "root", "target": "s14", "relationship_name": "包含"},
        {"source": "s14", "target": "tc", "relationship_name": "包含"},
        {"source": "root", "target": "s65", "relationship_name": "包含"},
        {"source": "root", "target": "extsp", "relationship_name": "包含"},
        {"source": "extsp", "target": "sp", "relationship_name": "包含"},
        {"source": "s65", "target": "dij", "relationship_name": "包含"},
    ]
    return {"nodes": nodes, "edges": edges}


class GraphIndexTests(unittest.TestCase):
    def test_unique_names_and_sections(self):
        index = build_index(_graph())
        self.assertIn("循环队列", index.nodes_by_name)
        self.assertIn("3.3 队列的定义与实现", index.sections)
        self.assertNotIn("3.3", index.sections)

    def test_duplicate_name_is_not_unique(self):
        data = _graph()
        data["nodes"].append({"id": "q-dup", "name": "循环队列", "type": "DataStructure", "uid": "u-q2"})
        index = build_index(data)
        self.assertNotIn("循环队列", index.nodes_by_name)

    def test_sections_are_direct_parents(self):
        index = build_index(_graph())
        node = index.nodes_by_name["折半查找"]
        from app.services.learning_target_service import _direct_sections
        names = {row["name"] for row in _direct_sections(index, node)}
        self.assertEqual(names, {"7.2 线性表上的查找", "8.2 插入排序"})


class MatchTargetTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index(_graph())

    def _match(self, **kwargs):
        return match_target(self.index, ResolveTarget(course_id=1, **kwargs))

    def test_circular_counter_resolves(self):
        match = self._match(object="循环队列", goal="用计数器方案推演入队出队")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "3.3 队列的定义与实现")
        self.assertEqual(match.capability.capability_id, "queue.circular_counter")

    def test_circular_without_method_needs_clarification(self):
        match = self._match(object="循环队列")
        self.assertEqual(match.status, "needs_clarification")
        self.assertIn("method_required", match.reasons)

    def test_circular_spare_slot_is_method_mismatch(self):
        match = self._match(object="循环队列", goal="留空一格方案下队满条件")
        self.assertEqual(match.status, "unsupported_capability")
        self.assertIn("method_mismatch", match.reasons)
        self.assertIn("留空一格", match.near_miss)

    def test_huffman_wpl_resolves(self):
        match = self._match(object="哈夫曼树", action="计算 WPL")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "5.6 哈夫曼树与哈夫曼编码")
        self.assertEqual(match.capability.capability_id, "tree.huffman_wpl")

    def test_huffman_encoding_is_action_mismatch(self):
        match = self._match(object="哈夫曼树", goal="给出哈夫曼编码")
        self.assertEqual(match.status, "unsupported_capability")
        self.assertIn("action_mismatch", match.reasons)

    def test_binary_exit_prefers_72_not_82(self):
        match = self._match(object="折半查找", action="失败退出边界")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "7.2 线性表上的查找")

    def test_shortest_path_phrase_prefers_specific_section(self):
        match = self._match(
            goal="带我过一遍图的最短路径算法",
            object="图的最短路径算法",
            action="过一遍",
            constraints=["过一遍图的最短路径算法"],
        )
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "6.5 最短路径")
        self.assertEqual(match.capability.capability_id, "section.6.5")

    def test_shortest_path_phrase_without_object_uses_longest_match(self):
        match = self._match(goal="带我过一遍图的最短路径算法")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "6.5 最短路径")
        self.assertEqual(match.capability.capability_id, "section.6.5")

    def test_shortest_path_algorithm_phrase_resolves_65(self):
        match = self._match(goal="最短路径算法怎么算", object="最短路径算法")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "6.5 最短路径")
        self.assertEqual(match.capability.capability_id, "section.6.5")

    def test_algorithm_complexity_phrase_prefers_complexity_node(self):
        match = self._match(goal="算法的时间复杂度", object="算法的时间复杂度")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "1.4 时间复杂度")
        self.assertEqual(match.capability.capability_id, "section.1.4")

    def test_outline_external_object_reports_section_not_in_outline(self):
        match = self._match(object="二叉搜索树")
        self.assertEqual(match.status, "unsupported_capability")
        self.assertIn("section_not_in_outline", match.reasons)

    def test_algorithm_characteristics_phrase_resolves_13(self):
        match = self._match(goal="学习算法及其特性", object="算法及其特性")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "1.3 算法及其特性")
        self.assertEqual(match.capability.capability_id, "section.1.3")

    def test_binary_insert_sort_is_action_mismatch(self):
        match = self._match(object="折半查找", action="折半插入排序")
        self.assertEqual(match.status, "unsupported_capability")
        self.assertIn("action_mismatch", match.reasons)

    def test_stack_needs_section_clarification(self):
        match = self._match(node_uid="u-stack")
        self.assertEqual(match.status, "needs_clarification")
        self.assertIn("section_ambiguous", match.reasons)
        self.assertEqual({row["name"] for row in match.section_options}, {
            "3.1 栈的定义与实现", "3.4 栈与队列的比较", "3.5 队列与栈的综合应用"
        })

    def test_missing_node_is_rejected(self):
        match = self._match(node_uid="u-missing")
        self.assertEqual(match.status, "rejected")
        self.assertIn("source_unavailable", match.reasons)

    def test_union_find_explicit_node_resolves(self):
        match = self._match(node_uid="u-u")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "5.7 并查集")
        self.assertEqual(match.capability.capability_id, "section.5.7")

    def test_union_find_resolves_with_reviewed_action(self):
        match = self._match(object="并查集", action="路径压缩")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "5.7 并查集")
        self.assertEqual(match.capability.capability_id, "section.5.7")

    def test_confirmed_node_without_action_resolves_explicit_target(self):
        match = self._match(node_uid="u-b")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "7.2 线性表上的查找")
        self.assertEqual(match.capability.capability_id, "search.binary_exit")

    def test_explicit_section_selection_resolves_without_action(self):
        match = self._match(node_uid="u-31", goal="学习栈")
        self.assertEqual(match.status, "resolved")
        self.assertEqual(match.section["name"], "3.1 栈的定义与实现")
        self.assertEqual(match.capability.capability_id, "section.3.1")

    def test_object_ambiguity_returns_section_options(self):
        match = self._match(object="算法链栈")
        self.assertEqual(match.status, "needs_clarification")
        self.assertIn("object_ambiguous", match.reasons)
        names = {row["name"] for row in match.section_options}
        self.assertIn("1.3 算法及其特性", names)
        self.assertIn("3.1 栈的定义与实现", names)

    def test_capability_for_node(self):
        self.assertEqual(capability_for_node("循环队列").capability_id, "queue.circular_counter")
        self.assertIsNone(capability_for_node("栈"))


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index(_graph())

    def test_resolved_with_counts_and_gap(self):
        match = match_target(self.index, ResolveTarget(
            course_id=1, object="循环队列", goal="用计数器方案推演入队出队"
        ))
        result = build_resolution(match, {
            "textbook_chunks": 8, "bank_questions": 6, "practice_questions": 1
        })
        self.assertEqual(result.status, "resolved")
        candidate = result.candidates[0]
        self.assertTrue(candidate.readiness.can_study)
        self.assertTrue(candidate.readiness.can_practice)
        self.assertTrue(candidate.readiness.can_verify)
        self.assertEqual(candidate.readiness.verification_rule, "queue.circular_counter.v1")
        self.assertEqual(candidate.readiness.planned_verification_rule, "queue.circular_counter.v1")
        self.assertNotIn("verification_not_implemented", candidate.readiness.gaps)

    def test_resolution_carries_personal_evidence_when_provided(self):
        match = match_target(self.index, ResolveTarget(
            course_id=1, object="循环队列", goal="用计数器方案推演入队出队"
        ))
        learner = TargetLearner(
            mastery_degree=3.0, answered=4, correct=3, wrong_count=1,
            open_stuck=1, review_due=1, progress_status="in_progress",
            verification_status="learned", reason="continue_active", priority=6.5,
        )
        result = build_resolution(match, {
            "textbook_chunks": 8, "bank_questions": 6, "practice_questions": 1
        }, learner)
        self.assertEqual(result.candidates[0].learner.mastery_degree, 3.0)
        self.assertEqual(result.candidates[0].learner.reason, "continue_active")
        self.assertEqual(result.candidates[0].learner.priority, 6.5)

    def test_no_resources_becomes_needs_resources(self):
        match = match_target(self.index, ResolveTarget(
            course_id=1, object="哈夫曼树", action="计算 WPL"
        ))
        result = build_resolution(match, {
            "textbook_chunks": 0, "bank_questions": 0, "practice_questions": 0
        })
        self.assertEqual(result.status, "needs_resources")
        self.assertIn("textbook_missing", result.candidates[0].readiness.gaps)

    def test_hidden_textbook_is_not_reported_as_missing(self):
        match = match_target(self.index, ResolveTarget(
            course_id=1, object="循环队列", goal="用计数器方案推演入队出队"
        ))
        result = build_resolution(match, {
            "textbook_chunks": 0, "textbook_total": 8,
            "bank_questions": 4, "bank_total": 6,
            "practice_questions": 1, "practice_total": 1,
        })
        self.assertEqual(result.status, "resolved")
        self.assertTrue(result.candidates[0].readiness.can_practice)
        self.assertFalse(result.candidates[0].readiness.can_study)
        self.assertIn("textbook_not_visible", result.candidates[0].readiness.gaps)
        self.assertIn("教材（当前账号不可见）", result.message)

    def test_hidden_practice_is_not_reported_as_missing(self):
        match = match_target(self.index, ResolveTarget(
            course_id=1, object="哈夫曼树", action="计算 WPL"
        ))
        result = build_resolution(match, {
            "textbook_chunks": 6, "textbook_total": 6,
            "bank_questions": 0, "bank_total": 5,
            "practice_questions": 0, "practice_total": 4,
        })
        self.assertEqual(result.status, "resolved")
        self.assertIn("practice_not_visible", result.candidates[0].readiness.gaps)
        self.assertIn("题库（当前账号不可见）", result.message)

    def test_outline_external_node_is_unsupported(self):
        match = match_target(self.index, ResolveTarget(course_id=1, node_uid="u-bst"))
        result = build_resolution(match, {
            "textbook_chunks": 4, "bank_questions": 0, "practice_questions": 0
        })
        self.assertEqual(result.status, "unsupported_capability")
        self.assertIn("section_not_in_outline", result.reasons)
        self.assertEqual(result.candidates, [])

    def test_section_ambiguity_has_options_without_candidate(self):
        match = match_target(self.index, ResolveTarget(course_id=1, node_uid="u-stack"))
        result = build_resolution(match)
        self.assertEqual(result.status, "needs_clarification")
        self.assertEqual(result.candidates, [])
        self.assertEqual(len(result.section_options), 3)

    def test_action_required_keeps_candidate_for_confirmation(self):
        # “复习折半查找”只缺具体动作；后端仍要返回唯一审核候选，前端才能一键确认。
        match = match_target(self.index, ResolveTarget(course_id=1, object="折半查找", goal="复习"))
        result = build_resolution(match)
        self.assertEqual(result.status, "needs_clarification")
        self.assertIn("action_required", result.reasons)
        self.assertEqual(len(result.candidates), 1)
        self.assertEqual(result.candidates[0].capability_id, "search.binary_exit")
        self.assertEqual(result.candidates[0].section_name, "7.2 线性表上的查找")
        self.assertIn("low/high", result.candidates[0].action)

    def test_practice_filter_excludes_near_methods(self):
        queue = capability_for_node("循环队列")
        self.assertTrue(_practice_match("循环队列元素个数的计算公式", queue))
        self.assertFalse(_practice_match("采用牺牲一个存储单元方案的循环队列", queue))
        huffman = capability_for_node("哈夫曼树")
        self.assertTrue(_practice_match("其哈夫曼树的带权路径长度 WPL 为？", huffman))
        self.assertFalse(_practice_match("具有 10 个叶结点的哈夫曼树共有几个结点", huffman))
        binary = capability_for_node("折半查找")
        self.assertTrue(_practice_match("查找失败时 low 和 high 的退出边界", binary))
        self.assertFalse(_practice_match("折半查找的平均查找长度", binary))


if __name__ == "__main__":
    unittest.main()
