"""树讲解的独立期望、已观察回溯错误与畸形审核资料拒绝。"""
import unittest
from app.services.learning_catalog import reviewed_pack
from app.services.learning_inorder_guidance import inorder_choices, parse_tree
from app.schemas.learning_tutoring import check_tutoring_text

EXPECTED = ['A B C D E F G', 'B C A D', 'D F H K M', 'L P T W Z', 'J K M P R', 'L N S V Y Z',
            'C D E H', 'A C E F', 'H L N R', 'B D G J', 'M P R T U Z', 'C D F Q X Z']


class InorderGuidanceTests(unittest.TestCase):
    def fixture(self, index=0):
        content = reviewed_pack()[index+1]['content']
        return dict(resource_id='fixture:tree',body=content['question_description'],options=content['question_options']), dict(
            answer=content['question_answer'],reference_answer=content['question_answer'],correct=True)

    def test_all_reviewed_trees_match_independent_expected_sequence(self):
        for index, expected in enumerate(EXPECTED):
            source, receipt = self.fixture(index)
            for choice in inorder_choices(source, receipt):
                with self.subTest(index=index, choice=choice['choice_id']):
                    self.assertIn('完整中序序列为 '+expected+'，对应 '+receipt['reference_answer'],choice['text'])
                    self.assertEqual(choice['citation_resource_ids'],['fixture:tree'])
                    check_tutoring_text(choice['text'])

    def test_return_from_left_visits_parent_return_from_right_does_not(self):
        source, receipt = self.fixture()
        choices = {c['choice_id']:c['text'] for c in inorder_choices(source, receipt)}
        self.assertIn('返回父节点 B；刚完成 B 的左子树，B 尚未访问，接下来应访问 B',choices['return'])
        self.assertIn('返回父节点 B；刚完成 B 的右子树，B 已访问，不重复访问',choices['return'])
        self.assertIn('A 的左子树为空，递归立即返回 A，不访问空子树',choices['empty'])
        self.assertIn('进入实际孩子 A',choices['trace'])
        self.assertNotIn('孩子 A 为空',choices['trace'])

    def test_single_sided_trees_keep_actual_node_and_empty_subtree_distinct(self):
        for index in (6,7,8,9):
            source, receipt = self.fixture(index)
            choices=inorder_choices(source,receipt)
            self.assertIn('空子树',choices[1]['text'])
            self.assertIn('完整中序序列为 '+EXPECTED[index],choices[0]['text'])

    def test_malformed_structures_rejected(self):
        cases = (
            'A：左孩子 A，右孩子 空',
            'A：左孩子 B，右孩子 B\nB：左孩子 空，右孩子 空',
            'A：左孩子 B，右孩子 空',
            'A：左孩子 空，右孩子 空\nB：左孩子 C，右孩子 空\nC：左孩子 B，右孩子 空',
            'A：左孩子 空，右孩子 空\nA：左孩子 空，右孩子 空',
            'B：左孩子 空，右孩子 空',
        )
        for body in cases:
            with self.subTest(body=body),self.assertRaises(ValueError):
                parse_tree('根节点为 A 的二叉树如下。请选择其中序遍历序列。\n'+body)

    def test_wrong_reference_duplicate_option_missing_node_and_unknown_grammar_rejected(self):
        for change in ('reference','duplicate','missing','grammar'):
            source, receipt = self.fixture()
            if change=='reference':receipt.update(answer='B',reference_answer='B')
            elif change=='duplicate':source['options'][1]='B. '+EXPECTED[0]
            elif change=='missing':source['options'][0]='A. B C D E F G'
            else:source['body']='请自行画一棵树并推演。'
            with self.subTest(change=change),self.assertRaises(ValueError):inorder_choices(source,receipt)

    def test_wrong_answer_explanation_does_not_attribute_thinking_or_ability(self):
        source, receipt = self.fixture()
        receipt.update(answer='B',correct=False)
        for choice in inorder_choices(source,receipt):
            self.assertIn('本次选择 B，与参考答案 A 不一致',choice['text'])
            self.assertNotIn('你',choice['text'])
            self.assertNotIn('掌握',choice['text'])
