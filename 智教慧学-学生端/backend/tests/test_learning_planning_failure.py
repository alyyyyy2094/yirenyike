"""规划私有失败摘要、可信回执、历史简化格式与失败预算。"""
from copy import deepcopy
import json
import unittest
from sqlalchemy import select
from app.models.learning_run import LearningRun, LearningAgentCall
from app.schemas.learning_run import CreateRun
import test_learning_runs as baseline


class PlanningFailureTests(unittest.IsolatedAsyncioTestCase):
    setUp = baseline.LearningRunTests.setUp
    asyncSetUp = baseline.LearningRunTests.asyncSetUp
    key = baseline.LearningRunTests.key
    body = baseline.LearningRunTests.body
    create = baseline.LearningRunTests.create

    async def failed(self, change=None):
        self.sent = []
        async def respond(payload):
            self.sent.append(payload)
            basis = {k:v for k,v in payload['context'].items() if k not in ('trace_id','budget','completion_policy')}
            result = dict(success=False, proposal=None, error=dict(code='ACTIVITIES_INVALID', message='活动组成不符'),
                call_record=dict(role='planning', engine='llm', model='explicit-test-stub', trace_id=payload['context']['trace_id'],
                    based_on=basis, outcome='ACTIVITIES_INVALID', usage=dict(model_requests=1, tool_calls=0),
                    validation_failure=dict(stage='activities', rule='ACTIVITIES_INVALID', fields=['activities'],
                        expected_modes=['learn','practice','independent_check','independent_check'],
                        returned_modes=['learn','practice','independent_check'], activity_count=3,
                        response_chars=120, response_sha256='a'*64)))
            if change: change(result)
            return result
        self.model.plan = respond
        body = CreateRun(request_id=self.key(), course_id=10, goal='学习中序遍历', scope='binary_tree.inorder', scope_confirmed=True, minutes=20)
        run = await self.service.create(self.db, 101, body)
        self.assertEqual(run['status'], 'blocked')
        self.assertEqual(run['planning_requests'], 1)
        self.assertNotIn('validation_failure', json.dumps(run))
        row = self.session.get(LearningRun, run['id'])
        return run, row, body

    async def test_valid_summary_saved_privately_and_get_or_replay_never_resends(self):
        run, row, body = await self.failed()
        self.assertEqual(row.call_record['validation_failure']['activity_count'], 3)
        call = self.session.scalars(select(LearningAgentCall).where(LearningAgentCall.run_id == row.id)).one()
        self.assertEqual(call.usage, row.call_record)
        self.assertEqual(await self.service.read(self.db, 101, row.id), run)
        self.assertEqual(await self.service.create(self.db, 101, body), run)
        self.assertEqual(len(self.sent), 1)

    async def test_invalid_or_policy_mismatched_summary_does_not_erase_cost(self):
        for update in ({'private-field':'private-value'}, {'fields':['private-value']}, {'activity_count':True},
                       {'expected_modes':['learn','independent_check']}, {'stage':'json'}, {'response_sha256':'wrong'}):
            with self.subTest(update=update):
                _, row, _ = await self.failed(lambda r: r['call_record']['validation_failure'].update(update))
                self.assertNotIn('validation_failure', row.call_record)
                self.assertEqual(row.call_record['usage']['model_requests'], 1)

    async def test_forged_trace_role_or_basis_cannot_add_audit_or_known_usage(self):
        for update in ({'trace_id':'forged'}, {'role':'tutoring'}, {'based_on':{}}):
            with self.subTest(update=update):
                _, row, _ = await self.failed(lambda r: r['call_record'].update(update))
                self.assertNotIn('usage', row.call_record)
                self.assertNotIn('validation_failure', row.call_record)

    async def test_boolean_or_zero_usage_cannot_claim_model_validation_failure(self):
        _, row, _ = await self.failed(lambda r: r['call_record'].update(usage=dict(model_requests=True, tool_calls=False)))
        self.assertNotIn('usage', row.call_record)
        _, row, _ = await self.failed(lambda r: r['call_record'].update(usage=dict(model_requests=0, tool_calls=0)))
        self.assertEqual(row.call_record['usage']['model_requests'], 0)
        self.assertNotIn('validation_failure', row.call_record)

    async def test_unknown_record_keys_are_removed_and_old_simplified_record_stays_compatible(self):
        _, row, _ = await self.failed(lambda r: r['call_record'].update(raw_response='private-value', error_input={'private':'secret'}))
        self.assertNotIn('raw_response', row.call_record)
        self.assertNotIn('private-value', json.dumps(row.call_record))
        self.model = baseline.ModelStub()
        self.service.planner = self.model
        run = await self.create()
        self.assertEqual(run['status'], 'awaiting_confirmation')
        row = self.session.get(LearningRun, run['id'])
        self.assertEqual(row.call_record['usage']['model_requests'], 1)
        self.assertNotIn('validation_failure', row.call_record)
