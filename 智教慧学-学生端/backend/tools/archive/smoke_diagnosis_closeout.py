"""诊断收尾自然样例：一个新账号、两个中序任务、最多6次可能调用。"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import select, func, text
from smoke_learning_run import PASSWORD, command, solve, cleanup, async_session, engine, Base, Student
from app.models.learning_run import (LearningRun, LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
    LearningDiagnosis, LearningTutoring, LearningAgentDecision, LearningAgentCall, LearningResource, LearningTopic)

MODELS = (LearningRun, LearningActivity, LearningExposure, LearningAttempt, LearningCommand, LearningDiagnosis,
          LearningTutoring, LearningAgentDecision, LearningAgentCall)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def check_ledger(result):
    # 旧练习记录每题一行；跨任务重做同题仍是新的真实提交。
    synced = [a for a in result['learning_attempts'] if a['status'] == 'synced']
    assert result['answered_count'] == len(synced)
    assert result['exercise_records'] == len({a['resource_id'] for a in synced})


async def protected(student_id=None):
    result = {}
    async with async_session() as db:
        for model in (*MODELS, LearningResource, LearningTopic):
            query = select(model)
            if student_id is not None and hasattr(model, 'stu_id'):
                query = query.where(model.stu_id != student_id)
            rows = (await db.execute(query)).scalars().all()
            values = sorted(json.dumps({c.name:getattr(row, c.name) for c in model.__table__.columns},
                                       sort_keys=True, ensure_ascii=False, default=str) for row in rows)
            result[model.__tablename__] = dict(count=len(values), sha256=hashlib.sha256('\n'.join(values).encode()).hexdigest())
        result['head'] = await db.scalar(text('SELECT version_num FROM alembic_version'))
    return result


async def main(args):
    root = args.evidence.resolve()
    if root.exists():
        raise ValueError('只使用新目录，不覆盖、恢复或复用旧账号/额度')
    root.mkdir(parents=True)
    state = dict(limit=6, tasks={}, attempts=[], cleaned=False)
    save(root / 'state.json', state)
    before = await protected()
    save(root / 'protected-before.json', before)
    assert before['learning_resources']['count'] == 25 and before['head'] == '037'

    def reserve(label, slots, body):
        if sum(a['slots'] for a in state['attempts']) + slots > 6 or any(a['status'] in ('sending', 'automatic_reserved') for a in state['attempts']):
            raise ValueError('预算已满或有未确定请求，不重发/扩额')
        entry = dict(label=label, slots=slots, body=body, status='automatic_reserved' if slots == 2 else 'sending')
        state['attempts'].append(entry)
        save(root / 'state.json', state)
        return entry

    async def audit(label):
        result = {}
        async with async_session() as db:
            for model in MODELS:
                rows = (await db.execute(select(model).where(model.stu_id == state['student_id']))).scalars().all()
                result[model.__tablename__] = [{c.name:getattr(row, c.name) for c in model.__table__.columns} for row in rows]
            result['exercise_records'] = await db.scalar(text('SELECT count(*) FROM exercise_records WHERE stu_id=:id'), dict(id=state['student_id']))
            result['answered_count'] = await db.scalar(text('SELECT coalesce(sum(answered_count),0) FROM student_knowledge_mastery WHERE stu_id=:id'), dict(id=state['student_id']))
        save(root / (label + '-audit.json'), result)
        check_ledger(result)
        assert len(result['learning_agent_calls']) <= sum(a['slots'] for a in state['attempts']) <= 6
        return result

    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, path, body=None, label=None):
                entry = reserve(label, 1, body) if label else None
                response = await client.request(method, path, json=body)
                if entry:
                    save(root / ('call-' + label + '.json'), dict(path=path, http_status=response.status_code, response=response.json()))
                    entry['status'] = 'returned'
                    save(root / 'state.json', state)
                assert response.status_code == 200, (path, response.status_code)
                return response.json()

            async def post(path, run, **extra):
                body = command(run, **extra)
                result = await call('POST', path, body)
                replay = await call('POST', path, body)
                assert (replay['receipt'] == result['receipt'] if path.endswith('/submit') else replay == result), '同命令重放不一致'
                return result

            async def enter(run):
                return await post('/learning/activities/' + run['current_activity_id'] + '/enter', run)

            async def finish(run):
                entered = await enter(run)
                run = entered['run']
                activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                if activity['mode'] == 'learn':
                    return await post('/learning/activities/' + activity['id'] + '/acknowledge', run)
                result = await post('/learning/attempts/' + activity['attempt']['id'] + '/submit', run, answer=solve(entered['content']))
                assert result['receipt']['status'] == 'synced'
                return result['run']

            suffix = uuid4().hex[:12]
            email = 'codex-diagnosis-closeout-' + suffix + '@example.invalid'
            student = await call('POST', '/auth/register/student', dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
            state.update(student_id=student['stu_id'], email=email)
            save(root / 'state.json', state)
            login = await call('POST', '/auth/login', dict(email=email, password=PASSWORD))
            client.headers['Authorization'] = 'Bearer ' + login['access_token']
            reports = []
            for scenario in ('blocked', 'correct'):
                body = dict(request_id=str(uuid4()), course_id=1, goal='独立完成中序遍历', scope='binary_tree.inorder',
                            scope_confirmed=True, minutes=120)
                run = await call('POST', '/learning/runs', body, scenario + '-planning')
                state['tasks'][scenario] = run['id']
                save(root / 'state.json', state)
                assert await call('POST', '/learning/runs', body) == run
                if run['status'] != 'awaiting_confirmation':
                    reports.append(dict(scenario=scenario, planning_status=run['status'], gaps=run['gaps']))
                    save(root / 'summary.json', reports)
                    continue
                run = await post('/learning/runs/' + run['id'] + '/commands', run, action='confirm', decision_id=run['proposal']['decision_id'])
                frozen = run['completion_policy']
                run = await finish(run)
                automatic = None
                for index in range(2 if scenario == 'blocked' else 1):
                    entered = await enter(run)
                    run = entered['run']
                    activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                    attempt = activity['attempt']['id']
                    if scenario == 'blocked' and index == 0:
                        run = (await post('/learning/attempts/' + attempt + '/help', run))['run']
                    answer = solve(entered['content'])
                    if scenario == 'blocked':
                        answer = next(c for c in 'ABCD' if c != answer)
                        if index == 1:
                            automatic = reserve('blocked-automatic', 2, dict(run_id=run['id']))
                    result = await post('/learning/attempts/' + attempt + '/submit', run, answer=answer)
                    assert result['receipt']['status'] == 'synced'
                    run = result['run']
                if automatic:
                    for _ in range(160):
                        run = await call('GET', '/learning/runs/' + run['id'])
                        if run['decisions'] and run['decisions'][0]['status'] not in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'):
                            break
                        await asyncio.sleep(.5)
                    assert run['decisions'] and run['decisions'][0]['status'] not in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch')
                    automatic['status'] = 'returned'
                    save(root / 'state.json', state)
                else:
                    body = command(run)
                    path = '/learning/attempts/' + attempt + '/diagnose'
                    result = await call('POST', path, body, 'correct-diagnosis')
                    assert await call('POST', path, body) == result
                    run = result['run']
                snapshot = await audit(scenario + '-diagnosis')
                calls = len(snapshot['learning_agent_calls'])
                diagnosis = run['diagnoses'][-1]
                save(root / (scenario + '-diagnosis.json'), diagnosis)
                returned, remediation = False, []
                if scenario == 'correct' and diagnosis['status'] == 'completed':
                    assert diagnosis['result']['status'] == 'insufficient_evidence'
                    assert diagnosis['result']['next_action'] == 'collect_evidence' and not diagnosis['result']['hypotheses']
                    assert not run['decisions']
                if run['decisions'] and run['decisions'][0]['status'] == 'awaiting_confirmation':
                    decision = run['decisions'][0]
                    return_id = decision['return_activity_id']
                    run = await post('/learning/runs/' + run['id'] + '/adjustments/' + decision['id'] + '/confirm', run,
                                     proposal_id=decision['proposal']['proposal_id'])
                    for _ in range(4):
                        if run['current_activity_id'] == return_id:
                            returned = True
                            break
                        activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                        assert activity['mode'] in ('learn', 'practice')
                        remediation.append(activity['mode'])
                        run = await finish(run)
                        assert run['independent_passed'] == 0 and run['completion_policy'] == frozen
                    assert returned
                    if diagnosis['result']['next_action'] == 'practice_with_help':
                        assert 'practice' in remediation
                assert run['completion_policy'] == frozen and await call('GET', '/learning/runs/' + run['id']) == run
                run = await post('/learning/runs/' + run['id'] + '/commands', run, action='end')
                final = await audit(scenario + '-final')
                assert len(final['learning_agent_calls']) == calls
                reports.append(dict(scenario=scenario, diagnosis_status=diagnosis['status'], result=diagnosis['result'],
                                    returned=returned, remediation=remediation, ended=run['status'], agent_budget=run['agent_budget']))
                save(root / 'summary.json', reports)
                print(json.dumps(dict(scenario=scenario, diagnosis_status=diagnosis['status'],
                                     next_action=(diagnosis['result'] or {}).get('next_action')), ensure_ascii=False), flush=True)
            await audit('final')
    finally:
        if 'student_id' in state:
            async with async_session() as db:
                student = await db.get(Student, state['student_id'])
                assert student and student.stu_email == state['email'] and student.stu_email.startswith('codex-diagnosis-closeout-')
            try:
                try:
                    await audit('pre-cleanup')
                finally:
                    await cleanup([state['student_id']])
            finally:
                await verify_cleanup(root, state, before)
        await engine.dispose()


async def verify_cleanup(root, state, before):
    async with async_session() as db:
        remaining = {}
        for table in Base.metadata.sorted_tables:
            column = table.c.get('stu_id') if 'stu_id' in table.c else table.c.get('owner_id')
            if column is not None:
                count = await db.scalar(select(func.count()).select_from(table).where(column == state['student_id']))
                if count:
                    remaining[table.name] = count
    after = await protected()
    result = dict(remaining=remaining, protected_unchanged=before == after, protected_after=after)
    save(root / 'cleanup.json', result)
    assert not remaining and before == after
    state['cleaned'] = True
    save(root / 'state.json', state)


async def finalize_cleaned(args):
    """只读核对已经删除的本轮账号；绝不恢复账号、HTTP或模型请求。"""
    root = args.evidence.resolve()
    state = json.loads((root / 'state.json').read_text(encoding='utf-8'))
    output = root / 'offline-reconciliation.json'
    assert not output.exists() and not state['cleaned'] and state['limit'] == 6
    assert state['email'].startswith('codex-diagnosis-closeout-') and state['email'].endswith('@example.invalid')
    assert all(a['status'] == 'returned' for a in state['attempts']) and sum(a['slots'] for a in state['attempts']) <= 6
    async with async_session() as db:
        assert await db.get(Student, state['student_id']) is None, '账号尚在，不允许此只读收尾入口'
    audit = json.loads((root / 'pre-cleanup-audit.json').read_text(encoding='utf-8'))
    check_ledger(audit)
    calls = audit['learning_agent_calls']
    known = sum(c['usage']['usage']['model_requests'] for c in calls)
    assert known == len(calls) <= sum(a['slots'] for a in state['attempts'])
    assert len(audit['learning_runs']) == len(state['tasks']) == 2
    assert {r['id'] for r in audit['learning_runs']} == set(state['tasks'].values())
    diagnoses = audit['learning_diagnoses']
    assert len(diagnoses) == 2 and all(d['status'] == 'completed' for d in diagnoses)
    for diagnosis in diagnoses:
        if diagnosis['run_id'] == state['tasks']['correct']:
            assert diagnosis['result']['status'] == 'insufficient_evidence'
            assert diagnosis['result']['next_action'] == 'collect_evidence' and not diagnosis['result']['hypotheses']
    before = json.loads((root / 'protected-before.json').read_text(encoding='utf-8'))
    save(root / 'state-before-finalization.json', state)
    await verify_cleanup(root, state, before)
    save(output, dict(real_model_requests=known, exercise_records=audit['exercise_records'],
        synced_attempts=audit['answered_count'], diagnoses=[dict(run_id=d['run_id'], result=d['result']) for d in diagnoses],
        known_tool_interruption='第二任务诊断成功/重放后，旧工具把每题记录行数误当提交次数；未执行第二任务正常结束命令，finally已准确删除合成账号。',
        additional_model_requests=0, protected_unchanged=True, cleaned=True))
    await engine.dispose()
    print('只读收尾通过：原5次调用、3题4次提交、两份诊断；准确账号已不存在，共享资源和业务历史不变')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--finalize-cleaned', action='store_true', help='仅核对已删除账号的既有完整证据，零HTTP/零模型')
    args = parser.parse_args()
    asyncio.run(finalize_cleaned(args) if args.finalize_cleaned else main(args))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
