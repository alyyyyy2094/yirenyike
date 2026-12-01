"""阶段C的真实内存SQL验证：前文授权、历史预算、冻结与调用回执。"""
from copy import deepcopy
import unittest
from unittest.mock import patch, AsyncMock
from fastapi import HTTPException
from app.models.learning_run import LearningRun, LearningTutoring, LearningAttempt, LearningAgentCall
from app.schemas.learning_tutoring import RequestTutoring
from app.schemas.learning_run import SubmitAttempt
from app.services.learning_agent_budget import policy, usage, new_policy, LEGACY_POLICY
from app.services.learning_tutoring_service import LearningTutoringService
import test_learning_tutoring as tutoring


class ConversationTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_rule_planning_does_not_block_manual_tutoring_or_erase_call_audits(self):
        from app.services.learning_agent_budget import reserve
        run = await self.active()
        saved = self.session.get(LearningRun, run['id'])
        saved.planning_input = dict(saved.planning_input or {}, planning_mode='rules')
        self.session.commit()
        before, _ = await usage(self.db, saved)
        self.assertTrue(before['unlimited'])
        self.assertIsNone(before['remaining'])
        await reserve(self.db, saved, 'tutoring', 'fixture:rules-manual-help')
        after, _ = await usage(self.db, saved)
        self.assertEqual(after['reserved'], before['reserved'] + 1)

    async def follow(self, run, attempt, parent, question='再解释这一步为什么返回？'):
        body = self.request(run, question=question).model_copy(update={'reply_to_id': parent})
        return await self.ask(run, attempt, body)

    async def test_new_defaults_frozen_and_legacy_null_never_resets_usage(self):
        self.policy_patch.stop()
        run = await self.active()
        saved = self.session.get(LearningRun, run['id'])
        self.assertEqual(policy(saved), dict(total=24, planning=4, diagnosis=4, tutoring=16, diagnosis_attempt=2, tutoring_activity=6))
        from app.core.config import settings
        with patch.object(settings, 'LEARNING_AGENT_TOTAL_LIMIT', 40):
            self.assertEqual(new_policy()['total'], 40)
            self.assertIsNone((await usage(self.db, saved))[0]['limit'])
        saved.agent_policy = None
        self.session.commit()
        state, calls = await usage(self.db, saved)
        self.assertIsNone(state['limit'])
        self.assertTrue(state['unlimited'])
        self.assertEqual(state['reserved'], 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(policy(saved), LEGACY_POLICY)

    async def test_daily_model_limit_is_opt_in_and_counts_reservations(self):
        from app.core.config import settings
        from app.services.learning_agent_budget import reserve
        run = await self.active()
        saved = self.session.get(LearningRun, run['id'])
        self.session.query(LearningAgentCall).filter(LearningAgentCall.stu_id == saved.stu_id).delete()
        self.session.commit()
        with patch.object(settings, 'LEARNING_AGENT_DAILY_MODEL_LIMIT', 2):
            await reserve(self.db, saved, 'tutoring', 'daily:1')
            await reserve(self.db, saved, 'tutoring', 'daily:2')
            with self.assertRaises(HTTPException) as caught:
                await reserve(self.db, saved, 'tutoring', 'daily:3')
            self.assertEqual(caught.exception.status_code, 429)
            self.assertIn('额度', str(caught.exception.detail))

    async def test_followup_persists_minimal_history_and_replays_without_new_call(self):
        run, attempt = await self.open_question()
        run = await self.ask(run, attempt)
        parent = run['tutorings'][0]['id']
        body = self.request(run).model_copy(update={'reply_to_id': parent})
        run = await self.ask(run, attempt, body)
        self.assertEqual(run['tutorings'][-1]['reply_to_id'], parent)
        sent = self.tutor_model.payloads[-1]['model_input']
        self.assertEqual(sent['conversation'][0]['text'], run['tutorings'][0]['result']['text'])
        self.assertNotIn('reference_answer', sent['conversation'][0])
        await self.ask(run, attempt, body)
        await self.follow(run, attempt, parent, self.request(run).student_question)
        self.assertEqual(len(self.tutor_model.payloads), 2)
        self.assertEqual((await self.service.read(self.db, 101, run['id']))['tutorings'], run['tutorings'])

    async def test_historical_command_fingerprint_without_optional_reply_still_replays(self):
        from app.services.learning_catalog import digest
        from app.models.learning_run import LearningCommand
        run, attempt = await self.open_question()
        body = self.request(run)
        result = await self.ask(run, attempt, body)
        saved = self.session.get(LearningCommand, (101, body.request_id))
        historical = body.model_dump(exclude={'reply_to_id'})
        self.assertEqual(saved.payload_hash, digest(dict(run_id=run['id'], kind='tutor:attempt:' + attempt, body=historical)))
        await self.ask(result, attempt, body)
        self.assertEqual(len(self.tutor_model.payloads), 1)

    async def test_history_window_is_last_three_turns(self):
        run, attempt = await self.open_question()
        saved = self.session.get(LearningRun, run['id'])
        saved.agent_policy = dict(LEGACY_POLICY, total=24, tutoring=16, tutoring_activity=6)
        self.session.commit()
        run = await self.ask(run, attempt)
        for index in range(4):
            run = await self.follow(run, attempt, run['tutorings'][-1]['id'], f'继续问第{index}步')
        turns = self.tutor_model.payloads[-1]['model_input']['conversation']
        self.assertEqual(len(turns), 3)
        self.assertEqual(turns[-1]['student_question'], '继续问第2步')
        self.assertNotEqual(turns[0]['student_question'], self.request(run).student_question)

    async def test_foreign_parent_rejected_without_reservation(self):
        run, attempt = await self.open_question()
        run = await self.ask(run, attempt)
        row = self.session.get(LearningTutoring, run['tutorings'][0]['id'])
        for changes in ({'stu_id': 102}, {'activity_id': 'fixture:other'}, {'attempt_id': None},
                        {'answer_permission': 'reference_allowed'}, {'status': 'failed'}):
            original = {k: getattr(row, k) for k in changes}
            for k, v in changes.items(): setattr(row, k, v)
            self.session.commit()
            with self.assertRaises(HTTPException): await self.follow(run, attempt, row.id)
            for k, v in original.items(): setattr(row, k, v)
            self.session.commit()
        self.assertEqual(len(self.tutor_model.payloads), 1)

    async def test_submitted_answer_cannot_reuse_hint_chain(self):
        run, attempt = await self.open_question()
        run = await self.ask(run, attempt)
        parent = run['tutorings'][0]['id']
        result = await self.service.submit(self.db, 101, attempt, SubmitAttempt(**self.body(run).model_dump(), answer='A'))
        body = self.request(result['run'], 'explanation').model_copy(update={'reply_to_id': parent})
        with self.assertRaises(HTTPException): await self.ask(result['run'], attempt, body)
        self.assertEqual(len(self.tutor_model.payloads), 1)

    async def test_revoked_history_deferred_without_model_and_without_budget_charge(self):
        run, attempt = await self.open_question()
        run = await self.ask(run, attempt)
        row = self.session.get(LearningTutoring, run['tutorings'][0]['id'])
        saved = deepcopy(row.model_input)
        saved['knowledge_snapshot'] = {'fixture': 'revoked'}
        row.model_input = saved
        self.session.commit()
        self.tutor.knowledge.validate = AsyncMock(side_effect=ValueError('撤权'))
        run = await self.follow(run, attempt, row.id)
        self.assertEqual(run['tutorings'][-1]['status'], 'deferred')
        self.assertEqual(run['tutoring_budget']['reserved'], 1)
        self.assertEqual(len(self.tutor_model.payloads), 1)

    async def test_parent_revoked_while_sending_marks_late_followup_stale(self):
        run, attempt = await self.open_question()
        run = await self.ask(run, attempt)
        parent = run['tutorings'][0]['id']
        original = self.tutor_model.tutor
        async def changed(payload):
            response = await original(payload)
            self.session.get(LearningTutoring, parent).status = 'stale'
            self.session.commit()
            return response
        self.tutor_model.tutor = changed
        run = await self.follow(run, attempt, parent)
        self.assertEqual(run['tutorings'][-1]['status'], 'stale')
        self.assertIsNone(run['tutorings'][-1]['result'])

    async def test_total_limit_controls_read_and_request_and_failed_reservations_stay(self):
        run, attempt = await self.open_question()
        saved = self.session.get(LearningRun, run['id'])
        saved.agent_policy = dict(LEGACY_POLICY, total=2, tutoring=16, tutoring_activity=6)
        self.session.commit()
        self.tutor.client.tutor = AsyncMock(side_effect=HTTPException(503, '替身失败'))
        run = await self.ask(run, attempt)
        budget = run['tutoring_budget']
        self.assertEqual((budget['remaining'], budget['completed'], budget['failed'], budget['unknown_reservations']), (None, 0, 1, 1))
        self.assertIsNone(budget['remaining_by_activity'][run['current_activity_id']])
        await self.ask(run, attempt)
        self.assertEqual(self.tutor.client.tutor.call_count, 2)

    async def test_known_zero_call_failure_distinct_from_unknown_cost_and_saved_answer(self):
        run, attempt = await self.open_question()
        original = self.tutor_model.tutor
        async def no_key(payload):
            result = await original(payload)
            result.update(success=False, proposal=None, error=dict(code='MODEL_KEY_MISSING'))
            result['call_record']['usage'] = dict(model_requests=0, tool_calls=0)
            return result
        self.tutor_model.tutor = no_key
        run = await self.ask(run, attempt)
        budget = run['tutoring_budget']
        self.assertEqual((budget['reserved'], budget['known_model_requests'], budget['unknown_reservations'], budget['completed']), (1, 0, 0, 0))

    def test_client_cannot_supply_history_or_policy(self):
        from pydantic import ValidationError
        for extra in ({'conversation': []}, {'agent_policy': {'total': 200}}):
            with self.assertRaises(ValidationError):
                RequestTutoring(request_id=self.key(), expected_version=1, request_kind='hint', student_question='具体疑问', **extra)
