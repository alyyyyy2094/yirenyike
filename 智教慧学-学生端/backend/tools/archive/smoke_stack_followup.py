"""显式分步试测：两任务上限，辅导八次/规划六次跨进程保存，未知发送不重试。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func, text
from smoke_learning_run import PASSWORD, command, cleanup, async_session, engine, Base, Student, ExerciseRecord, StudentKnowledgeMastery, solve
from app.models.learning_run import LearningTutoring, LearningResource, LearningAgentCall, LearningRun


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


async def audit(root, state):
    async with async_session() as db:
        rows = (await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id == state['student_id'])
            .order_by(LearningTutoring.started_at))).scalars().all()
        value = dict(student_id=state['student_id'], attempts=len(state['attempts']),
            runs=[dict(id=r.id, status=r.status, call_record=r.call_record) for r in
                (await db.execute(select(LearningRun).where(LearningRun.stu_id == state['student_id']))).scalars().all()],
            tutorings=[dict(id=r.id, status=r.status, error_code=r.error_code, model_reserved=r.model_reserved,
                call_record=r.call_record, reply_to_id=(r.model_input or {}).get('reply_to_id'),
                conversation_length=len((r.model_input or {}).get('model_input', {}).get('conversation', []))) for r in rows],
            calls=await db.scalar(select(func.count()).select_from(LearningAgentCall).where(LearningAgentCall.stu_id == state['student_id'])),
            exercise_records=await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == state['student_id'])),
            mastery_answered=sum((await db.execute(select(StudentKnowledgeMastery.answered_count).where(
                StudentKnowledgeMastery.stu_id == state['student_id']))).scalars().all()),
            resources=await db.scalar(select(func.count()).select_from(LearningResource)),
            head=await db.scalar(text('SELECT version_num FROM alembic_version')))
        save(root / 'audit.json', value)
        return value


async def main(args):
    root = args.evidence.resolve()
    root.mkdir(parents=True, exist_ok=True)
    path = root / 'state.json'
    if args.action == 'start':
        if path.exists() or any(root.iterdir()):
            raise ValueError('证据目录已有记录，不重建旧账号或重置尝试')
        state = dict(runs={}, attempts=[], cleaned=False, profile=args.profile or 'stack')
    else:
        state = json.loads(path.read_text(encoding='utf-8'))
        if state['cleaned']:
            raise ValueError('本轮账号已清理，不重建或复用')
        async with async_session() as db:
            student = await db.get(Student, state['student_id'])
            prefix = 'codex-planning-audit-' if state.get('profile') == 'planning' else 'codex-stack-audit-'
            assert student and student.stu_email == state['email'] and student.stu_email.startswith(prefix) and student.stu_name.startswith('Codex首链验收-')
        if args.profile is not None and args.profile != state.get('profile', 'stack'):
            raise ValueError('不能改变已建试测的累计预算类型')
    try:
        if args.action == 'cleanup':
            await audit(root, state)
            await cleanup([state['student_id']])
            state['cleaned'] = True
            save(path, state)
            async with async_session() as db:
                remaining = {}
                for table in Base.metadata.sorted_tables:
                    column = table.c.get('stu_id') if 'stu_id' in table.c else table.c.get('owner_id')
                    if column is not None:
                        count = await db.scalar(select(func.count()).select_from(table).where(column == state['student_id']))
                        if count:
                            remaining[table.name] = count
                save(root / 'cleanup.json', dict(remaining=remaining,
                    resources=await db.scalar(select(func.count()).select_from(LearningResource)),
                    head=await db.scalar(text('SELECT version_num FROM alembic_version'))))
                assert not remaining
            return
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, target, body=None, model=False):
                if model:
                    limit = 6 if state.get('profile') == 'planning' else 8
                    if len(state['attempts']) >= limit or any(a['status'] == 'sending' for a in state['attempts']):
                        raise ValueError('已达到累计预算或存在发送未知，只能读取/清理')
                    entry = dict(number=len(state['attempts']) + 1, path=target, body=body, status='sending')
                    state['attempts'].append(entry)
                    save(path, state)
                response = await client.request(method, target, json=body)
                if model:
                    save(root / f"call-{entry['number']}.json", dict(http_status=response.status_code, response=response.json()))
                    if response.status_code == 200:
                        entry['status'] = 'returned'
                        save(path, state)
                assert response.status_code == 200, f'{target}: HTTP {response.status_code}'
                return response.json()
            if args.action == 'start':
                suffix = uuid4().hex[:12]
                prefix = 'codex-planning-audit-' if state['profile'] == 'planning' else 'codex-stack-audit-'
                email = prefix + suffix + '@example.invalid'
                student = await call('POST', '/auth/register/student', dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
                state.update(student_id=student['stu_id'], email=email)
                save(path, state)
                print('本轮临时学生已建立，尚未调用模型')
                return
            login = await call('POST', '/auth/login', dict(email=state['email'], password=PASSWORD))
            client.headers['Authorization'] = 'Bearer ' + login['access_token']
            if args.action in ('prepare', 'replan'):
                if args.action == 'replan':
                    run = await call('GET', '/learning/runs/' + state['runs'][args.scope])
                    assert run['status'] == 'blocked' and not run['activities'], '只显式重规划尚未开始活动的失败任务'
                    target = f"/learning/runs/{run['id']}/commands"
                    body = command(run, action='replan')
                else:
                    if args.scope in state['runs'] or len(state['runs']) >= 2:
                        raise ValueError('本专题已有任务或已建两个，不另建重复抽样')
                    goal = '独立推演栈的入栈出栈顺序' if args.scope == 'stack.lifo' else '独立完成二叉树中序遍历'
                    target = '/learning/runs'
                    body = dict(request_id=str(uuid4()), course_id=1, goal=goal, scope=args.scope, scope_confirmed=True, minutes=40)
                run = await call('POST', target, body, model=True)
                state['runs'][args.scope] = run['id']
                save(path, state)
                save(root / (args.scope + '.json'), run)
                assert await call('POST', target, body) == run
                assert await call('GET', '/learning/runs/' + run['id']) == run
                assert run['status'] == 'awaiting_confirmation', run['gaps']
                run = await call('POST', f"/learning/runs/{run['id']}/commands", command(run, action='confirm', decision_id=run['proposal']['decision_id']))
                run = (await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", command(run)))['run']
                save(root / (args.scope + '.json'), run)
            elif args.action == 'execute':
                before = await audit(root, state)
                run = await call('GET', '/learning/runs/' + state['runs'][args.scope])
                assert run['status'] == 'active'
                while run['status'] == 'active':
                    activity_id = run['current_activity_id']
                    entered = await call('POST', f'/learning/activities/{activity_id}/enter', command(run))
                    run = entered['run']
                    activity = next(a for a in run['activities'] if a['id'] == activity_id)
                    if activity['mode'] == 'learn':
                        run = await call('POST', f'/learning/activities/{activity_id}/acknowledge', command(run))
                    else:
                        attempt = activity['attempt']['id']
                        body = command(run, answer=solve(entered['content']))
                        target = f'/learning/attempts/{attempt}/submit'
                        result = await call('POST', target, body)
                        assert (await call('POST', target, body))['receipt'] == result['receipt']
                        assert result['receipt']['correct'] and result['receipt']['status'] == 'synced'
                        assert all(v == 'success' for v in result['receipt']['effects'].values())
                        run = result['run']
                assert run['status'] == 'completed' and run['independent_passed'] == run['completion_policy']['required_distinct_new_variants']
                assert await call('GET', '/learning/runs/' + run['id']) == run
                save(root / (args.scope + '.json'), run)
                after = await audit(root, state)
                assert after['calls'] == before['calls'], '程序执行不能新增模型请求'
                print('受控资源执行、提交重放、账本同步及独立验证通过；模拟正确作答不代表真实学生掌握')
            elif args.action in ('ask', 'read'):
                run = await call('GET', '/learning/runs/' + state['runs'][args.scope])
                if args.action == 'ask':
                    if not args.question:
                        raise ValueError('新请求必须显式提供疑问')
                    target = f"/learning/activities/{run['current_activity_id']}/tutor"
                    extra = {}
                    if args.followup:
                        parents = [r for r in run['tutorings'] if r['status'] == 'completed' and r['activity_id'] == run['current_activity_id']]
                        assert parents, '尚无已保存父回答，不自动改成独立提问'
                        extra['reply_to_id'] = parents[-1]['id']
                    body = command(run, request_kind='explanation', student_question=args.question, **extra)
                    run = (await call('POST', target, body, model=True))['run']
                    assert (await call('POST', target, body))['run'] == run
                    assert await call('GET', '/learning/runs/' + run['id']) == run
                    print('本次结果：' + run['tutorings'][-1]['status'] + '；同命令及刷新一致，未新增调用')
                save(root / (args.scope + '.json'), run)
            value = await audit(root, state)
            print(json.dumps(dict(attempts=value['attempts'], calls=value['calls'], failures=[r['call_record'].get('validation_failure')
                for r in value['tutorings'] if r['call_record'] and r['status'] == 'failed']), ensure_ascii=False))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'prepare', 'replan', 'execute', 'ask', 'read', 'cleanup'])
    parser.add_argument('--profile', choices=['stack', 'planning'])
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--scope', choices=['stack.lifo', 'binary_tree.inorder'], default='stack.lifo')
    parser.add_argument('--question')
    parser.add_argument('--followup', action='store_true')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
