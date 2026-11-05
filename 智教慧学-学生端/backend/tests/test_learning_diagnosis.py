"""已提交证据的持久诊断，显式模型替身，实际 SQL 与原判分账本。"""
from copy import deepcopy
from datetime import timedelta
import json
import unittest
from unittest.mock import AsyncMock
from fastapi import HTTPException
from sqlalchemy import select, func

import test_learning_runs as baseline
from app.models.learning_run import LearningDiagnosis, LearningAttempt, LearningResource, LearningRun, LearningActivity
from app.models import StudentKnowledgeMastery, ExerciseRecord
from app.services.learning_diagnosis_service import LearningDiagnosisService
from app.services.learning_run_service import now


class GroundedContentTests(unittest.TestCase):
    def test_observed_unsupported_claims_rejected_in_diagnosis_and_patch(self):
        from app.schemas.learning_diagnosis import DiagnosisContent
        from app.schemas.learning_adjustment import LocalDraft
        from pydantic import ValidationError
        for claim in ('独立作答出现后序式倒序', '题干答案标记不一致', '本次错误提示学生尚未稳定掌握'):
            with self.assertRaises(ValidationError):
                DiagnosisContent(status='insufficient_evidence', summary=claim, hypotheses=[],
                    verification_needs=['请逐步说明'], next_action='collect_evidence', suggestion='继续核验')
            with self.assertRaises(ValidationError):
                LocalDraft(status='no_change', reason=claim, activities=[])


class DiagnosisStub:
    def __init__(self):
        self.payloads=[]

    async def diagnose(self,payload):
        self.payloads.append(deepcopy(payload))
        source,context=payload['model_input'],payload['context']
        failed=[e['evidence_id'] for e in source['evidence'] if not e['correct']]
        proposal=dict(schema_version=source['schema_version'],engine='llm',model='explicit-test-stub',decision_id='fixture:decision',
            based_on=source['based_on'],evidence_digest=source['evidence_digest'],focus_evidence_id=source['focus_evidence_id'],
            capability_id=source['capability_id'],trace_id=context['trace_id'],usage=dict(model_requests=1,tool_calls=0),
            status='hypotheses' if failed else 'insufficient_evidence',summary='合成替身分析，不是教学质量验收',
            hypotheses=[dict(statement='暂定解释',supporting_evidence_ids=failed,uncertainty='需分步口述核验',confidence='low')] if failed else [],
            verification_needs=['请说明每一步'],next_action='collect_evidence',suggestion='继续核验')
        if source.get('diagnosis_choices'):
            selected=next((c for c in source['diagnosis_choices'] if c['choice_id']==getattr(self,'choice','review')),source['diagnosis_choices'][0])
            proposal.update({key:value for key,value in selected.items() if key!='choice_id'})
        record=dict(role='diagnosis',model=proposal['model'],decision_id=proposal['decision_id'],based_on=source['based_on'],
            trace_id=context['trace_id'],usage=proposal['usage'])
        return dict(success=True,proposal=proposal,error=None,call_record=record)


class LearningDiagnosisTests(unittest.IsolatedAsyncioTestCase):
    setUp=baseline.LearningRunTests.setUp
    asyncSetUp=baseline.LearningRunTests.asyncSetUp
    key=baseline.LearningRunTests.key
    body=baseline.LearningRunTests.body
    create=baseline.LearningRunTests.create
    current=baseline.LearningRunTests.current
    finish_current=baseline.LearningRunTests.finish_current
    active=baseline.LearningRunTests.active

    async def submitted(self,wrong=True):
        run=await self.active()
        run=await self.finish_current(run)
        run=await self.finish_current(run,wrong=wrong)
        focus=next(a['attempt']['id'] for a in run['activities'] if a['attempt'] and a['attempt']['answer_saved'])
        self.diagnostic_model=DiagnosisStub()
        self.diagnostic=LearningDiagnosisService(self.diagnostic_model)
        return run,focus

    async def test_persistent_analysis_reuses_success_and_never_changes_ledger(self):
        run,focus=await self.submitted()
        before=(self.session.get(LearningRun,run['id']).version,self.session.get(StudentKnowledgeMastery,(101,10,'中序遍历')).answered_count,
                self.session.scalar(select(func.count()).select_from(ExerciseRecord)))
        body=self.body(run)
        first=await self.diagnostic.request(self.db,101,focus,body)
        self.assertEqual(first['run']['diagnoses'][0]['status'],'completed')
        await self.diagnostic.request(self.db,101,focus,body)
        await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(len(self.diagnostic_model.payloads),1)
        self.assertEqual(len(await self.diagnostic.read(self.db,101,focus)),1)
        self.assertEqual(before,(self.session.get(LearningRun,run['id']).version,self.session.get(StudentKnowledgeMastery,(101,10,'中序遍历')).answered_count,
                self.session.scalar(select(func.count()).select_from(ExerciseRecord))))

    async def test_only_submitted_window_no_future_resources(self):
        run,focus=await self.submitted()
        await self.diagnostic.request(self.db,101,focus,self.body(run))
        payload=self.diagnostic_model.payloads[0]
        self.assertEqual([e['evidence_id'] for e in payload['model_input']['evidence']],[focus])
        self.assertNotIn('remediation_context',payload['model_input'])
        for activity in run['activities']:
            if activity['attempt'] is None:
                resource=self.session.get(LearningResource,self.session.get(LearningActivity,activity['id']).resource_id)
                self.assertNotIn(resource.id,json.dumps(payload))

    async def test_immutable_receipt_not_overwritten_exercise_record(self):
        run,focus=await self.submitted()
        attempt=self.session.get(LearningAttempt,focus)
        record=self.session.get(ExerciseRecord,attempt.exercise_record_id)
        record.do_stu_answer='D';record.do_isTrue=True
        self.session.commit()
        await self.diagnostic.request(self.db,101,focus,self.body(run))
        e=self.diagnostic_model.payloads[0]['model_input']['evidence'][0]
        self.assertEqual(e['answer'],attempt.answer)
        self.assertFalse(e['correct'])

    async def test_open_attempt_cannot_reveal_answer_or_call_model(self):
        run=await self.active();run=await self.finish_current(run)
        entered=await self.current(run)
        focus=next(a['attempt']['id'] for a in entered['run']['activities'] if a['attempt'])
        diagnostic=LearningDiagnosisService(DiagnosisStub())
        with self.assertRaises(HTTPException):
            await diagnostic.request(self.db,101,focus,self.body(entered['run']))
        self.assertEqual(diagnostic.client.payloads,[])

    async def test_cross_student_read_and_request_denied(self):
        run,focus=await self.submitted()
        for call in (self.diagnostic.read(self.db,102,focus),self.diagnostic.request(self.db,102,focus,self.body(run))):
            with self.assertRaises(HTTPException) as caught:
                await call
            self.assertEqual(caught.exception.status_code,404)
        self.assertEqual(self.diagnostic_model.payloads,[])

    async def test_business_sync_issue_defers_without_model(self):
        run,focus=await self.submitted()
        attempt=self.session.get(LearningAttempt,focus);attempt.status='graded';self.session.commit()
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'deferred')
        self.assertFalse(self.session.scalar(select(LearningDiagnosis)).model_reserved)
        self.assertEqual(self.diagnostic_model.payloads,[])

    async def test_resource_change_defers_without_model(self):
        run,focus=await self.submitted()
        resource=self.session.get(LearningResource,self.session.get(LearningAttempt,focus).resource_id)
        resource.reviewed=False;self.session.commit()
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'deferred')
        self.assertEqual(self.diagnostic_model.payloads,[])

    async def test_unknown_tree_grammar_defers_without_model_reservation(self):
        from app.services.learning_catalog import resource_version
        for resource in self.session.scalars(select(LearningResource).where(LearningResource.kind=='question')):
            resource.content=dict(resource.content,question_description='未知中序格式')
            resource.version=resource_version(resource)
        self.session.commit()
        run,focus=await self.submitted()
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'deferred')
        self.assertFalse(self.session.scalar(select(LearningDiagnosis)).model_reserved)
        self.assertEqual(self.diagnostic_model.payloads,[])

    async def test_rewritten_root_position_or_action_rejected_without_ledger_change(self):
        run,focus=await self.submitted()
        original=self.diagnostic_model.diagnose
        for key,value in (('summary','根节点K在左右子树内容之前访问'),('next_action','independent_verification')):
            async def changed(payload):
                response=await original(payload)
                response['proposal'][key]=value
                return response
            self.diagnostic_model.diagnose=changed
            result=await self.diagnostic.request(self.db,101,focus,self.body(run))
            self.assertEqual(result['run']['diagnoses'][-1]['status'],'failed')
            self.assertIsNone(result['run']['diagnoses'][-1]['result'])
            self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),1)

    async def test_correct_focus_after_wrong_uses_insufficient_choice(self):
        run,_=await self.submitted()
        run=await self.finish_current(run)
        focus=[a['attempt']['id'] for a in run['activities'] if a['attempt'] and a['attempt']['answer_saved']][-1]
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        content=result['run']['diagnoses'][-1]['result']
        self.assertEqual(content['status'],'insufficient_evidence')
        self.assertEqual(content['hypotheses'],[])
        self.assertNotIn('remediation_context',self.diagnostic_model.payloads[-1]['model_input'])

    async def test_failure_budget_two_per_attempt_and_same_command_no_retry(self):
        run,focus=await self.submitted()
        self.diagnostic_model.diagnose=AsyncMock(side_effect=HTTPException(503,'故障注入'))
        first=self.body(run)
        await self.diagnostic.request(self.db,101,focus,first)
        await self.diagnostic.request(self.db,101,focus,first)
        await self.diagnostic.request(self.db,101,focus,self.body(run))
        with self.assertRaises(HTTPException):
            await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(self.diagnostic_model.diagnose.call_count,2)

    async def test_pending_reservation_reused_until_explicit_expiry_retry(self):
        run,focus=await self.submitted()
        self.diagnostic_model.diagnose=AsyncMock(side_effect=RuntimeError('模拟进程退出'))
        first=self.body(run)
        with self.assertRaises(RuntimeError):
            await self.diagnostic.request(self.db,101,focus,first)
        self.diagnostic_model.diagnose=DiagnosisStub().diagnose
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'pending')
        row=self.session.scalar(select(LearningDiagnosis));row.started_at=now()-timedelta(seconds=91);self.session.commit()
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual([r['status'] for r in result['run']['diagnoses']],['failed','completed'])

    async def test_post_network_version_change_discards_result(self):
        run,focus=await self.submitted()
        original=self.diagnostic_model.diagnose
        async def changing(payload):
            response=await original(payload)
            row=self.session.get(LearningRun,run['id']);row.version+=1;self.session.commit()
            return response
        self.diagnostic_model.diagnose=changing
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'stale')
        self.assertIsNone(result['run']['diagnoses'][0]['result'])

    async def test_fabricated_evidence_is_rejected_in_business_service(self):
        run,focus=await self.submitted()
        original=self.diagnostic_model.diagnose
        async def invent(payload):
            response=await original(payload)
            response['proposal']['hypotheses'][0]['supporting_evidence_ids']=['future:attempt']
            return response
        self.diagnostic_model.diagnose=invent
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(result['run']['diagnoses'][0]['status'],'failed')

    async def test_correct_answer_has_no_difficulty_hypothesis(self):
        run,focus=await self.submitted(wrong=False)
        result=await self.diagnostic.request(self.db,101,focus,self.body(run))
        diagnosis=result['run']['diagnoses'][0]['result']
        self.assertEqual(diagnosis['status'],'insufficient_evidence')
        self.assertEqual(diagnosis['hypotheses'],[])

    async def test_run_budget_shared_across_attempts_and_failures(self):
        run,focus=await self.submitted()
        self.diagnostic_model.diagnose=AsyncMock(side_effect=HTTPException(503,'故障注入'))
        for _ in range(2):
            await self.diagnostic.request(self.db,101,focus,self.body(run))
        run=await self.finish_current(run,wrong=True)
        focus=[a['attempt']['id'] for a in run['activities'] if a['attempt'] and a['attempt']['answer_saved']][-1]
        for _ in range(2):
            await self.diagnostic.request(self.db,101,focus,self.body(run))
        run=await self.finish_current(run,wrong=True)
        focus=[a['attempt']['id'] for a in run['activities'] if a['attempt'] and a['attempt']['answer_saved']][-1]
        with self.assertRaises(HTTPException) as caught:
            await self.diagnostic.request(self.db,101,focus,self.body(run))
        self.assertEqual(caught.exception.status_code,409)
        self.assertEqual(self.diagnostic_model.diagnose.call_count,4)

    async def test_request_identity_cannot_be_rewritten(self):
        run,focus=await self.submitted()
        body=self.body(run)
        await self.diagnostic.request(self.db,101,focus,body)
        changed=body.model_copy(update={'expected_version':body.expected_version+1})
        with self.assertRaises(HTTPException) as caught:
            await self.diagnostic.request(self.db,101,focus,changed)
        self.assertEqual(caught.exception.status_code,409)
        self.assertEqual(len(self.diagnostic_model.payloads),1)
