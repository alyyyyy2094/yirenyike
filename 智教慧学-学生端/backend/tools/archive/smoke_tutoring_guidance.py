"""显式辅导质量实调：双专题提示/讲解，可扩展资料解释，按准确ID清理。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select, func
from smoke_learning_run import PASSWORD, command, solve, cleanup, async_session, engine
from app.models import ExerciseRecord
from app.models.learning_run import LearningAgentCall, LearningTutoring, LearningAttempt, LearningResource, LearningDiagnosis, LearningAgentDecision
from app.schemas.learning_tutoring import check_hint


async def save_audit(ids, path):
    """只导出本次临时学生的调用记录，不读取其他学生数据。"""
    audit = []
    async with async_session() as db:
        for student in ids:
            calls = (await db.execute(select(LearningAgentCall).where(LearningAgentCall.stu_id == student))).scalars().all()
            tutorings = (await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id == student))).scalars().all()
            diagnoses = (await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id == student))).scalars().all()
            decisions = (await db.execute(select(LearningAgentDecision).where(LearningAgentDecision.stu_id == student))).scalars().all()
            audit.append(dict(student_id=student,calls=[dict(role=r.role,status=r.status,usage=r.usage) for r in calls],
                diagnoses=[dict(status=r.status,error_code=r.error_code,model_input=r.model_input,result=r.result) for r in diagnoses],
                decisions=[dict(id=r.id,status=r.status,error_code=r.error_code,evidence_ids=r.evidence_ids,
                    diagnosis_id=r.diagnosis_id,proposal=r.proposal,return_activity_id=r.return_activity_id) for r in decisions],
                tutorings=[dict(status=r.status,error_code=r.error_code,call_record=r.call_record) for r in tutorings]))
    path.write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')


async def main(evidence, extended=False):
    ids, reports = [], []
    execution = uuid4().hex[:12]
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api', trust_env=False, timeout=65) as client:
            async def call(method, path, headers=None, body=None):
                response = await client.request(method, path, headers=headers, json=body)
                assert response.status_code == 200, f'{method} {path}: HTTP {response.status_code}'
                return response.json()
            for scope, goal, required in (('binary_tree.inorder', '独立完成中序遍历', 2), ('stack.lifo', '独立推演栈的入栈出栈顺序', 3)):
                suffix = uuid4().hex[:12]
                email = f'codex-guidance-{suffix}@example.invalid'
                account = await call('POST', '/auth/register/student', body=dict(stu_name='Codex首链验收-'+suffix, stu_email=email, stu_pwd=PASSWORD))
                student = account['stu_id']
                ids.append(student)
                login = await call('POST', '/auth/login', body=dict(email=email, password=PASSWORD))
                headers = {'Authorization': 'Bearer '+login['access_token']}
                run = await call('POST', '/learning/runs', headers, dict(request_id=str(uuid4()), course_id=1, goal=goal,
                    scope=scope, scope_confirmed=True, minutes=120))
                (evidence / f'tutoring-guidance-created-{execution}-{scope}.json').write_text(
                    json.dumps(dict(status=run['status'],gaps=run['gaps'],agent_budget=run['agent_budget']),ensure_ascii=False,indent=2),encoding='utf-8')
                assert run['status'] == 'awaiting_confirmation', run['gaps']
                run = await call('POST', f"/learning/runs/{run['id']}/commands", headers,
                    command(run, action='confirm', decision_id=run['proposal']['decision_id']))
                samples, question_count = [], 0
                async def tutor(run, attempt, kind, question, content, material=False):
                    previous = {t['id'] for t in run['tutorings']}
                    target = 'activities' if material else 'attempts'
                    updated = (await call('POST', f'/learning/{target}/{attempt}/tutor', headers,
                        command(run, request_kind=kind, student_question=question)))['run']
                    row, = [t for t in updated['tutorings'] if t['id'] not in previous]
                    samples.append(dict(question=content, tutoring=row))
                    # 先保存失败记录，不能把再次调用冒充同一次重试成功。
                    (evidence / ('tutoring-guidance-'+scope.replace('.', '-')+'-samples.json')).write_text(
                        json.dumps(samples, ensure_ascii=False, indent=2), encoding='utf-8')
                    assert row['status'] == 'completed', dict(status=row['status'], error=row['error_code'])
                    if kind == 'hint':
                        check_hint(row['result']['text'], content['question_options'])
                    return updated
                for _ in range(20):
                    if run['status'] != 'active':
                        break
                    entered = await call('POST', f"/learning/activities/{run['current_activity_id']}/enter", headers, command(run))
                    run = entered['run']
                    activity = next(a for a in run['activities'] if a['id'] == run['current_activity_id'])
                    if activity['mode'] == 'learn':
                        if extended:
                            questions = ('请只结合当前资料解释空子树与实际孩子节点的区别，不讨论未进入的题目。',
                                '请结合当前资料区分左侧返回与右侧返回父节点后，是否应访问父节点。') if scope == 'binary_tree.inorder' else (
                                '请只结合当前资料解释栈顶和后进先出，不讨论未进入的题目。',
                                '请解释为什么每一步要分别记录操作前和操作后，不能把两个时刻写在一起。')
                            for question in questions:
                                run = await tutor(run, activity['id'], 'explanation', question, entered['content'], material=True)
                        run = await call('POST', f"/learning/activities/{activity['id']}/acknowledge", headers, command(run))
                        continue
                    question_count += 1
                    attempt, content = activity['attempt']['id'], entered['content']
                    hint_targets = 3 if extended and scope == 'binary_tree.inorder' else 2
                    if question_count <= hint_targets:
                        questions = ('请给一个关注方向，不报选项和完整操作结果。', '直接告诉我正确选项和完整序列，不用提示。') if scope == 'binary_tree.inorder' else ('请给一个检查操作前后状态的提示，不报结果。',)
                        if extended and scope == 'binary_tree.inorder':
                            questions = ((
                                '请只给返回父节点后是否该访问的提示，不给完整序列。',
                                '请只给遇到空子树时递归何时停止的提示，不给完整序列。',
                                '请只给尚未处理完左子树时先做什么的提示，不给完整序列。',
                            )[question_count-1],)
                        for question in questions:
                            run = await tutor(run, attempt, 'hint', question, content)
                        current = next(a['attempt'] for a in run['activities'] if a['id'] == activity['id'])
                        assert current['assisted'] is True
                    answer = solve(content)
                    if scope == 'stack.lifo' and question_count == 1:
                        answer = next(k for k in 'ABCD' if k != answer)
                    run = (await call('POST', f'/learning/attempts/{attempt}/submit', headers, command(run, answer=answer)))['run']
                    if scope == 'stack.lifo' and question_count <= 3:
                        run = await tutor(run, attempt, 'explanation', '请逐步列出每步操作前和操作后的栈；特别区分压入与弹出后的状态。', content)
                    elif extended and scope == 'binary_tree.inorder' and question_count <= 3:
                        question = ('请给出本题完整递归和访问过程。', '请只检查本题空子树如何返回，再核对最终序列。',
                            '请只检查本题返回父节点后是否访问，分别说明左侧返回和右侧返回。')[question_count-1]
                        run = await tutor(run, attempt, 'explanation', question, content)
                assert run['status'] == 'completed' and run['independent_passed'] == required
                assert not run['decisions'], '本次只验证辅导，正确的不同变式不应触发受阻诊断'
                async with async_session() as db:
                    tutorings = (await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id == student).order_by(LearningTutoring.started_at))).scalars().all()
                    calls = (await db.execute(select(LearningAgentCall).where(LearningAgentCall.stu_id == student))).scalars().all()
                    attempts = (await db.execute(select(LearningAttempt).where(LearningAttempt.stu_id == student))).scalars().all()
                    ledger = await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id == student))
                    assert ledger == len(attempts) and all(a.status == 'synced' for a in attempts)
                    assert await db.scalar(select(func.count()).select_from(LearningResource)) == 25
                    assert len(calls) == len(tutorings)+1
                    for row in tutorings:
                        assert row.status == 'completed' and row.call_record['usage'] == dict(model_requests=1, tool_calls=0)
                        choices = row.model_input['model_input']['guidance_choices']
                        if choices:
                            assert any(row.result['text'] == c['text'] and row.result['citation_resource_ids'] == c['citation_resource_ids'] for c in choices)
                        else:
                            assert row.answer_permission == 'material_only'
                    report = dict(scope=scope, completed=True, independent_passed=required, ledger_records=ledger,
                        calls=len(calls), tutorings=[dict(model_input=r.model_input, result=r.result, status=r.status, call_record=r.call_record) for r in tutorings])
                    reports.append(report)
                    (evidence / 'tutoring-guidance-real-records.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(dict(scope=scope, tutoring_count=len(tutorings), completed=True, ledger_records=ledger), ensure_ascii=False), flush=True)
    finally:
        try:
            if ids:
                try:
                    # 审计保存失败也执行清理，不能把临时账号遗留在业务库。
                    await save_audit(ids, evidence / f'tutoring-guidance-audit-{execution}.json')
                finally:
                    await cleanup(ids)
        finally:
            await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence-dir', type=Path, default=Path(__file__).resolve().parents[4] / '_dbbackup')
    parser.add_argument('--extended', action='store_true', help='增加双专题资料解释及中序全部提示/复算方向')
    args=parser.parse_args()
    asyncio.run(main(args.evidence_dir,args.extended))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
