"""中序诊断事实按独立期望核对，不借错选推断真实思路。"""
import unittest
from app.services.learning_catalog import reviewed_pack
from app.services.learning_diagnosis_guidance import diagnosis_choices


def evidence(index=2, correct=False, assisted=True):
    item = reviewed_pack()[index+1]['content']
    answer = item['question_answer'] if correct else next(k for k in 'ABCD' if k != item['question_answer'])
    return dict(evidence_id='fixture:'+str(index), body=item['question_description'], options=item['question_options'],
        answer=answer, reference_answer=item['question_answer'], correct=correct, assisted=assisted)


class DiagnosisGuidanceTests(unittest.TestCase):
    def test_observed_reverse_has_root_second_and_first_difference(self):
        item = evidence()
        item['answer'] = 'D'
        choices = diagnosis_choices('binary_tree.inorder',[item],item['evidence_id'])
        self.assertEqual([c['choice_id'] for c in choices],['review','demonstrate','collect'])
        for choice in choices:
            self.assertIn('M K H F D',choice['summary'])
            self.assertIn('根节点K在所选序列第2位，在参考序列第4位',choice['summary'])
            self.assertIn('第1位：所选M，参考D',choice['summary'])
            self.assertNotIn('左右子树内容之前',str(choice))
            self.assertIn('本次使用过帮助',choice['summary'])

    def test_all_reviewed_trees_and_hypotheses_only_use_actual_failures(self):
        passed = evidence(0,correct=True,assisted=False)
        for index in range(12):
            item = evidence(index)
            item['evidence_id'] = 'fixture:wrong'
            choices = diagnosis_choices('binary_tree.inorder',[passed,item],item['evidence_id'])
            for choice in choices:
                self.assertIn('共2次已提交作答，1次错误',choice['summary'])
                for hypothesis in choice['hypotheses']:
                    self.assertEqual(hypothesis['supporting_evidence_ids'],['fixture:wrong'])
                    self.assertEqual(hypothesis['confidence'],'low')

    def test_correct_focus_keeps_only_insufficient_even_after_wrong(self):
        for assisted in (False,True):
            items = [evidence(),evidence(0,correct=True,assisted=assisted)]
            choice, = diagnosis_choices('binary_tree.inorder',items,items[-1]['evidence_id'])
            self.assertEqual(choice['choice_id'],'collect')
            self.assertEqual(choice['hypotheses'],[])
            self.assertEqual(choice['status'],'insufficient_evidence')
            self.assertNotIn('首个不同位置',choice['summary'])

    def test_unknown_grammar_wrong_reference_and_focus_rejected_stack_unchanged(self):
        for issue in ('grammar','reference','focus'):
            item = evidence()
            if issue=='grammar':item['body']='未知格式'
            if issue=='reference':item.update(reference_answer='D',answer='A')
            with self.assertRaises(ValueError):
                diagnosis_choices('binary_tree.inorder',[item],'other' if issue=='focus' else item['evidence_id'])
        self.assertEqual(diagnosis_choices('stack.lifo',[],'ignored'),[])
