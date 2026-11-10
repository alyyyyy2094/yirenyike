"""宽泛目标的可审核安排选项卡：只做纯函数回归，不连业务库。"""
import unittest

from fastapi import HTTPException

from app.schemas.learning_goal import ConfirmGoal, GoalSummary
from app.services.learning_confirmed_goal import confirmed_from_plan
from app.services.learning_goal_plan import build_goal_plan
from app.services.learning_target_service import build_index


GRAPH = {
    "nodes": [
        {"id": "ch3", "uid": "ch3", "name": "第3章 栈和队列", "type": "Chapter"},
        {"id": "s31", "uid": "s31", "name": "3.1 栈的定义与实现", "type": "Chapter"},
        {"id": "stack", "uid": "stack", "name": "栈", "type": "DataStructure"},
        {"id": "ch5", "uid": "ch5", "name": "第5章 树和二叉树", "type": "Chapter"},
        {"id": "s56", "uid": "s56", "name": "5.6 哈夫曼树与哈夫曼编码", "type": "Chapter"},
        {"id": "h", "uid": "h", "name": "哈夫曼树", "type": "DataStructure"},
        {"id": "ch7", "uid": "ch7", "name": "第7章 查找", "type": "Chapter"},
        {"id": "s72", "uid": "s72", "name": "7.2 线性表上的查找", "type": "Chapter"},
        {"id": "b", "uid": "b", "name": "折半查找", "type": "Algorithm"},
    ],
    "edges": [
        {"source": "ch3", "target": "s31", "relationship_name": "包含"},
        {"source": "s31", "target": "stack", "relationship_name": "包含"},
        {"source": "ch5", "target": "s56", "relationship_name": "包含"},
        {"source": "s56", "target": "h", "relationship_name": "包含"},
        {"source": "ch7", "target": "s72", "relationship_name": "包含"},
        {"source": "s72", "target": "b", "relationship_name": "包含"},
    ],
}


def plan_for(goal: str, action: str = "复习", object_name: str = "目标"):
    return build_goal_plan(
        build_index(GRAPH), 1, [goal],
        GoalSummary(status="intent", object=object_name, action=action),
    )


class GoalActionOptions(unittest.TestCase):
    def test_broad_huffman_goal_offers_wpl_and_coding(self):
        plan = plan_for("带我复习哈夫曼树")
        self.assertEqual(plan.scope.status, "needs_clarification")
        self.assertEqual(plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertEqual([item.option_id for item in plan.action_options],
                         ["tree.huffman_wpl", "tree.huffman_wpl:huffman_code"])
        self.assertTrue(plan.action_options[0].recommended)
        self.assertTrue(all(item.can_verify for item in plan.action_options))
        self.assertIn("有以下可审核安排", plan.action_question)

    def test_confirm_unique_wpl_option_resolves_section_and_action(self):
        plan = plan_for("带我复习哈夫曼树")
        confirmed = confirmed_from_plan(plan, ConfirmGoal(expected_turn=1, action_option_id="tree.huffman_wpl"))
        self.assertEqual(confirmed.plan.scope.status, "resolved")
        self.assertEqual(confirmed.plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertIsNone(confirmed.plan.node_uid)
        self.assertEqual(confirmed.plan.action, "计算哈夫曼树的带权路径长度 WPL")
        self.assertEqual(confirmed.plan.method, "")
        self.assertEqual(confirmed.plan.action_options, [])

    def test_confirm_huffman_coding_option_keeps_method(self):
        plan = plan_for("带我复习哈夫曼树")
        confirmed = confirmed_from_plan(
            plan, ConfirmGoal(expected_turn=1, action_option_id="tree.huffman_wpl:huffman_code"),
        )
        self.assertEqual(confirmed.plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        self.assertIsNone(confirmed.plan.node_uid)
        self.assertEqual(confirmed.plan.method, "huffman_code")
        self.assertIn("哈夫曼编码", confirmed.plan.evidence)

    def test_broad_binary_search_offers_reviewed_boundary(self):
        plan = plan_for("复习折半查找")
        self.assertEqual(plan.scope.section_name, "7.2 线性表上的查找")
        self.assertEqual([item.option_id for item in plan.action_options], ["search.binary_exit"])
        self.assertIn("low/high", plan.action_options[0].action)

    def test_broad_huffman_coding_keeps_coding_card(self):
        plan = plan_for("复习哈夫曼编码", object_name="哈夫曼树")
        self.assertEqual(plan.scope.section_name, "5.6 哈夫曼树与哈夫曼编码")
        options = {item.option_id: item for item in plan.action_options}
        self.assertIn("tree.huffman_wpl:huffman_code", options)
        self.assertTrue(options["tree.huffman_wpl:huffman_code"].recommended)
        self.assertFalse(options["tree.huffman_wpl"].recommended)

    def test_section_goal_offers_section_capability(self):
        plan = plan_for("复习 3.1 栈")
        self.assertEqual(plan.scope.status, "resolved")
        self.assertEqual(plan.scope.section_name, "3.1 栈的定义与实现")
        self.assertEqual([item.option_id for item in plan.action_options], ["section.3.1"])
        confirmed = confirmed_from_plan(plan, ConfirmGoal(expected_turn=1, action_option_id="section.3.1"))
        self.assertEqual(confirmed.plan.scope.status, "resolved")
        self.assertIsNone(confirmed.plan.node_uid)

    def test_missing_choice_defaults_to_recommended(self):
        plan = plan_for("带我复习哈夫曼树")
        confirmed = confirmed_from_plan(plan, ConfirmGoal(expected_turn=1))
        self.assertEqual(confirmed.plan.action, "计算哈夫曼树的带权路径长度 WPL")
        self.assertEqual(confirmed.plan.method, "")

    def test_unknown_action_option_is_rejected(self):
        plan = plan_for("带我复习哈夫曼树")
        with self.assertRaises(HTTPException) as unknown:
            confirmed_from_plan(plan, ConfirmGoal(expected_turn=1, action_option_id="not-in-plan"))
        self.assertEqual(unknown.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
