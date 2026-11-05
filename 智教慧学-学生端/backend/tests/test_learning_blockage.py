"""补习考虑条件与自动受阻共用，不能凭单错、帮助或同变式推出。"""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from app.services.learning_blockage import remediation_context
from app.services.learning_run_service import EFFECTS


class BlockageTests(unittest.TestCase):
    def setUp(self):
        self.rows=[SimpleNamespace(id=f'e{i}', status='synced', correct=False, answer='B', assisted=i==0,
            effects={k:'success' for k in ('grading', *EFFECTS)}) for i in range(2)]
        self.resources=[SimpleNamespace(id=f'r{i}', content=dict(question_answer='A',variant_id=f'shape{i}'), tree_shape_id=None) for i in range(2)]

    def test_two_variants_after_help_are_consideration_not_cause(self):
        value=remediation_context(self.rows,self.resources,EFFECTS)
        self.assertEqual(value,dict(rule_version='repeated-errors-after-help.v1', evidence_ids=['e0','e1'],assisted_evidence_ids=['e0']))

    def test_missing_sync_help_failure_or_distinct_variant_has_no_context(self):
        for issue in ('single','correct','unsynced','effect','no_help','same_resource','same_variant','unknown_variant','reference','invalid_answer'):
            rows,resources=deepcopy(self.rows),deepcopy(self.resources)
            if issue=='single':rows=rows[:1]
            elif issue=='correct':rows[-1].correct=True
            elif issue=='unsynced':rows[-1].status='graded'
            elif issue=='effect':rows[-1].effects['mastery']='failed'
            elif issue=='no_help':rows[0].assisted=False
            elif issue=='same_resource':resources[-1].id=resources[0].id
            elif issue=='same_variant':resources[-1].content['variant_id']='shape0'
            elif issue=='unknown_variant':resources[-1].content.pop('variant_id')
            elif issue=='reference':rows[-1].answer='A'
            else:rows[-1].answer='Z'
            with self.subTest(issue=issue):self.assertIsNone(remediation_context(rows,resources,EFFECTS))
