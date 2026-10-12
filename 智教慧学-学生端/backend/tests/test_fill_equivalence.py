"""填空等价边界：格式容错不能抹去代码/公式/顺序语义。"""
import unittest
import test_mastery_batch  # noqa: F401
from app.services.practice_service import PracticeService


class FillEquivalenceTests(unittest.TestCase):
    def score(self, answer, submitted, options=None):
        return PracticeService._score_fill_blanks(answer, submitted, options)

    def test_width_whitespace_and_common_terms(self):
        self.assertEqual(self.score('O(n),后进先出',' Ｏ（ｎ） ,LIFO'),10)
        self.assertEqual(self.score('先进先出','fifo'),10)

    def test_explicit_per_blank_alternatives(self):
        rules={'accepted_answers':[['头节点','头结点'],['尾节点']]}
        self.assertEqual(self.score('头结点,尾结点','头节点,尾节点',rules),10)
        self.assertEqual(self.score('头结点,尾结点','尾节点,头节点',rules),0)

    def test_case_code_and_math_symbols_preserved(self):
        for expected,actual in [('n','N'),('O(n)','o(n)'),('x²','x2'),('a+b','ab'),('2ms','2'),('C,B','B,C')]:
            with self.subTest(expected=expected): self.assertEqual(self.score(expected,actual),0)
        self.assertEqual(self.score('STACK','stack',{'case_sensitive':False}),10)

    def test_partial_and_missing_answers_keep_positions(self):
        self.assertEqual(self.score('A,B',',B'),5)
        self.assertEqual(self.score('A,B','A'),5)
        self.assertEqual(self.score('A,B','A,B,C'),0)

    def test_bad_answer_or_rules_do_not_grant_credit(self):
        for standard in ('','A,,B'):
            with self.assertRaises(ValueError): self.score(standard,'')
        self.assertEqual(self.score('A','B',{'accepted_answers':['B']}),0)
        self.assertEqual(self.score('A','',{'accepted_answers':[['']]}),0)
