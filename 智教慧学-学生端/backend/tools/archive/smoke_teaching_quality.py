"""两专题教学抽检：两个任务/12次可能调用，自动角色提前占槽，失败不重试。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func, text
from smoke_learning_run import PASSWORD, command, solve, cleanup, async_session, engine, Base, Student, ExerciseRecord, StudentKnowledgeMastery
from app.models.learning_run import LearningRun, LearningTutoring, LearningDiagnosis, LearningAgentDecision, LearningAgentCall, LearningResource


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


async def run(args):
    root = args.evidence.resolve()
    if root.exists():
        raise ValueError('使用新证据目录，不覆盖旧账号、尝试或失败')
    root.mkdir(parents=True)
    state = dict(runs={}, attempts=[], cleaned=False, limit=12)
    state_path = root / 'state.json'
    save(state_path, state)
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            def reserve(label, slots, body):
                if sum(a['slots'] for a in state['attempts']) + slots > 12 or any(a['status'] == 'sending' for a in state['attempts']):
                    raise ValueError('累计预算已满或发送未知，不新增调用')
                entry = dict(number=len(state['attempts']) + 1, label=label, slots=slots, body=body,
                             status='automatic_reserved' if slots == 2 else 'sending')
                state['attempts'].append(entry)
                save(state_path, state)
                return entry

            async def call(method, path, body=None, model_label=None):
                entry = reserve(model_label, 1, body) if model_label else None
                response = await client.request(method, path, json=body)
                if entry:
                    save(root / f"call-{entry['number']}.json", dict(path=path, http_status=response.status_code, response=response.json()))
                    entry['status'] = 'returned'
                    save(state_path, state)
                assert response.status_code == 200, (path, response.status_code)
                return response.json()

            async def audit(label):
                async with async_session() as db:
                    result = {}
                    for name, model in (('runs', LearningRun), ('tutorings', LearningTutoring), ('diagnoses', LearningDiagnosis),
                                        ('decisions', LearningAgentDecision), ('calls', LearningAgentCall)):
                        rows = (await db.execute(select(model).where(model.stu_id == state['student_id']))).scalars().all()
                        result[name] = [{c.name:getattr(row, c.name) for c in model.__table__.columns} for row in rows]
                    result['exercise_records'] = await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == state['student_id']))
                    result['answered_count'] = sum((await db.execute(select(StudentKnowledgeMastery.answered_count).where(
                        StudentKnowledgeMastery.stu_id == state['student_id']))).scalars().all())
                    result['resources'] = await db.scalar(select(func.count()).select_from(LearningResource))
                    result['head'] = await db.scalar(text('SELECT version_num FROM alembic_version'))
                save(root / (label + '-audit.json'), result)
                assert len(result['calls']) <= sum(a['slots'] for a in state['attempts']) <= 12
                assert result['resources'] == 25 and result['head'] == '037'
                assert result['exercise_records'] == result['answered_count'], '答题账本与掌握度累计不一致'
                return result

            async def tutor(run, target, kind, label, question):
                body = command(run, request_kind=kind, student_question=question)
                result = await call('POST', target, body, label)
                assert (await call('POST', target, body))['run'] == result['run']
                await audit(label)
                print(json.dumps(dict(step=label, tutoring_status=result['run']['tutorings'][-1]['status']), ensure_ascii=False), flush=True)
                return result['run']

            async def enter(run):
                return await call('POST', '/learning/activities/' + run['current_activity_id'] + '/enter', command(run))

            async def submit(run, attempt, answer):
                path, body = '/learning/attempts/' + attempt + '/submit', command(run, answer=answer)
                result = await call('POST', path, body)
                assert (await call('POST', path, body))['receipt'] == result['receipt']
                assert result['receipt']['status'] == 'synced' and all(v == 'success' for v in result['receipt']['effects'].values())
                return result['run']

            async def finish_activity(run):
                entered = await enter(run)
                run = entered['run']
                if not entered.get('content'):
                    return run
                activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                if activity['mode'] == 'learn':
                    return await call('POST', '/learning/activities/' + activity['id'] + '/acknowledge', command(run))
                return await submit(run, activity['attempt']['id'], solve(entered['content']))

            suffix = uuid4().hex[:12]
            email = 'codex-teaching-audit-' + suffix + '@example.invalid'
            student = await call('POST', '/auth/register/student', dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
            state.update(student_id=student['stu_id'], email=email)
            save(state_path, state)
            login = await call('POST', '/auth/login', dict(email=email, password=PASSWORD))
            client.headers['Authorization'] = 'Bearer ' + login['access_token']
            reports = []
            for scope, checks in (('binary_tree.inorder', 2), ('stack.lifo', 3)):
                prefix = scope.replace('.', '-')
                body = dict(request_id=str(uuid4()), course_id=1, goal='独立完成中序遍历' if checks == 2 else '独立推演栈的入栈出栈顺序',
                            scope=scope, scope_confirmed=True, minutes=120)
                task = await call('POST', '/learning/runs', body, prefix + '-planning')
                state['runs'][scope] = task['id']
                save(state_path, state)
                assert await call('POST', '/learning/runs', body) == task
                if task['status'] != 'awaiting_confirmation':
                    reports.append(dict(scope=scope, status=task['status'], gaps=task['gaps']))
                    save(root / 'summary.json', reports)
                    continue  # 原失败归档，不新增同专题任务或自动重试。
                frozen = task['completion_policy']
                task = await call('POST', '/learning/runs/' + task['id'] + '/commands',
                    command(task, action='confirm', decision_id=task['proposal']['decision_id']))
                task = (await enter(task))['run']
                task = await tutor(task, '/learning/activities/' + task['current_activity_id'] + '/tutor', 'explanation',
                    prefix + '-material', '请依据当前资料解释规则和容易混淆的步骤，不讨论未进入的验证题，也不要判断我已经掌握。')
                task = await call('POST', '/learning/activities/' + task['current_activity_id'] + '/acknowledge', command(task))
                trigger = 2 if checks == 2 else 3
                for index in range(trigger):
                    entered = await enter(task)
                    task = entered['run']
                    activity = next(a for a in task['activities'] if a['id'] == task['current_activity_id'])
                    attempt = activity['attempt']['id']
                    if index == (0 if checks == 2 else 1):
                        task = await tutor(task, '/learning/attempts/' + attempt + '/tutor', 'hint', prefix + '-hint',
                            '请只给一个检查方向，不报选项、正确答案或完整操作结果。')
                    automatic = reserve(prefix + '-automatic', 2, dict(run_id=task['id'])) if index == trigger - 1 else None
                    wrong = next(c for c in 'ABCD' if c != solve(entered['content']))
                    task = await submit(task, attempt, wrong)
                    if index == 0:
                        task = await tutor(task, '/learning/attempts/' + attempt + '/tutor', 'explanation', prefix + '-answer',
                            '请核对本次选择与参考解法，逐步解释具体差异；不要推测我的真实思路，也不要把本次结果说成长期掌握程度。')
                assert len(task['decisions']) == 1
                decision_id = task['decisions'][0]['id']
                for _ in range(140):
                    task = await call('GET', '/learning/runs/' + task['id'])
                    decision = next(d for d in task['decisions'] if d['id'] == decision_id)
                    if decision['status'] not in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'):
                        break
                    await asyncio.sleep(.5)
                assert decision['status'] not in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'), '自动委托尚未确定，只归档并停止本轮'
                automatic['status'] = 'returned'
                save(state_path, state)
                snapshot = await audit(prefix + '-decision')
                calls_before = len(snapshot['calls'])
                before = task['current_activity_id']
                applied, returned, remediation = False, False, []
                if decision['status'] == 'awaiting_confirmation':
                    assert before == decision['return_activity_id']
                    body = command(task, proposal_id=decision['proposal']['proposal_id'])
                    path = '/learning/runs/' + task['id'] + '/adjustments/' + decision_id + '/confirm'
                    task = await call('POST', path, body)
                    assert await call('POST', path, body) == task
                    applied = True
                    for _ in range(5):
                        if task['current_activity_id'] == before:
                            returned = True
                            break
                        activity = next(a for a in task['activities'] if a['id'] == task['current_activity_id'])
                        remediation.append(activity['mode'])
                        assert activity['mode'] in ('learn', 'practice') and task['independent_passed'] == 0
                        task = await finish_activity(task)
                    assert returned and task['completion_policy'] == frozen and task['independent_passed'] == 0
                save(root / (prefix + '-return.json'), dict(run=task, applied=applied, returned=returned, remediation=remediation))
                for _ in range(18):
                    if task['status'] != 'active':
                        break
                    task = await finish_activity(task)
                assert task['status'] == 'completed' and task['independent_passed'] == checks
                assert task['completion_policy'] == frozen
                assert await call('GET', '/learning/runs/' + task['id']) == task
                final = await audit(prefix + '-final')
                assert len(final['calls']) == calls_before, '受控执行不得额外触发模型'
                diagnoses = [d for d in task['diagnoses'] if d['status'] == 'completed']
                report = dict(scope=scope, status=task['status'], independent_passed=task['independent_passed'],
                    required_checks=checks, diagnosis_actions=[d['result']['next_action'] for d in diagnoses],
                    decision_status=decision['status'], applied=applied, returned=returned, remediation=remediation)
                reports.append(report)
                save(root / 'summary.json', reports)
                print(json.dumps(report, ensure_ascii=False), flush=True)
            await audit('final')
    finally:
        if 'student_id' in state:
            async with async_session() as db:
                student = await db.get(Student, state['student_id'])
                assert student and student.stu_email == state['email'] and student.stu_email.startswith('codex-teaching-audit-')
            try:
                await audit('pre-cleanup')
            finally:
                await cleanup([state['student_id']])
            async with async_session() as db:
                remaining = {}
                for table in Base.metadata.sorted_tables:
                    column = table.c.get('stu_id') if 'stu_id' in table.c else table.c.get('owner_id')
                    if column is not None:
                        count = await db.scalar(select(func.count()).select_from(table).where(column == state['student_id']))
                        if count:
                            remaining[table.name] = count
                result = dict(remaining=remaining, resources=await db.scalar(select(func.count()).select_from(LearningResource)),
                              head=await db.scalar(text('SELECT version_num FROM alembic_version')))
            save(root / 'cleanup.json', result)
            state['cleaned'] = True
            save(state_path, state)
            assert not remaining and result['resources'] == 25 and result['head'] == '037'
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    asyncio.run(run(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
