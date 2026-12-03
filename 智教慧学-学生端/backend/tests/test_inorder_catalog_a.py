"""用迭代遍历交叉核对递归生成题的答案与结构去重。"""
import unittest
import test_mastery_batch  # noqa: F401
from tools.archive.audit_inorder_catalog import audit


class InorderCatalogAuditTests(unittest.TestCase):
    def test_all_reviewed_questions_have_independently_recomputed_answers(self):
        result = audit()
        self.assertEqual(result["counts"], dict(learn=1, practice=2, independent_check=10))
        self.assertEqual(result["checked_questions"], 12)
