"""栈教学核验的分流、本人背景、幂等、更新分析与原学习账本隔离。"""
from copy import deepcopy
import unittest
from fastapi import HTTPException
from sqlalchemy import select, func
import test_learning_runs as baseline
import test_learning_framework as framework
from test_learning_diagnosis import DiagnosisStub
from test_learning_tutoring_guidance import BODY, OPTIONS
from app.models import ExerciseRecord, StudentKnowledgeMastery
from app.models.stuck_point import StuckPoint
from app.models.mistake_pattern import MistakePattern
from app.models.consolidation import UserPreference
from app.models.learning_run import LearningDiagnosis, LearningRun, LearningAttempt, LearningAgentCall, LearningResource
from app.schemas.learning_run import ControlRun
from app.schemas.learning_diagnosis import SubmitSkillChecks
from app.services.learning_diagnosis_service import LearningDiagnosisService
from app.services.learning_stack_diagnosis import stack_context, assess_checks, public_checks, personal_background


class StackFactsTests(unittest.TestCase):
    def source(self, answer='A'):
        return dict(body=BODY,options=OPTIONS,answer=answer,reference_answer='B',correct=answer=='B')

    def test_actual_selection_changes_observation_and_answer_keys_remain_private(self):
        first,checks=stack_context([self.source()])
        second,_=stack_context([self.source('C')])
        self.assertNotEqual(first['observation'],second['observation'])
        self.assertIn('选择A',first['observation'])
        self.assertIn('选择C',second['observation'])
        self.assertEqual(len(checks),3)
        self.assertTrue(all('expected' not in c and 'explanation' not in c for c in public_checks(checks)))
        self.assertEqual({s['skill_id'] for s in first['skills']},{c['skill_id'] for c in checks})

    def test_top_wrong_state_wrong_and_all_passed_have_distinct_advice(self):
        _,checks=stack_context([self.source()])
        answers={c['id']:c['expected'] for c in checks}
        all_passed=assess_checks(checks,answers)
        self.assertIn('暂不支持',all_passed['summary'])
        self.assertIn('不证明长期掌握',all_passed['suggestion'])
        wrong=lambda c: next(k for k in 'ABCD' if k!=c['expected'])
        top=assess_checks(checks,{**answers,'stack_top':wrong(checks[0])})
        state=assess_checks(checks,{**answers,'state_tracking':wrong(checks[1])})
        blocked=assess_checks(checks,{**answers,'sequence_feasibility':wrong(checks[2])})
        self.assertIn('栈顶概念',top['summary'])
        self.assertIn('状态更新',state['summary'])
        self.assertIn('不能直接取出',blocked['suggestion'])
        self.assertEqual(len({r['suggestion'] for r in (top,state,blocked,all_passed)}),4)

    def test_every_reviewed_explicit_variant_has_verified_difference_and_two_checks(self):
        from types import SimpleNamespace
        from app.services.stack_resources import reviewed_stack_pack
        question=SimpleNamespace(question_id=1,question_type='single_choice',question_description=BODY,
            question_options={s[0]:s[3:] for s in OPTIONS},question_answer='B',question_explanation='合成参考',
            kg_id=20,kg_node_uid='fixture:stack',question_difficulty=3)
        pack=reviewed_stack_pack('后进先出，栈模拟。',question)
        for resource in pack[2:]:
            content=resource['content'];reference=content['question_answer']
            for answer in 'ABCD':
                context,checks=stack_context([dict(body=content['question_description'],options=content['question_options'],
                    answer=answer,reference_answer=reference,correct=answer==reference)])
                self.assertEqual(len(checks),2)
                self.assertEqual('首个不同' in context['observation'],answer!=reference)


class TeachingStub(DiagnosisStub):
    async def diagnose(self,payload):
        result=await super().diagnose(payload)
        context=payload['model_input'].get('teaching_context')
        if context:
            from app.services.learning_stack_diagnosis import teaching_summary
            result['proposal']['summary']=teaching_summary(context)
            available=[s['skill_id'] for s in context['skills']]
            if context['assessment']:
                available=[s['skill_id'] for s in context['assessment']['skills'] if not s['correct']]
            if available and result['proposal']['hypotheses']:
                result['proposal']['skill_gaps']=[dict(**result['proposal']['hypotheses'][0],skill_id=available[0])]
            else:
                result['proposal'].update(status='insufficient_evidence',hypotheses=[],skill_gaps=[])
        return result


class StackDiagnosisTests(unittest.IsolatedAsyncioTestCase):
    async def test_raw_api_rejects_free_causal_summary_even_when_skill_ids_are_valid(self):
        run,focus,row=await self.diagnosed()
        payload=row.model_input
        response=await self.diagnostic_model.diagnose(payload)
        self.assertIn('不能确定本题错因',response['proposal']['summary'])
        response['proposal']['summary']='未显示受过帮助，因此更可能是状态问题而非审题。'
        with self.assertRaises(ValueError):self.diagnostic._validate(response,payload)
    asyncSetUp=baseline.LearningRunTests.asyncSetUp
    key=baseline.LearningRunTests.key
    body=baseline.LearningRunTests.body
    current=baseline.LearningRunTests.current
    finish_current=baseline.LearningRunTests.finish_current
    async def stack(self):
        return await framework.FrameworkTests.stack(self,verified_grammar=True)

    def setUp(self):
        baseline.LearningRunTests.setUp(self)
        for model in (StuckPoint,MistakePattern):model.__table__.create(self.engine)

    async def diagnosed(self):
        run=await self.stack()
        run=await self.service.control(self.db,101,run['id'],ControlRun(**self.body(run).model_dump(),
            action='confirm',decision_id=run['proposal']['decision_id']))
        run=await self.finish_current(run)
        run=await self.finish_current(run,wrong=True)
        focus=next(a['attempt']['id'] for a in run['activities'] if a['attempt'] and a['attempt']['answer_saved'])
        self.diagnostic_model=TeachingStub()
        self.diagnostic=LearningDiagnosisService(self.diagnostic_model)
        run=(await self.diagnostic.request(self.db,101,focus,self.body(run)))['run']
        self.assertEqual(run['diagnoses'][0]['status'],'completed',run['diagnoses'])
        return run,focus,self.session.get(LearningDiagnosis,run['diagnoses'][0]['id'])

    def answers(self,row,wrong=None):
        return {c['id']:(next(k for k in 'ABCD' if k!=c['expected']) if c['id']==wrong else c['expected'])
            for c in row.model_input['skill_checks']}

    def ledger(self,run):
        mastery=self.session.get(StudentKnowledgeMastery,(101,10,'栈'))
        return (self.session.scalar(select(func.count()).select_from(ExerciseRecord)),mastery.answered_count,
            mastery.correct_count,run['independent_passed'],self.session.scalar(select(func.count()).select_from(LearningAgentCall)))

    async def test_checks_are_persistent_idempotent_unscored_and_updated_analysis_uses_results(self):
        run,focus,row=await self.diagnosed()
        before=self.ledger(run)
        command=SubmitSkillChecks(**self.body(run).model_dump(),answers=self.answers(row,'state_tracking'))
        result=await self.diagnostic.check(self.db,101,row.id,command)
        self.assertIn('状态更新',result['run']['diagnoses'][0]['result']['assessment']['summary'])
        self.assertEqual(before,self.ledger(result['run']))
        self.assertEqual(result['run']['version'],run['version']+1)
        repeated=await self.diagnostic.check(self.db,101,row.id,command)
        self.assertEqual(repeated['run']['version'],result['run']['version'])
        self.assertEqual(len(self.diagnostic_model.payloads),1)
        old_result=deepcopy(row.result)
        updated=(await self.diagnostic.request(self.db,101,focus,self.body(result['run'])))['run']
        self.assertEqual(len(self.diagnostic_model.payloads),2)
        self.assertEqual(len(updated['diagnoses']),2)
        source=self.diagnostic_model.payloads[-1]['model_input']
        self.assertIn('状态更新',source['teaching_context']['assessment']['summary'])
        self.assertNotIn('skill_checks',source)
        self.assertNotEqual(self.diagnostic_model.payloads[0]['model_input']['evidence_digest'],source['evidence_digest'])
        self.assertEqual(self.session.get(LearningDiagnosis,row.id).result,old_result)
        newest=next(d for d in updated['diagnoses'] if d['id']!=row.id)
        self.assertTrue(newest['result']['analysis_after_checks'])
        self.assertEqual(newest['result']['skill_gaps'][0]['skill_id'],'state_tracking')
        await self.diagnostic.request(self.db,101,focus,self.body(updated))
        self.assertEqual(len(self.diagnostic_model.payloads),2)

    async def test_foreign_stale_paused_and_rewritten_answers_are_rejected(self):
        run,_,row=await self.diagnosed()
        command=SubmitSkillChecks(**self.body(run).model_dump(),answers=self.answers(row))
        with self.assertRaises(HTTPException) as caught:await self.diagnostic.check(self.db,102,row.id,command)
        self.assertEqual(caught.exception.status_code,404)
        stale=command.model_copy(update={'expected_version':run['version']-1})
        with self.assertRaises(HTTPException) as caught:await self.diagnostic.check(self.db,101,row.id,stale)
        self.assertEqual(caught.exception.status_code,409)
        task=self.session.get(LearningRun,run['id'])
        for status in ('paused','ended'):
            task.status=status;self.session.commit()
            with self.assertRaises(HTTPException) as caught:await self.diagnostic.check(self.db,101,row.id,command)
            self.assertEqual(caught.exception.status_code,409)
        task.status='active';self.session.commit()
        result=await self.diagnostic.check(self.db,101,row.id,command)
        rewritten=command.model_copy(update={'answers':self.answers(row,'stack_top')})
        for body in (rewritten,SubmitSkillChecks(**self.body(result['run']).model_dump(),answers=self.answers(row))):
            with self.assertRaises(HTTPException) as caught:await self.diagnostic.check(self.db,101,row.id,body)
            self.assertEqual(caught.exception.status_code,409)
        self.assertEqual(len(self.diagnostic_model.payloads),1)

    async def test_background_is_exact_person_graph_uid_and_preference_bounded(self):
        run,focus,_=await self.diagnosed()
        task=self.session.get(LearningRun,run['id'])
        for student,graph,uid,text in ((101,20,'fixture:stack','本人核验背景'),(102,20,'fixture:stack','他人内容'),
            (101,21,'fixture:stack','异图内容'),(101,20,'other:uid','异节点内容')):
            self.session.add(StuckPoint(stu_id=student,kg_id=graph,kg_node_uid=uid,description=text))
        self.session.add(MistakePattern(stu_id=101,course_id=11,kg_id=20,kg_node_uid='fixture:stack',description='异课程内容'))
        self.session.commit()
        background=' '.join(await personal_background(self.db,task))
        self.assertIn('本人核验背景',background)
        self.assertNotIn('他人内容',background);self.assertNotIn('异图内容',background)
        self.assertNotIn('异节点内容',background);self.assertNotIn('异课程内容',background)
        self.session.add(UserPreference(stu_id=101,personalization=False));self.session.commit()
        before=self.db.execute.call_count
        snapshot=await self.diagnostic._snapshot(self.db,task,self.session.get(LearningAttempt,focus))
        self.assertIn('个性化未开启',snapshot[6]['background'][0])
        queries=[str(c.args[0]) for c in self.db.execute.call_args_list[before:]]
        self.assertFalse(any('FROM stuck_points' in q or 'FROM mistake_patterns' in q or 'FROM student_knowledge_mastery' in q for q in queries))

    async def test_model_cannot_relabel_passed_probe_as_gap_or_forge_evidence(self):
        run,focus,row=await self.diagnosed()
        result=await self.diagnostic.check(self.db,101,row.id,SubmitSkillChecks(**self.body(run).model_dump(),answers=self.answers(row,'state_tracking')))
        await self.diagnostic.request(self.db,101,focus,self.body(result['run']))
        payload=self.diagnostic_model.payloads[-1]
        response=await self.diagnostic_model.diagnose(payload)
        for gap in (dict(skill_id='stack_top'),dict(skill_id='unknown'),dict(supporting_evidence_ids=['future']),dict(statement='你不会识别栈顶')):
            changed=deepcopy(response)
            changed['proposal']['skill_gaps'][0].update(gap)
            with self.assertRaises(ValueError):self.diagnostic._validate(changed,payload)

    async def test_resource_change_or_incomplete_probe_set_cannot_save_assessment(self):
        run,focus,row=await self.diagnosed()
        before=self.ledger(run)
        answers=self.answers(row)
        unknown={**answers};unknown['unknown']=unknown.pop('stack_top')
        with self.assertRaises(HTTPException) as caught:
            await self.diagnostic.check(self.db,101,row.id,SubmitSkillChecks(**self.body(run).model_dump(),answers=unknown))
        self.assertEqual(caught.exception.status_code,409)
        attempt=self.session.get(LearningAttempt,focus)
        self.session.get(LearningResource,attempt.resource_id).version='changed:resource'
        self.session.commit()
        with self.assertRaises(HTTPException) as caught:
            await self.diagnostic.check(self.db,101,row.id,SubmitSkillChecks(**self.body(run).model_dump(),answers=answers))
        self.assertEqual(caught.exception.status_code,409)
        self.assertNotIn('assessment',self.session.get(LearningDiagnosis,row.id).result)
        self.assertEqual(before,self.ledger(run))
