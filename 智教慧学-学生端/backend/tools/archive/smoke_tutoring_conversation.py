"""显式双专题真实追问验收，最多两个任务/八次请求，按准确临时ID清理。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func, text
from smoke_learning_run import PASSWORD, command, cleanup, async_session, engine
from app.models import ExerciseRecord
from app.models.learning_run import LearningAgentCall, LearningRun, LearningTutoring, LearningResource


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


async def main(root, keep, clean):
    root.mkdir(parents=True, exist_ok=True)
    state_path = root / 'state.json'
    if clean:
        state = json.loads(state_path.read_text(encoding='utf-8'))
        if state.get('cleaned'):
            raise ValueError('此账号已清理，不重建或重复使用')
        await cleanup([state['student_id']])
        state['cleaned'] = True
        save(state_path, state)
        await engine.dispose()
        return
    if state_path.exists() or (root / 'attempts.json').exists():
        raise ValueError('此证据目录已有尝试，不重复创建任务或重置额度')
    state, attempts, student, passed = dict(runs=[], cleaned=False), [], None, False
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, path, body=None, model=False):
                if model:
                    if len(attempts) >= 8:
                        raise ValueError('本轮真实请求预算已用完')
                    attempts.append(dict(number=len(attempts)+1, path=path, request_id=body['request_id']))
                    save(root / 'attempts.json', attempts)
                response = await client.request(method, path, json=body)
                assert response.status_code == 200, f'{path}: HTTP {response.status_code}'
                result = response.json()
                if model:
                    save(root / f"call-{len(attempts)}.json", result)
                return result
            suffix = uuid4().hex[:12]
            email = 'codex-stagec-' + suffix + '@example.invalid'
            account = await call('POST', '/auth/register/student', dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
            student = account['stu_id']
            state.update(student_id=student, email=email)
            save(state_path, state)
            login = await call('POST', '/auth/login', dict(email=email, password=PASSWORD))
            client.headers['Authorization'] = 'Bearer ' + login['access_token']
            for scope, goal, first, follow in (
                ('binary_tree.inorder', '独立完成二叉树中序遍历', '请解释空子树返回后，为什么还要处理父节点和右子树？', '承接上一条解释：这里的返回只结束哪一次调用？'),
                ('stack.lifo', '独立推演栈的入栈出栈顺序', '请解释为什么要逐步更新栈顶状态。', '承接上一条解释：出栈以后，下一步应该先核对哪个状态？')):
                run = await call('POST', '/learning/runs', dict(request_id=str(uuid4()), course_id=1, goal=goal, scope=scope, scope_confirmed=True, minutes=40), model=True)
                assert run['status'] == 'awaiting_confirmation', run['status']
                assert (run['agent_budget']['limit'], run['tutoring_budget']['limit'], run['tutoring_budget']['activity_limit']) == (24, 16, 6)
                state['runs'].append(dict(id=run['id'], scope=scope))
                save(state_path, state)
                run = await call('POST', f"/learning/runs/{run['id']}/commands", command(run, action='confirm', decision_id=run['proposal']['decision_id']))
                run = (await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", command(run)))['run']
                path = f"/learning/activities/{run['current_activity_id']}/tutor"
                run = (await call('POST', path, command(run, request_kind='explanation', student_question=first), model=True))['run']
                assert run['tutorings'][-1]['status'] == 'completed', run['tutorings'][-1]
                parent = run['tutorings'][-1]['id']
                body = command(run, request_kind='explanation', student_question=follow, reply_to_id=parent)
                run = (await call('POST', path, body, model=True))['run']
                assert run['tutorings'][-1]['status'] == 'completed', run['tutorings'][-1]
                assert run['tutorings'][-1]['reply_to_id'] == parent
                assert (await call('POST', path, body))['run'] == run
                assert await call('GET', '/learning/runs/' + run['id']) == run
                save(root / (scope + '.json'), run)
                print(scope + '：两轮真实辅导、同命令重放与只读刷新通过', flush=True)
            async with async_session() as db:
                rows = (await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id == student))).scalars().all()
                assert len(rows) == 4 and all(r.status == 'completed' for r in rows)
                for row in rows:
                    if row.model_input.get('reply_to_id'):
                        assert len(row.model_input['model_input']['conversation']) == 1
                audit = dict(student_id=student, calls=await db.scalar(select(func.count()).select_from(LearningAgentCall).where(LearningAgentCall.stu_id == student)),
                    exercise_records=await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == student)),
                    resources=await db.scalar(select(func.count()).select_from(LearningResource)), head=await db.scalar(text('SELECT version_num FROM alembic_version')))
                assert (audit['calls'], audit['exercise_records'], audit['resources'], audit['head']) == (6, 0, 25, '037')
                save(root / 'audit.json', audit)
            passed = True
    finally:
        if student is not None and not (passed and keep):
            await cleanup([student])
            state['cleaned'] = True
            save(state_path, state)
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--keep-for-ui', action='store_true')
    parser.add_argument('--cleanup', action='store_true')
    args = parser.parse_args()
    asyncio.run(main(args.evidence, args.keep_for_ui, args.cleanup))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
