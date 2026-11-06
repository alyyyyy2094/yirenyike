"""失败审计只保留匹配委托的受限字段，不能透传模型原文。"""
from copy import deepcopy
import json
import unittest
from sqlalchemy import select
from app.models.learning_run import LearningTutoring, LearningAgentCall
import test_learning_tutoring as tutoring


class TutoringFailureTests(unittest.IsolatedAsyncioTestCase):
    setUp = tutoring.TutoringTests.setUp
    asyncSetUp = tutoring.TutoringTests.asyncSetUp
    key = tutoring.TutoringTests.key
    body = tutoring.TutoringTests.body
    create = tutoring.TutoringTests.create
    current = tutoring.TutoringTests.current
    finish_current = tutoring.TutoringTests.finish_current
    active = tutoring.TutoringTests.active
    request = tutoring.TutoringTests.request
    open_question = tutoring.TutoringTests.open_question
    ask = tutoring.TutoringTests.ask

    async def failed(self, change=None):
        run, attempt = await self.open_question()
        async def respond(payload):
            record = dict(role='tutoring', based_on=deepcopy(payload['model_input']['based_on']),
                trace_id=payload['context']['trace_id'], usage=dict(model_requests=1, tool_calls=0),
                validation_failure=dict(stage='citations', rule='invalid_citations', fields=['citation_resource_ids'],
                    response_chars=123, response_sha256='a' * 64))
            if change:
                change(record)
            return dict(success=False, proposal=None, error=dict(code='MODEL_TUTORING_INVALID', message='不可采纳'), call_record=record)
        self.tutor_model.tutor = respond
        result = await self.ask(run, attempt)
        self.assertEqual(result['tutorings'][0]['status'], 'failed')
        self.assertEqual(result['tutorings'][0]['error_code'], 'MODEL_TUTORING_INVALID')
        self.assertNotIn('validation_failure', json.dumps(result))
        row = self.session.scalars(select(LearningTutoring).where(LearningTutoring.run_id == run['id'])).one()
        self.assertTrue(row.model_reserved)
        return row

    async def test_valid_failure_is_saved_privately_with_cost_and_old_response_is_compatible(self):
        row = await self.failed()
        self.assertEqual(row.call_record['validation_failure']['stage'], 'citations')
        call = self.session.scalars(select(LearningAgentCall).where(LearningAgentCall.call_key == 'tutoring:' + row.id)).one()
        self.assertEqual(call.usage, row.call_record)
        row = await self.failed(lambda record: record.pop('validation_failure'))
        self.assertNotIn('validation_failure', row.call_record)

    async def test_unmatched_trace_cannot_store_failure_audit_or_fabricate_usage(self):
        row = await self.failed(lambda record: record.update(trace_id='forged'))
        self.assertFalse(row.call_record)

    async def test_boolean_usage_is_unknown_and_zero_call_cannot_claim_model_validation_failure(self):
        row = await self.failed(lambda record: record.update(usage=dict(model_requests=True, tool_calls=False)))
        self.assertFalse(row.call_record)
        row = await self.failed(lambda record: record.update(usage=dict(model_requests=0, tool_calls=0)))
        self.assertEqual(row.call_record['usage']['model_requests'], 0)
        self.assertNotIn('validation_failure', row.call_record)

    async def test_untrusted_failure_shapes_are_discarded_without_breaking_failure_save(self):
        for update in ({'extra': 'private-value'}, {'fields': ['private-field']}, {'response_chars': True},
                       {'response_sha256': 'not-a-digest'}, {'stage': 'json'}, {'fields': ['text', 'text']}):
            with self.subTest(update=update):
                row = await self.failed(lambda record: record['validation_failure'].update(update))
                self.assertNotIn('validation_failure', row.call_record)
                self.assertEqual(row.call_record['usage']['model_requests'], 1)
