"""显式双专题真实受阻外环验收；只使用本次临时账号，默认清理。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func
from smoke_learning_run import PASSWORD, command, solve, cleanup, async_session, engine
from app.models import ExerciseRecord
from app.models.learning_run import (LearningAgentCall, LearningAgentDecision, LearningDiagnosis,
    LearningTutoring, LearningAttempt, LearningResource)

ROOT = Path('G:/数媒/_dbbackup')


async def main(keep=False, only=None, dismiss=False):
    ids, states, reports = [], [], []
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, path, headers=None, body=None):
                result = await client.request(method, path, headers=headers, json=body)
                assert result.status_code == 200, f'{method} {path}: HTTP {result.status_code}'
                return result.json()
            for scope, goal, checks in (('binary_tree.inorder', '独立完成中序遍历', 2), ('stack.lifo', '独立推演栈的入栈出栈顺序', 3)):
                if only and scope != only:
                    continue
                suffix = uuid4().hex[:12]
                email = 'codex-cycle-' + suffix + '@example.invalid'
                account = await call('POST', '/auth/register/student', body=dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
                student = account['stu_id']
                ids.append(student)
                login = await call('POST', '/auth/login', body=dict(email=email, password=PASSWORD))
                headers = {'Authorization': 'Bearer ' + login['access_token']}
                run = await call('POST', '/learning/runs', headers, dict(request_id=str(uuid4()), course_id=1,
                    goal=goal, scope=scope, scope_confirmed=True, minutes=120))
                ROOT.joinpath('agent-cycle-last-created.json').write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding='utf-8')
                assert run['status'] == 'awaiting_confirmation', dict(status=run['status'], gaps=run['gaps'])
                run = await call('POST', f"/learning/runs/{run['id']}/commands", headers,
                    command(run, action='confirm', decision_id=run['proposal']['decision_id']))
                async def tutor(run, path, kind, question):
                    result = await call('POST', path, headers, command(run, request_kind=kind, student_question=question))
                    return result['run']
                entered = await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", headers, command(run))
                run = entered['run']
                activity = run['current_activity_id']
                for question in ('请只结合当前资料说明规则和一个检查步骤。', '我容易混淆操作顺序，请换一种说法解释当前资料，不讨论未进入的题目。'):
                    run = await tutor(run, f'/learning/activities/{activity}/tutor', 'explanation', question)
                run = await call('POST', f'/learning/activities/{activity}/acknowledge', headers, command(run))
                wrong_ids = []
                # 栈的来源练习没有版本化变式标识，不能充当自动触发证据；
                # 继续提交两道不同的独立验证变式，保持生产触发规则不放宽。
                for index in range(3 if scope == 'stack.lifo' else 2):
                    entered = await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", headers, command(run))
                    run = entered['run']
                    activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                    attempt = activity['attempt']['id']
                    if index == 0 or scope == 'stack.lifo' and index == 1:
                        run = await tutor(run, f'/learning/attempts/{attempt}/tutor', 'hint', '请给一个关注方向，不报选项和完整操作结果。')
                    answer = next(c for c in 'ABCD' if c != solve(entered['content']))
                    run = (await call('POST', f'/learning/attempts/{attempt}/submit', headers, command(run, answer=answer)))['run']
                    wrong_ids.append(attempt)
                    # 第一次错答讲解早于自动调度；第二次讲解在外环完成后请求，避免制造stale。
                    if index == 0:
                        run = await tutor(run, f'/learning/attempts/{attempt}/tutor', 'explanation', '请逐步核对本次作答，不推测我的思路。')
                ROOT.joinpath('agent-cycle-last-trigger.json').write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding='utf-8')
                assert len(run['decisions']) == 1
                decision_id = run['decisions'][0]['id']
                for _ in range(240):
                    run = await call('GET', f"/learning/runs/{run['id']}", headers)
                    decision = next(d for d in run['decisions'] if d['id'] == decision_id)
                    if decision['status'] not in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'):
                        break
                    await asyncio.sleep(.5)
                assert decision['status'] in ('awaiting_confirmation', 'completed'), decision
                if decision['status'] == 'awaiting_confirmation':
                    before = run['current_activity_id']
                    body = command(run, proposal_id=decision['proposal']['proposal_id'])
                    action = 'dismiss' if dismiss else 'confirm'
                    first, replay = await asyncio.gather(*[call('POST', f"/learning/runs/{run['id']}/adjustments/{decision_id}/{action}", headers, body) for _ in range(2)])
                    assert first['version'] == replay['version']
                    assert (first['current_activity_id'] == before) == dismiss
                    run = first
                run = await tutor(run, f'/learning/attempts/{wrong_ids[-1]}/tutor', 'explanation', '请按题目实际步骤解释这次错答，并说明需要核对的地方。')
                correct_explained = False
                while run['status'] == 'active':
                    entered = await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", headers, command(run))
                    run = entered['run']
                    if not entered.get('content'):
                        continue
                    activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                    if activity['mode'] == 'learn':
                        run = await call('POST', f"/learning/activities/{activity['id']}/acknowledge", headers, command(run))
                    else:
                        attempt = activity['attempt']['id']
                        run = (await call('POST', f'/learning/attempts/{attempt}/submit', headers, command(run, answer=solve(entered['content']))))['run']
                        if not correct_explained:
                            run = await tutor(run, f'/learning/attempts/{attempt}/tutor', 'explanation', '请解释这一次正确作答的具体过程，不判断我已理解或掌握。')
                            correct_explained = True
                assert run['status'] == 'completed' and run['independent_passed'] == checks
                async with async_session() as db:
                    records = {}
                    for name, model in (('calls', LearningAgentCall), ('decisions', LearningAgentDecision),
                        ('diagnoses', LearningDiagnosis), ('tutorings', LearningTutoring)):
                        rows = (await db.execute(select(model).where(model.stu_id == student))).scalars().all()
                        records[name] = [{c.name: (getattr(r, c.name).isoformat() if c.name.endswith('_at') and getattr(r, c.name) else getattr(r, c.name)) for c in model.__table__.columns} for r in rows]
                    attempts = (await db.execute(select(LearningAttempt).where(LearningAttempt.stu_id == student))).scalars().all()
                    ledger = await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == student))
                    assert ledger == len(attempts) and all(a.status == 'synced' for a in attempts)
                    assert await db.scalar(select(func.count()).select_from(LearningResource)) == 25
                    assert len(records['calls']) <= 12 and len(records['tutorings']) == (7 if scope == 'stack.lifo' else 6)
                reports.append(dict(scope=scope, student_id=student, independent_passed=checks, ledger_records=ledger, records=records))
                ROOT.joinpath('agent-cycle-real-records.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
                ROOT.joinpath('agent-cycle-' + scope.replace('.', '-') + '-records.json').write_text(json.dumps(reports[-1], ensure_ascii=False, indent=2), encoding='utf-8')
                states.append(dict(student_id=student, email=email, run_id=run['id'], scope=scope))
                if keep:
                    state_path = ROOT / 'agent-cycle-ui-state.json'
                    previous = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else []
                    state_path.write_text(json.dumps(previous + [states[-1]], ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(dict(scope=scope, status=run['status'], independent_passed=checks,
                    calls=len(records['calls']), decision_status=decision['status'], tutoring_records=len(records['tutorings'])), ensure_ascii=False))
    finally:
        retained = {s['student_id'] for s in states} if keep else set()
        remove = [student for student in ids if student not in retained]
        if remove:
            await cleanup(remove)
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--keep-for-ui', action='store_true')
    parser.add_argument('--topic', choices=['binary_tree.inorder', 'stack.lifo'])
    parser.add_argument('--dismiss', action='store_true', help='模型有补丁时验证拒绝并保留原安排')
    args = parser.parse_args()
    asyncio.run(main(args.keep_for_ui, args.topic, args.dismiss))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
