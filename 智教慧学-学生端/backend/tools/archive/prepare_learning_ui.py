"""为真实页面验收准备真实模型建议；不伪造补丁，未获建议的账号立即清理。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select
from smoke_learning_run import PASSWORD,command,solve,cleanup,async_session,engine
from smoke_tutoring_guidance import save_audit
from app.models.learning_run import LearningAgentDecision


async def main(args):
    args.evidence.mkdir(parents=True,exist_ok=True)
    state_file,attempt_file=args.evidence/'ui-states.json',args.evidence/'ui-attempts.json'
    states=json.loads(state_file.read_text(encoding='utf-8')) if state_file.exists() else []
    attempts=json.loads(attempt_file.read_text(encoding='utf-8')) if attempt_file.exists() else []
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api',trust_env=False,timeout=65) as client:
            async def call(method,path,headers=None,body=None):
                response=await client.request(method,path,headers=headers,json=body)
                assert response.status_code==200,f'{method} {path} HTTP {response.status_code}'
                return response.json()
            for scope in ('binary_tree.inorder','stack.lifo'):
                if args.topic and args.topic!=scope:continue
                for scenario in ('confirm','dismiss'):
                    if args.scenario and args.scenario!=scenario:continue
                    if any(s['scope']==scope and s['scenario']==scenario for s in states):continue
                    tried=sum(a['scope']==scope and a['scenario']==scenario for a in attempts)
                    for trial in range(tried,2):
                        student=None
                        retain=False
                        suffix=uuid4().hex[:12]
                        try:
                            email='codex-teaching-ui-'+suffix+'@example.invalid'
                            account=await call('POST','/auth/register/student',body=dict(stu_name='Codex首链验收-'+suffix,stu_email=email,stu_pwd=PASSWORD))
                            student=account['stu_id']
                            login=await call('POST','/auth/login',body=dict(email=email,password=PASSWORD))
                            headers={'Authorization':'Bearer '+login['access_token']}
                            # 发出首次模型请求前持久记录尝试，失败/中断也不能重置两个任务上限。
                            trial_record=dict(scope=scope,scenario=scenario,trial=trial,status='started',stage='planning',student_id=student)
                            attempts.append(trial_record)
                            attempt_file.write_text(json.dumps(attempts,ensure_ascii=False,indent=2),encoding='utf-8')
                            run=await call('POST','/learning/runs',headers,dict(request_id=str(uuid4()),course_id=1,
                                goal='独立完成中序遍历' if scope=='binary_tree.inorder' else '独立推演栈的入栈出栈顺序',
                                scope=scope,scope_confirmed=True,minutes=120))
                            if run['status']!='awaiting_confirmation':
                                trial_record.update(status=run['status'],stage='planning')
                                continue
                            run=await call('POST',f"/learning/runs/{run['id']}/commands",headers,command(run,action='confirm',decision_id=run['proposal']['decision_id']))
                            for index in range(3 if scope=='stack.lifo' else 2):
                                # 首次先完成阅读，之后在不同变式上使用帮助并提交错误选择。
                                entered=await call('POST',f"/learning/activities/{run['current_activity_id']}/enter",headers,command(run))
                                run=entered['run']
                                activity=next(a for a in run['activities'] if a['id']==run['current_activity_id'])
                                if activity['mode']=='learn':
                                    run=await call('POST',f"/learning/activities/{activity['id']}/acknowledge",headers,command(run))
                                    entered=await call('POST',f"/learning/activities/{run['current_activity_id']}/enter",headers,command(run))
                                    run=entered['run']
                                    activity=next(a for a in run['activities'] if a['id']==run['current_activity_id'])
                                attempt=activity['attempt']['id']
                                run=(await call('POST',f'/learning/attempts/{attempt}/help',headers,command(run)))['run']
                                content=entered['content']
                                correct=solve(content)
                                options=content['question_options']
                                # 优先同一类可观察错序，只说明选择差异，不伪造学生推理。
                                expected=next(s.split('. ',1)[1] for s in options if s[0]==correct)
                                reverse=' '.join(expected.split()[::-1])
                                wrong=next((s[0] for s in options if s[0]!=correct and s.split('. ',1)[1]==reverse),next(s[0] for s in options if s[0]!=correct))
                                run=(await call('POST',f'/learning/attempts/{attempt}/submit',headers,command(run,answer=wrong)))['run']
                            for _ in range(180):
                                run=await call('GET',f"/learning/runs/{run['id']}",headers)
                                if run['decisions'] and run['decisions'][-1]['status'] not in ('queued','diagnosing','waiting_diagnosis','awaiting_patch'):break
                                await asyncio.sleep(.5)
                            decision=run['decisions'][-1]
                            trial_record.update(status=decision['status'],stage='decision')
                            if decision['status']=='awaiting_confirmation':
                                async with async_session() as db:
                                    persisted=await db.get(LearningAgentDecision,decision['id'])
                                    assert persisted.stu_id==student
                                states.append(dict(student_id=student,email=email,scope=scope,scenario=scenario,run_id=run['id'],
                                    decision_id=decision['id'],anchor=run['current_activity_id'],budget=run['agent_budget']['reserved'],
                                    proposal=decision['proposal']))
                                retain=True
                                break
                        finally:
                            if student is not None:
                                try:await save_audit([student],args.evidence/f'ui-audit-{suffix}.json')
                                finally:
                                    if not retain:await cleanup([student])
                            (args.evidence/'ui-states.json').write_text(json.dumps(states,ensure_ascii=False,indent=2),encoding='utf-8')
                            (args.evidence/'ui-attempts.json').write_text(json.dumps(attempts,ensure_ascii=False,indent=2),encoding='utf-8')
                    print(json.dumps(dict(scope=scope,scenario=scenario,prepared=any(s['scope']==scope and s['scenario']==scenario for s in states)),ensure_ascii=False),flush=True)
    finally:
        await engine.dispose()
    print(f'已暂留{len(states)}个准确ID临时账号供页面验证；页面后须显式清理。',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--topic',choices=['binary_tree.inorder','stack.lifo'])
    parser.add_argument('--scenario',choices=['confirm','dismiss'])
    parser.add_argument('--evidence',type=Path,default=Path(__file__).resolve().parents[4]/'_dbbackup/teaching-ui')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
