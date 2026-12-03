"""诊断分支收尾：隔离完整HTTP/真实Agent/明确模型替身，真实模型零次。"""
import argparse
import asyncio
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
from sqlalchemy import select

from _learning_http_fixture import JWT_SECRET, model_draft
from check_learning_http_recovery import Lab, save, until
from smoke_learning_run import command, solve
from app.core.config import settings
from app.models.learning_run import LearningAgentCall

SCENARIOS = ('demonstrate', 'collect_wrong', 'collect_correct', 'invalid_correct', 'practice_read_only')


class DiagnosisLab(Lab):
    def __init__(self, evidence, scenario):
        super().__init__(evidence, scenario, fresh_catalog=True)
        self.model_io = []
        self.gate.draft = self.draft

    def draft(self, payload):
        if 'diagnosis_choices' in payload:
            choice = 'demonstrate' if self.scenario in ('demonstrate', 'invalid_correct', 'practice_read_only') else 'collect'
            role, result = 'diagnose', dict(choice_id=choice)
        else:
            role, result = model_draft(payload)
            if role == 'replan-local' and self.scenario == 'practice_read_only':
                result['activities'] = [a for a in result['activities'] if a['mode'] == 'learn']
        self.model_io.append(dict(role=role, input=deepcopy(payload), output=deepcopy(result)))
        return role, result

    async def post(self, path, run, **extra):
        return await self.request(self.a_port, 'POST', path, command(run, **extra))

    async def enter(self, run):
        return await self.post('/activities/' + run['current_activity_id'] + '/enter', run)

    async def finish(self, run):
        entered = await self.enter(run)
        run = entered['run']
        activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
        if activity['mode'] == 'learn':
            return await self.post('/activities/' + activity['id'] + '/acknowledge', run)
        answer = solve(entered['content'])
        result = await self.post('/attempts/' + activity['attempt']['id'] + '/submit', run, answer=answer)
        assert result['receipt']['status'] == 'synced'
        return result['run']

    async def verify(self):
        create = dict(request_id=str(uuid4()), course_id=10, goal='独立完成中序遍历', scope='binary_tree.inorder',
                      scope_confirmed=True, minutes=120)
        run = await self.request(self.a_port, 'POST', '/runs', create)
        self.state['run_id'] = run['id']
        assert run['status'] == 'awaiting_confirmation'
        assert await self.request(self.a_port, 'POST', '/runs', create) == run
        run = await self.post('/runs/' + run['id'] + '/commands', run, action='confirm', decision_id=run['proposal']['decision_id'])
        frozen = deepcopy(run['completion_policy'])
        run = await self.finish(run)
        correct = self.scenario in ('collect_correct', 'invalid_correct')
        for index in range(1 if correct else 2):
            entered = await self.enter(run)
            run = entered['run']
            activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
            attempt = activity['attempt']['id']
            if not correct and index == 0:
                run = (await self.post('/attempts/' + attempt + '/help', run))['run']
            answer = solve(entered['content'])
            if not correct:
                answer = next(c for c in 'ABCD' if c != answer)
            result = await self.post('/attempts/' + attempt + '/submit', run, answer=answer)
            assert result['receipt']['status'] == 'synced'
            run = result['run']
        original_activities = deepcopy(run['activities'])
        return_id, original_passed = run['current_activity_id'], run['independent_passed']
        baseline = await self.ledger()
        if correct:
            body = command(run)
            path = '/attempts/' + attempt + '/diagnose'
            result = await self.request(self.a_port, 'POST', path, body)
            assert await self.request(self.a_port, 'POST', path, body) == result
            run = result['run']
            assert not run['decisions']
        else:
            async def settled():
                current = await self.read(self.a_port)
                rows = current['decisions']
                return current if rows and rows[0]['status'] in ('completed', 'awaiting_confirmation', 'deferred', 'failed') else False
            run = await until(settled)
        assert await self.ledger() == baseline, '诊断/建议不能写学习账本'
        assert run['activities'] == original_activities and run['current_activity_id'] == return_id
        assert run['independent_passed'] == original_passed and run['completion_policy'] == frozen
        diagnosis = run['diagnoses'][-1]
        if self.scenario == 'invalid_correct':
            assert diagnosis['status'] == 'failed' and diagnosis['result'] is None
            assert self.gate.model_calls == {'v2/plan':1, 'diagnose':1}
        else:
            assert diagnosis['status'] == 'completed'
            content = diagnosis['result']
            expected = 'collect_evidence' if self.scenario.startswith('collect') else 'practice_with_help'
            assert content['next_action'] == expected
            if expected == 'collect_evidence':
                assert content['status'] == 'insufficient_evidence' and not content['hypotheses']
                assert self.gate.model_calls == {'v2/plan':1, 'diagnose':1}
                if not correct:
                    assert run['decisions'][0]['status'] == 'completed' and run['decisions'][0]['proposal'] is None
            elif self.scenario == 'practice_read_only':
                assert run['decisions'][0]['status'] == 'failed' and run['decisions'][0]['proposal'] is None
                assert run['decisions'][0]['error_code'] == 'LOCAL_PROPOSAL_UNAVAILABLE'
                assert self.gate.model_calls == {'v2/plan':1, 'diagnose':1, 'replan-local':1}
            else:
                decision = run['decisions'][0]
                assert decision['status'] == 'awaiting_confirmation' and decision['return_activity_id'] == return_id
                body = command(run, proposal_id=decision['proposal']['proposal_id'])
                path = '/runs/' + run['id'] + '/adjustments/' + decision['id'] + '/confirm'
                run = await self.request(self.a_port, 'POST', path, body)
                assert await self.request(self.a_port, 'POST', path, body) == run
                remediation = []
                for _ in range(4):
                    if run['current_activity_id'] == return_id:
                        break
                    activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                    assert activity['mode'] in ('learn', 'practice')
                    remediation.append(activity['mode'])
                    run = await self.finish(run)
                    assert run['independent_passed'] == original_passed and run['completion_policy'] == frozen
                assert 'practice' in remediation and run['current_activity_id'] == return_id
                self.report.update(remediation=remediation, returned=True, independent_passed_after_remediation=run['independent_passed'])
        calls = deepcopy(self.gate.model_calls)
        first = await self.read(self.a_port)
        assert await self.read(self.a_port) == first and self.gate.model_calls == calls
        self.report.update(diagnosis=diagnosis, decision=run['decisions'], frozen_policy=frozen,
                           ledger_before_diagnosis=baseline, original_activities_unchanged_before_confirmation=True,
                           budget_before_completion=run['agent_budget'])
        if self.scenario == 'demonstrate':
            for _ in range(14):
                if run['status'] != 'active':
                    break
                run = await self.finish(run)
            assert run['status'] == 'completed' and run['independent_passed'] == 2
            assert run['completion_policy'] == frozen and self.gate.model_calls == calls
            self.report['final_status'] = run['status']
        else:
            run = await self.post('/runs/' + run['id'] + '/commands', run, action='end')
        ledger = await self.ledger()
        assert ledger['exercise_records']['count'] == ledger['answered_count']
        async with self.factory() as db:
            rows = (await db.execute(select(LearningAgentCall))).scalars().all()
            audit = [{c.name:getattr(row, c.name) for c in LearningAgentCall.__table__.columns} for row in rows]
        assert len(audit) == run['agent_budget']['reserved'] == sum(self.gate.model_calls.values())
        self.report.update(final_budget=run['agent_budget'], final_ledger=ledger, call_audit=audit, model_io=self.model_io)


async def main(args):
    if args.evidence.exists():
        raise ValueError('只使用新证据目录，不覆盖旧结果')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY = JWT_SECRET
    reports = []
    for scenario in args.scenario or SCENARIOS:
        lab = DiagnosisLab(args.evidence, scenario)
        try:
            await lab.setup()
            await lab.verify()
            lab.report['passed'] = True
        except Exception as error:
            lab.report.update(passed=False, error_type=type(error).__name__)
            raise
        finally:
            lab.report.update(model_io=lab.model_io, model_stub_http_calls=lab.gate.model_calls,
                              http=lab.http_events, processes=lab.process_meta)
            save(lab.path / 'report.json', lab.report)
            await lab.cleanup()
        reports.append(lab.report)
        save(args.evidence / 'summary.json', reports)
        print(f'{scenario}: 通过；真实模型0次', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--scenario', choices=SCENARIOS, action='append')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
