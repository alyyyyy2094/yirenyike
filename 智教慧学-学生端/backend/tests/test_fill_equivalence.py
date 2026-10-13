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

    def test_concept_accepts_short_affirmative_answer_frames(self):
        for answer in ('后进先出的方式','栈采用后进先出的方式','采用 LIFO 原则','栈的访问顺序是后进先出。'):
            with self.subTest(answer=answer): self.assertEqual(self.score('后进先出',answer),10)
        self.assertEqual(self.score('顺序存储','数组使用顺序存储结构'),10)

    def test_keyword_is_not_arbitrary_substring(self):
        for answer in ('不是后进先出','不要采用后进先出','后进先出或先进先出','not LIFO',
                       '后进先出错误','可能是后进先出','后进先出？','FIFOLIFO'):
            with self.subTest(answer=answer): self.assertEqual(self.score('后进先出',answer),0)
        for expected,answer in (('n','变量名为n'),('O(n)','采用O(n)原则'),('3','有3个')):
            self.assertEqual(self.score(expected,answer),0)

    def test_explicit_keyword_answers_and_exact_mode(self):
        rules={'keyword_answers':[['顺序存储','连续内存']]}
        self.assertEqual(self.score('连续的内存空间','数组采用连续内存',rules),10)
        self.assertEqual(self.score('栈顶','是栈顶',{'match_modes':['exact']}),0)
        self.assertEqual(self.score('顺序存储','采用任意答案',{'keyword_answers':[[' ']]}),0)

    def test_correct_negative_term_and_order_are_preserved(self):
        self.assertEqual(self.score('不稳定','该排序是不稳定排序'),10)
        self.assertEqual(self.score('不稳定','该排序不是不稳定排序'),0)
        self.assertEqual(self.score('C,B','先C,再B'),0)

    def test_symbol_variants_and_whitespace(self):
        # A 档：空格 / 全角 / 减号变体（− U+2212、– en dash）
        for answer in ('2^h-1', '2^h - 1', '2^h- 1', '2^h -1', '2 ^ h - 1',
                       '2^h−1', '2^h–1', ' 2^h-1 '):
            with self.subTest(answer=answer):
                self.assertEqual(self.score('2^h-1', answer), 10)
        self.assertEqual(self.score('O(n)',' Ｏ（ｎ） '), 10)

    def test_natural_language_math_translation(self):
        # B 档：中文数学表述 -> 符号（次方/次幂/减/中文数字）
        for answer in ('2的h次方减1', '2的h次方减 1', '2的h次幂减1',
                       '2^h减1', '2的h次方-1', '二的h次方减一'):
            with self.subTest(answer=answer):
                self.assertEqual(self.score('2^h-1', answer), 10)
        self.assertEqual(self.score('40', '四十'), 10)
        self.assertEqual(self.score('12', '十二'), 10)

    def test_math_equivalence_does_not_accept_wrong_sign_or_order(self):
        self.assertEqual(self.score('2^h-1', '2^h+1'), 0)
        self.assertEqual(self.score('2^h-1', '2的h次方加1'), 0)
        self.assertEqual(self.score('2^h-1', '2^h'), 0)
        self.assertEqual(self.score('n+1,n-1', 'n-1,n+1'), 0)

    def test_concept_answers_not_mangled_by_math_normalize(self):
        # 含词表外汉字的概念答案不做中文数学转写
        self.assertEqual(self.score('线性结构,链式存储', '线性结构,链式存储'), 10)
        self.assertEqual(self.score('线性结构,链式存储', '链式存储,线性结构'), 0)
        self.assertEqual(self.score('开放定址', '开放定址'), 10)
        self.assertEqual(self.score('开放定址', '开放地址'), 0)
