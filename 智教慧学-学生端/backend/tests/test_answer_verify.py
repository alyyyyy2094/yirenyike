"""答案校验闸测试：L0 结构自洽 / L1 可复算 / L2 盲测比对（纯函数，无 DB/LLM）。"""
import unittest
from types import SimpleNamespace

from app.services.answer_verify import (
    compare_llm_answer,
    kmp_next,
    recompute,
    verify_question,
    verify_recompute,
    verify_structure,
)


def q(qid, qtype, desc, options, answer):
    return SimpleNamespace(question_id=qid, question_type=qtype,
                           question_description=desc, question_options=options,
                           question_answer=answer)


class L0StructureTests(unittest.TestCase):
    def test_choice_answer_letters_must_be_in_options(self):
        issues = verify_structure("single_choice", "题干", {"A": "x", "B": "y"}, "C")
        self.assertTrue(any(i.code == "answer_not_in_options" for i in issues))

    def test_duplicate_option_text_flagged(self):
        issues = verify_structure("single_choice", "题干", {"A": "42", "B": "42"}, "A")
        self.assertTrue(any(i.code == "dup_option_text" for i in issues))

    def test_true_false_bool(self):
        self.assertTrue(any(i.code == "bad_bool_answer"
                            for i in verify_structure("true_false", "题干", None, "也许")))
        self.assertEqual(verify_structure("true_false", "题干", None, "true"), [])

    def test_fill_empty_blank(self):
        self.assertTrue(any(i.code == "empty_blank"
                            for i in verify_structure("Fill_blanks", "题干", None, "a,,b")))
        self.assertEqual(verify_structure("Fill_blanks", "题干", None, "a,b"), [])

    def test_ok_case_no_issues(self):
        self.assertEqual(verify_structure("single_choice", "题干", {"A": "1", "B": "2"}, "A"), [])


class L1RecomputeTests(unittest.TestCase):
    def test_catalan_stack_permutations(self):
        self.assertEqual(recompute("Fill_blanks", "4 个不同元素依次进栈，进栈与出栈操作可以交替进行，"
                                                   "则可能的出栈序列共有 ______ 种。", None).value, "14")

    def test_impossible_sequence_not_recomputed(self):
        # "下列出栈序列中不可能得到的是"是判断题，不能按卡特兰数复算（防误报）
        self.assertIsNone(recompute("single_choice", "设元素 1、2、3、4、5 依次进栈，"
                                                     "下列出栈序列中不可能得到的是？", None))

    def test_catalan_distinct_bst(self):
        self.assertEqual(recompute("single_choice", "由 5 个互异节点构成的不同的 BST 共有（ ）个", None).value, "42")

    def test_leaf_count_from_n2(self):
        self.assertEqual(recompute("single_choice", "一棵二叉树有 10 个度为 2 的结点，则叶子结点有多少个？", None).value, "11")

    def test_complete_tree_height(self):
        self.assertEqual(recompute("single_choice", "含有 100 个结点的完全二叉树的高度为？", None).value, "7")

    def test_huffman_total_nodes(self):
        self.assertEqual(recompute("single_choice", "具有 10 个叶结点的哈夫曼树共有（ ）个结点。", None).value, "19")

    def test_huffman_wpl(self):
        self.assertEqual(recompute("single_choice", "4 个叶子结点权值为 2、4、5、3，其哈夫曼树的带权路径长度 WPL 为？", None).value, "28")
        self.assertEqual(recompute("Q_A", "字符集 {a,b,c,d,e} 权值 {5,9,3,7,2}，计算 WPL", None).value, "57")

    def test_pre_in_to_post(self):
        self.assertEqual(recompute("single_choice", "先序遍历序列为 ABDECF，中序遍历序列为 DBEAFC，则其后序遍历序列为？", None).value, "DEBFCA")

    def test_circular_queue_count(self):
        self.assertEqual(recompute("Fill_blanks", "循环队列 MaxSize = 50，当前 front = 25、rear = 15，则队列中的元素个数为 ______", None).value, "40")

    def test_seq_list_delete_moves(self):
        self.assertEqual(recompute("Fill_blanks", "长度为 20 的顺序表删除第 8 个元素，需要依次向前移动 ______ 个元素", None).value, "12")

    def test_kmp_next(self):
        self.assertEqual(kmp_next("abaabc"), [0, 1, 1, 2, 2, 3])
        self.assertEqual(recompute("single_choice", '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？', None).value, "0 1 1 2 2 3")

    def test_verify_recompute_flags_wrong_key(self):
        # Q161 现状：答案 B（0 1 1 1 2 2）错误，复算应报 suspect
        issues = verify_recompute("single_choice", '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？',
                                  {"A": "0 1 1 2 2 3", "B": "0 1 1 1 2 2"}, "B")
        self.assertTrue(any(i.code == "recompute_mismatch" for i in issues))
        # 正确答案 A 时不应报错
        self.assertEqual(verify_recompute("single_choice", '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？',
                                          {"A": "0 1 1 2 2 3", "B": "0 1 1 1 2 2"}, "A"), [])

    def test_wpl_qa_claimed_number(self):
        # Q73：参考答案 WPL=…=59，复算 57 → suspect
        issues = verify_recompute("Q_A", "字符集 {a,b,c,d,e} 权值 {5,9,3,7,2}，计算 WPL",
                                  None, "WPL=5×2+2×3+3×3+7×2+9×2=59。")
        self.assertTrue(any(i.code == "recompute_mismatch" for i in issues))


class L2CompareTests(unittest.TestCase):
    def test_choice_disagreement(self):
        issues = compare_llm_answer("single_choice", {"A": "x", "B": "y"}, "B", "A")
        self.assertTrue(any(i.code == "llm_disagree" for i in issues))
        self.assertEqual(compare_llm_answer("single_choice", {"A": "x", "B": "y"}, "B", "B"), [])

    def test_true_false_disagreement(self):
        self.assertTrue(any(i.code == "llm_disagree"
                            for i in compare_llm_answer("true_false", None, "true", "false")))

    def test_fill_equivalence(self):
        self.assertEqual(compare_llm_answer("Fill_blanks", None, "队列", "队列"), [])
        self.assertTrue(any(i.code == "llm_disagree"
                            for i in compare_llm_answer("Fill_blanks", None, "队列", "栈")))


class OrchestratorTests(unittest.TestCase):
    def test_l1_confirmed_downgrades_l2_to_info(self):
        # 库内答案正确（L1 复算一致），L2 盲测答错 → 降级为 info，不判 suspect
        item = q(175, "single_choice", "4 个叶子结点权值为 2、4、5、3，其哈夫曼树的带权路径长度 WPL 为？",
                 {"A": "28", "B": "33", "C": "34", "D": "36"}, "A")
        result = verify_question(item, llm_answer="B")
        self.assertEqual(result.verdict, "ok")
        self.assertTrue(any(i.level == "L2" and i.severity == "info" for i in result.issues))

    def test_l1_mismatch_keeps_suspect(self):
        item = q(161, "single_choice", '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？',
                 {"A": "0 1 1 2 2 3", "B": "0 1 1 1 2 2"}, "B")
        result = verify_question(item)
        self.assertEqual(result.verdict, "suspect")


if __name__ == "__main__":
    unittest.main()
