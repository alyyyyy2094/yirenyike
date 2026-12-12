"""真实SQL验证受阻外环、预算及补丁；模型用明确替身，无付费请求。"""
from copy import deepcopy
from datetime import timedelta
import unittest
from fastapi import HTTPException
from sqlalchemy import select, func
import test_learning_runs as base
from test_learning_diagnosis import DiagnosisStub
from app.models import ExerciseRecord
from app.models.learning_run import LearningRun, LearningAgentCall, LearningAgentDecision, LearningAttempt, LearningActivity
from app.services.learning_agent_decision_service import LearningAgentDecisionService, enqueue
from app.services.learning_agent_budget import reserve, usage
from app.services.learning_run_service import now
from app.schemas.learning_adjustment import AdjustmentCommand


class ModelStub(DiagnosisStub):
    def __init__(self):
        super().__init__()
        self.local = []

    async def diagnose(self, payload):
        result = await super().diagnose(payload)
        result['proposal']['next_action'] = 'review_rule'
        return result

    async def replan_local(self, payload):
        self.local.append(deepcopy(payload))
        source, context = payload['model_input'], payload['context']
        c = next(c for c in source['candidates'] if 'learn' in c['modes'])
        return dict(success=True, error=None, proposal=dict(context=context, basis_digest=source['basis_digest'],
            proposal_id='fixture:patch', draft=dict(status='proposed', reason='回顾规则后返回新题；错答原因仍需核验',
                activities=[dict(candidate_id=c['candidate_id'], resource_version=c['resource_version'], mode='learn')])),
            call_record=dict(context=context, model='explicit-test-stub', usage=dict(model_requests=1, tool_calls=0)))


class DecisionTests(unittest.IsolatedAsyncioTestCase):
    setUp = base.LearningRunTests.setUp
    asyncSetUp = base.LearningRunTests.asyncSetUp
    key = base.LearningRunTests.key
    body = base.LearningRunTests.body
    create = base.LearningRunTests.create
    active = base.LearningRunTests.active
    current = base.LearningRunTests.current
    finish_current = base.LearningRunTests.finish_current

    async def trouble(self):
        run = await self.active()
        # 为补救留下显式约定的预计时间；不降低独立验证数。
        persisted = self.session.get(LearningRun, run['id'])
        persisted.minutes = 120
        self.session.commit()
        run = await self.finish_current(run)
        run = await self.finish_current(run, wrong=True, help_used=True)
        run = await self.finish_current(run, wrong=True)
        row = self.session.scalar(select(LearningAgentDecision))
        self.assertIsNotNone(row)
        return run, row

    async def test_deferred_diagnosis_is_owned_by_original_cloud_turn(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from app.core.config import settings
        from app.core.execution_site import trace_dispatch, track_agent
        from app.services import learning_agent_worker as worker

        class TracedStub(ModelStub):
            async def diagnose(self, payload):
                with track_agent("/diagnose"):
                    return await super().diagnose(payload)

            async def replan_local(self, payload):
                with track_agent("/replan-local"):
                    return await super().replan_local(payload)

        with patch.object(settings, "AGENTARTS_WORKSPACE_RUNTIME", True), trace_dispatch("turn-fixture"):
            _, row = await self.trouble()
        self.assertEqual(row.execution_site, "agentarts")
        self.assertEqual(row.source_turn_id, "turn-fixture")
        model = TracedStub()
        service = LearningAgentDecisionService(model)
        with patch.object(worker, "async_session", lambda: nullcontext(self.db)), patch.object(
            worker, "LearningAgentDecisionService", return_value=service,
        ):
            await worker.consume_once()
            await service.process(self.db, 101, row.id)
            self.assertEqual(row.status, "queued")
            self.assertEqual(model.payloads, [])
            with patch.object(settings, "AGENTARTS_WORKSPACE_RUNTIME", True):
                await worker.process_one(101, row.id)
        self.assertEqual([c["operation"] for c in row.dispatch_trace], ["/diagnose", "/replan-local"])
        self.assertEqual({c["site"] for c in row.dispatch_trace}, {"agentarts"})
        self.assertEqual(len(model.local), 1)

    async def test_normal_flow_never_queues(self):
        run = await self.active()
        for _ in range(4):
            run = await self.finish_current(run)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningAgentDecision)), 0)

    async def test_support_context_and_diagnosis_action_are_forwarded(self):
        run,row=await self.trouble()
        model=ModelStub()
        await LearningAgentDecisionService(model).process(self.db,101,row.id)
        source=model.payloads[0]['model_input']
        context=source['remediation_context']
        self.assertEqual(context['evidence_ids'],row.evidence_ids)
        self.assertEqual(context['assisted_evidence_ids'],[row.evidence_ids[0]])
        self.assertIn('不同结构',source['diagnosis_choices'][0]['summary'])
        self.assertEqual(model.local[0]['model_input']['diagnosis_next_action'],'review_rule')

    async def test_practice_action_rejects_reading_only_and_preserves_ledger(self):
        run,row=await self.trouble()
        model=ModelStub()
        model.choice='demonstrate'
        async def diagnose(payload):
            return await DiagnosisStub.diagnose(model,payload)
        model.diagnose=diagnose
        await LearningAgentDecisionService(model).process(self.db,101,row.id)
        self.assertEqual(model.local[0]['model_input']['diagnosis_next_action'],'practice_with_help')
        self.assertEqual(row.status,'failed')
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),2)

    async def test_practice_patch_returns_without_independent_credit(self):
        run,row=await self.trouble()
        model=ModelStub()
        model.choice='demonstrate'
        async def diagnose(payload):
            return await DiagnosisStub.diagnose(model,payload)
        original=model.replan_local
        async def practice(payload):
            result=await original(payload)
            c=next(c for c in payload['model_input']['candidates'] if 'practice' in c['modes'])
            result['proposal']['draft']['activities']=[dict(candidate_id=c['candidate_id'],resource_version=c['resource_version'],mode='practice')]
            return result
        model.diagnose,model.replan_local=diagnose,practice
        service=LearningAgentDecisionService(model)
        await service.process(self.db,101,row.id)
        self.assertEqual(row.status,'awaiting_confirmation')
        adjusted=await service.adjust(self.db,101,run['id'],row.id,
            AdjustmentCommand(**self.body(run).model_dump(),proposal_id=row.proposal['proposal_id']),'confirm')
        returned=await self.finish_current(adjusted)
        self.assertEqual(returned['current_activity_id'],row.return_activity_id)
        self.assertEqual(returned['independent_passed'],0)
        self.assertEqual(returned['completion_policy'],run['completion_policy'])
        self.assertEqual(returned['agent_budget']['reserved'],adjusted['agent_budget']['reserved'])

    async def test_wrong_without_help_never_queues(self):
        run = await self.finish_current(await self.active())
        for _ in range(2):
            run = await self.finish_current(run, wrong=True)
        self.assertEqual(run['decisions'], [])

    async def test_queued_only_after_synced_and_same_window_once(self):
        run, row = await self.trouble()
        for _ in range(3):
            await enqueue(self.db, self.session.get(LearningRun, run['id']))
            await self.db.commit()
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningAgentDecision)), 1)
        for attempt_id in row.evidence_ids:
            self.assertEqual(self.session.get(LearningAttempt, attempt_id).status, 'synced')
        self.assertEqual(len(self.model.calls), 1)

    async def test_patch_confirmation_keeps_ledger_and_returns_to_anchor(self):
        run, row = await self.trouble()
        model = ModelStub()
        service = LearningAgentDecisionService(model)
        before = self.session.scalar(select(func.count()).select_from(ExerciseRecord))
        historical = [(a.id, a.position, a.status) for a in self.session.scalars(select(LearningActivity)) if a.status != 'pending']
        await service.process(self.db, 101, row.id)
        self.assertEqual(row.status, 'awaiting_confirmation')
        self.assertEqual((len(model.payloads), len(model.local)), (1, 1))
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), before)
        read = await self.service.read(self.db, 101, run['id'])
        body = AdjustmentCommand(**self.body(read).model_dump(), proposal_id=row.proposal['proposal_id'])
        adjusted = await service.adjust(self.db, 101, run['id'], row.id, body, 'confirm')
        await service.adjust(self.db, 101, run['id'], row.id, body, 'confirm')
        self.assertEqual(historical, [(self.session.get(LearningActivity, i).id, self.session.get(LearningActivity, i).position,
            self.session.get(LearningActivity, i).status) for i, _, _ in historical])
        self.assertEqual(adjusted['completion_policy'], run['completion_policy'])
        new_activity = adjusted['current_activity_id']
        self.assertNotEqual(new_activity, row.return_activity_id)
        after_lesson = await self.finish_current(adjusted)
        self.assertEqual(after_lesson['current_activity_id'], row.return_activity_id)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), before)
        while after_lesson['status'] == 'active':
            after_lesson = await self.finish_current(after_lesson)
        self.assertEqual((after_lesson['status'], after_lesson['independent_passed']), ('completed', 2))

    async def test_dismiss_and_process_replay_do_not_recall(self):
        run, row = await self.trouble()
        model = ModelStub()
        service = LearningAgentDecisionService(model)
        await service.process(self.db, 101, row.id)
        await service.process(self.db, 101, row.id)
        await service.adjust(self.db, 101, run['id'], row.id,
            AdjustmentCommand(**self.body(run).model_dump(), proposal_id=row.proposal['proposal_id']), 'dismiss')
        self.assertEqual(row.status, 'dismissed')
        self.assertEqual((len(model.payloads), len(model.local)), (1, 1))

    async def test_repeated_remedial_material_is_unique_in_tutoring_projection(self):
        from test_learning_tutoring import TutorStub
        from app.services.learning_tutoring_service import LearningTutoringService
        from app.schemas.learning_tutoring import RequestTutoring
        run, row = await self.trouble()
        service = LearningAgentDecisionService(ModelStub())
        await service.process(self.db, 101, row.id)
        run = await service.adjust(self.db, 101, run['id'], row.id,
            AdjustmentCommand(**self.body(run).model_dump(), proposal_id=row.proposal['proposal_id']), 'confirm')
        run = (await self.current(run))['run']
        model = TutorStub()
        tutor = LearningTutoringService(model)
        body = RequestTutoring(**self.body(run).model_dump(), request_kind='explanation', student_question='请解释补习资料')
        run = (await tutor.request(self.db, 101, run['current_activity_id'], 'activity', body))['run']
        self.assertEqual(model.payloads[-1]['model_input']['materials'], [])
        run = await self.finish_current(run)
        run = (await self.current(run))['run']
        attempt = next(a['attempt']['id'] for a in run['activities'] if a['id'] == run['current_activity_id'])
        body = RequestTutoring(**self.body(run).model_dump(), request_kind='hint', student_question='请给关注点')
        run = (await tutor.request(self.db, 101, attempt, 'attempt', body))['run']
        self.assertEqual(len(model.payloads[-1]['model_input']['materials']), 1)
        self.assertEqual(run['tutorings'][-1]['status'], 'completed')

    async def test_started_next_question_rejects_late_patch(self):
        run, row = await self.trouble()
        service = LearningAgentDecisionService(ModelStub())
        await service.process(self.db, 101, row.id)
        entered = await self.current(run)
        with self.assertRaises(HTTPException):
            await service.adjust(self.db, 101, run['id'], row.id,
                AdjustmentCommand(**self.body(entered['run']).model_dump(), proposal_id=row.proposal['proposal_id']), 'confirm')
        self.assertEqual(self.session.get(LearningActivity, entered['run']['current_activity_id']).status, 'in_progress')

    async def test_correct_intervening_answer_resets_failure_window(self):
        run = await self.finish_current(await self.active())
        run = await self.finish_current(run, wrong=True, help_used=True)
        run = await self.finish_current(run)
        await self.finish_current(run, wrong=True)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(LearningAgentDecision)), 0)

    async def test_insufficient_diagnosis_does_not_call_planner(self):
        run, row = await self.trouble()
        model = DiagnosisStub()
        model.choice = 'collect'
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(row.status, 'completed')
        self.assertEqual(len(model.payloads), 1)

    async def test_unknown_dispatch_not_resent(self):
        run, row = await self.trouble()
        row.status, row.started_at = 'diagnosing', now()-timedelta(seconds=91)
        self.session.commit()
        model = ModelStub()
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(row.status, 'failed')
        self.assertEqual(model.payloads, [])

    async def test_manual_diagnosis_is_reused_by_automatic_cycle(self):
        run, row = await self.trouble()
        from app.services.learning_diagnosis_service import LearningDiagnosisService
        model = ModelStub()
        await LearningDiagnosisService(model).request(self.db, 101, row.evidence_ids[-1], self.body(run))
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(len(model.payloads), 1)
        self.assertEqual(len(model.local), 1)

    async def test_cross_account_cannot_read_or_confirm(self):
        run, row = await self.trouble()
        with self.assertRaises(HTTPException) as error:
            await LearningAgentDecisionService().process(self.db, 102, row.id)
        self.assertEqual(error.exception.status_code, 404)

    async def test_total_budget_counts_legacy_without_double_counting(self):
        run = await self.active()
        persisted = self.session.get(LearningRun, run['id'])
        for i in range(3):
            await reserve(self.db, persisted, 'planning', 'fixture:legacy' + str(i))
            persisted.planning_requests += 1
        for i in range(4):
            await reserve(self.db, persisted, 'diagnosis', 'fixture:d' + str(i))
        for i in range(4):
            await reserve(self.db, persisted, 'tutoring', 'fixture:t' + str(i))
        state, _ = await usage(self.db, persisted)
        self.assertEqual((state['reserved'], state['remaining']), (12, None))
        await reserve(self.db, persisted, 'tutoring', 'fixture:over')
        self.assertEqual((await usage(self.db, persisted))[0]['reserved'], 13)
        with self.assertRaises(HTTPException):
            await reserve(self.db, persisted, 'tutoring', 'fixture:over')

    async def test_budget_exhaustion_preserves_activity_submission(self):
        run = await self.finish_current(await self.active())
        persisted = self.session.get(LearningRun, run['id'])
        persisted.planning_requests = 20
        self.session.commit()
        await reserve(self.db, persisted, 'diagnosis', 'fixture:allowed')
        self.assertEqual((await self.finish_current(run))['status'], 'active')


    async def test_failed_local_model_keeps_reservation_and_no_automatic_retry(self):
        run, row = await self.trouble()
        model = ModelStub()
        from unittest.mock import AsyncMock
        model.replan_local = AsyncMock(side_effect=HTTPException(503, '明确替身失败'))
        service = LearningAgentDecisionService(model)
        await service.process(self.db, 101, row.id)
        await service.process(self.db, 101, row.id)
        self.assertEqual(row.status, 'failed')
        self.assertEqual(model.replan_local.await_count, 1)
        current = await self.service.read(self.db, 101, run['id'])
        self.assertEqual(current['agent_budget']['reserved'], 3)

    async def test_foreign_candidate_rejected_and_original_schedule_unchanged(self):
        run, row = await self.trouble()
        model = ModelStub()
        original = model.replan_local
        async def forged(payload):
            result = await original(payload)
            result['proposal']['draft']['activities'][0]['candidate_id'] = 'foreign:resource'
            return result
        model.replan_local = forged
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(row.status, 'failed')
        self.assertEqual((await self.service.read(self.db, 101, run['id']))['activities'], run['activities'])

    async def test_time_shortage_does_not_call_local_planner(self):
        run, row = await self.trouble()
        self.session.get(LearningRun, run['id']).minutes = 1
        self.session.commit()
        model = ModelStub()
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(row.status, 'deferred')
        self.assertEqual(len(model.local), 0)

    async def test_model_waiting_while_next_activity_entered_does_not_move_it(self):
        run, row = await self.trouble()
        model = ModelStub()
        original = model.replan_local
        async def changed(payload):
            await self.current(run)
            return await original(payload)
        model.replan_local = changed
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(row.status, 'stale')
        self.assertEqual(self.session.get(LearningActivity, run['current_activity_id']).status, 'in_progress')

    async def test_pending_dispatch_waits_without_second_diagnosis(self):
        run, row = await self.trouble()
        row.status = 'diagnosing'
        self.session.commit()
        model = ModelStub()
        await LearningAgentDecisionService(model).process(self.db, 101, row.id)
        self.assertEqual(model.payloads, [])
        self.assertEqual(row.status, 'diagnosing')
