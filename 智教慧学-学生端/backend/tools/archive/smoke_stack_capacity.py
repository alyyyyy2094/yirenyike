"""单账号有限复验：旧/新资料五次，或单份新版资料三次；未知不重发。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func, text
from smoke_learning_run import PASSWORD, command, cleanup, async_session, engine, Base, Student, ExerciseRecord, StudentKnowledgeMastery
from app.models.learning_run import LearningRun, LearningTutoring, LearningAgentCall, LearningResource, LearningActivity

PROFILES = {'capacity': (5, ('before', 'after', 'resume-before')), 'snapshot': (3, ('verify',))}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


async def main(args):
    root = args.evidence.resolve()
    path = root / 'state.json'
    if args.action == 'start':
        if root.exists():
            raise ValueError('只使用新目录，不重置旧账号或累计次数')
        root.mkdir(parents=True)
        profile = args.profile or 'capacity'
        state = dict(runs={}, attempts=[], stages=[], cleaned=False, profile=profile, limit=PROFILES[profile][0])
        save(path, state)
    else:
        state = json.loads(path.read_text(encoding='utf-8'))
        if state['cleaned']:
            raise ValueError('已清理，不重建或复用')
        async with async_session() as db:
            student = await db.get(Student, state['student_id'])
            assert student and student.stu_email == state['email'] and student.stu_email.startswith('codex-capacity-audit-')

    profile = state.get('profile', 'capacity')
    limit, actions = PROFILES[profile]
    if (args.profile is not None and args.profile != profile) or state.get('limit', 5) != limit:
        raise ValueError('不能改变已冻结的复验类型或累计预算')
    if args.action not in ('start', 'read', 'cleanup') and args.action not in actions:
        raise ValueError('当前复验类型不允许此阶段，不增加任务或更换样本')

    async def audit(label):
        async with async_session() as db:
            result = {}
            for name, model in (('runs', LearningRun), ('tutorings', LearningTutoring), ('calls', LearningAgentCall)):
                rows = (await db.execute(select(model).where(model.stu_id == state['student_id']))).scalars().all()
                result[name] = [{c.name:getattr(row, c.name) for c in model.__table__.columns} for row in rows]
            result['exercise_records'] = await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == state['student_id']))
            result['mastery_records'] = await db.scalar(select(func.count()).select_from(StudentKnowledgeMastery).where(StudentKnowledgeMastery.stu_id == state['student_id']))
            result['resources'] = await db.scalar(select(func.count()).select_from(LearningResource))
            result['head'] = await db.scalar(text('SELECT version_num FROM alembic_version'))
        save(root / (label + '-audit.json'), result)
        assert result['exercise_records'] == result['mastery_records'] == 0
        assert len(result['calls']) <= len(state['attempts']) <= limit and result['resources'] == 25 and result['head'] == '037'
        return result

    try:
        if args.action == 'cleanup':
            await audit('pre-cleanup')
            await cleanup([state['student_id']])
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
            state['cleaned'] = True
            save(path, state)
            return
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, target, body=None, label=None):
                if label:
                    if len(state['attempts']) >= limit or any(a['status'] == 'sending' for a in state['attempts']):
                        raise ValueError('累计预算已满或有未知发送，只读/清理')
                    entry = dict(number=len(state['attempts'])+1, label=label, body=body, status='sending')
                    state['attempts'].append(entry)
                    save(path, state)
                response = await client.request(method, target, json=body)
                if label:
                    save(root / f"call-{entry['number']}.json", dict(path=target, http_status=response.status_code, response=response.json()))
                    entry['status'] = 'returned'
                    save(path, state)
                assert response.status_code == 200, (target, response.status_code)
                return response.json()

            if args.action == 'start':
                suffix = uuid4().hex[:12]
                email = 'codex-capacity-audit-' + suffix + '@example.invalid'
                student = await call('POST', '/auth/register/student', dict(stu_name='Codex首链验收-' + suffix, stu_email=email, stu_pwd=PASSWORD))
                state.update(student_id=student['stu_id'], email=email)
                save(path, state)
                print(f'已建本轮合成账号；类型{profile}，累计预算{limit}次，尚未调用模型')
                return
            login = await call('POST', '/auth/login', dict(email=state['email'], password=PASSWORD))
            client.headers['Authorization'] = 'Bearer ' + login['access_token']
            if args.action == 'read':
                await audit('read')
                return
            resume = args.action == 'resume-before'
            stage = 'before' if resume else args.action
            if resume:
                # 仅恢复已知规划成功、辅导尚未发送的工具中断；未知发送绝不恢复。
                assert state['stages'] == ['before'] and 'before' in state['runs'] and not (root / 'before-run.json').exists()
                assert len(state['attempts']) == 1 and state['attempts'][0]['label'] == 'before-planning' and state['attempts'][0]['status'] == 'returned'
            elif stage in state['stages'] or (stage == 'after' and 'before' not in state['stages']):
                raise ValueError('阶段已尝试或顺序不符，不重建任务补样')
            async with async_session() as db:
                material = (await db.execute(select(LearningResource).where(LearningResource.course_id == 1,
                    LearningResource.scope == 'stack.lifo', LearningResource.kind == 'material'))).scalar_one()
                source = {c.name:getattr(material, c.name) for c in material.__table__.columns}
            if stage == 'after':
                assert source['version'] != state['source_before']['version'], '新阶段须先受控修订资料版本'
            if stage == 'verify':
                corpus = Path(__file__).resolve().parents[3] / 'corpus/数据结构教材.md'
                revised = corpus.read_text(encoding='utf-8').split('### 3.1 栈的定义与实现', 1)[1].split('### 3.2', 1)[0].strip()
                assert source['content']['body'] == revised and '仍可能因内存不足而分配失败' in revised
                assert not state['runs'], 'snapshot只允许一个新任务'
            if resume:
                assert source == state['source_before'], '恢复时来源不得变化'
                run = await call('GET', '/learning/runs/' + state['runs']['before'])
                assert run['status'] == 'active' and not run['tutorings']
            else:
                state['stages'].append(stage)
                state['source_' + stage] = source
                save(path, state)
                body = dict(request_id=str(uuid4()), course_id=1, goal='独立推演栈的入栈出栈顺序', scope='stack.lifo', scope_confirmed=True, minutes=40)
                run = await call('POST', '/learning/runs', body, stage + '-planning')
                state['runs'][stage] = run['id']
                save(path, state)
                assert await call('POST', '/learning/runs', body) == run
            if run['status'] == 'awaiting_confirmation' or resume:
                if not resume:
                    run = await call('POST', '/learning/runs/' + run['id'] + '/commands', command(run, action='confirm', decision_id=run['proposal']['decision_id']))
                entered = await call('POST', '/learning/activities/' + run['current_activity_id'] + '/enter', command(run))
                run = entered['run']
                assert entered['content']['body'] == source['content']['body']
                activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                # 公开活动不提供资源ID；SQL只核对本合成学生的活动身份。
                async with async_session() as db:
                    row = await db.get(LearningActivity, activity['id'])
                    assert row.stu_id == state['student_id'] and row.resource_id == source['id'] and row.resource_version == source['version']
                assert activity['resource_version'] == source['version']
                questions = ['请依据当前资料解释规则和容易混淆的步骤，不讨论未进入的验证题，也不要判断我已经掌握。']
                if stage == 'before':
                    questions.append('请澄清资料里链栈的容量说法：它是否可能因为内存分配失败而无法入栈？说明适用前提即可，不举未进入的验证题。')
                elif stage == 'verify':
                    questions.append('请用“入栈1、出栈、入栈2、出栈”这个交替例子，解释后进先出与整体逆序的关系，并说明整体出栈顺序何时才是整体入栈顺序的逆序。只讨论这个例子，不涉及未进入的验证题。')
                parent = None
                for index, question in enumerate(questions):
                    body = command(run, request_kind='explanation', student_question=question, **({'reply_to_id': parent} if parent else {}))
                    target = '/learning/activities/' + run['current_activity_id'] + '/tutor'
                    run = (await call('POST', target, body, stage + '-tutor-' + str(index+1)))['run']
                    assert (await call('POST', target, body))['run'] == run
                    assert await call('GET', '/learning/runs/' + run['id']) == run
                    latest = run['tutorings'][-1]
                    save(root / (stage + '-reply-' + str(index+1) + '.json'), latest)
                    print(json.dumps(dict(stage=stage, reply=index+1, status=latest['status']), ensure_ascii=False), flush=True)
                    if latest['status'] != 'completed':
                        break
                    parent = latest['id']
            # 学生结束的是本轮自己的任务；保留原活动/回答及冻结版本，释放未结束引用。
            if run['status'] not in ('completed', 'ended'):
                run = await call('POST', '/learning/runs/' + run['id'] + '/commands', command(run, action='end'))
            save(root / (stage + '-run.json'), run)
            result = await audit(stage)
            print(json.dumps(dict(stage=stage, attempts=len(state['attempts']), calls=len(result['calls']), status=run['status']), ensure_ascii=False))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['start', 'before', 'resume-before', 'after', 'verify', 'read', 'cleanup'])
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--profile', choices=PROFILES)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
