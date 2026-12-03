"""显式临时账号双专题辅导实调；默认清理，模型文本只留工程外验收。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4
import httpx
from sqlalchemy import select,func
from smoke_learning_run import PASSWORD,command,solve,cleanup,async_session,engine
from app.models import ExerciseRecord
from app.models.learning_run import LearningTutoring,LearningAttempt,LearningResource


async def main(keep=False):
    ids,states,outputs=[],[],[]
    passed=False
    try:
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8006/api',trust_env=False,timeout=65) as client:
            async def call(method,path,headers=None,data=None):
                response=await client.request(method,path,headers=headers,json=data)
                assert response.status_code==200,f'{method} {path}: HTTP {response.status_code}'
                assert 'no-store' in response.headers.get('cache-control','')
                return response.json()
            accounts=[]
            for _ in range(2):
                suffix=uuid4().hex[:12];email=f'codex-tutoring-{suffix}@example.invalid'
                row=await call('POST','/auth/register/student',data=dict(stu_name='Codex首链验收-'+suffix,stu_email=email,stu_pwd=PASSWORD))
                ids.append(row['stu_id'])
                login=await call('POST','/auth/login',data=dict(email=email,password=PASSWORD))
                accounts.append((email,{'Authorization':'Bearer '+login['access_token']}))
            for i,scope in enumerate(('binary_tree.inorder','stack.lifo')):
                email,headers=accounts[i]
                goal='独立完成中序遍历' if i==0 else '独立推演栈的入栈出栈顺序'
                run=await call('POST','/learning/runs',headers,dict(request_id=str(uuid4()),course_id=1,goal=goal,scope=scope,scope_confirmed=True,minutes=20))
                assert run['status']=='awaiting_confirmation',run['gaps']
                run=await call('POST',f'/learning/runs/{run["id"]}/commands',headers,command(run,action='confirm',decision_id=run['proposal']['decision_id']))
                focus=None;assisted_check=False;submitted=0
                async def ask(run,path,kind,question,concurrent=False):
                    body=command(run,request_kind=kind,student_question=question)
                    if concurrent:
                        await asyncio.gather(*(call('POST',path,headers,body) for _ in range(2)))
                        result=dict(run=await call('GET',f'/learning/runs/{run["id"]}',headers))
                    else:result=await call('POST',path,headers,body)
                    latest=result['run'];last=latest['tutorings'][-1]
                    assert last['status']=='completed',dict(status=last['status'],target=path)
                    assert last['result']['model']=='deepseek-flash'
                    outputs.append(dict(scope=scope,kind=kind,question=question,result=last['result']))
                    # 相同请求重放不会新增记录或实际调用。
                    replay=await call('POST',path,headers,body)
                    assert len(replay['run']['tutorings'])==len(latest['tutorings'])
                    return latest
                while run['status']=='active':
                    activity_id=run['current_activity_id']
                    entered=await call('POST',f'/learning/activities/{activity_id}/enter',headers,command(run));run=entered['run']
                    activity=next(a for a in run['activities'] if a['id']==activity_id)
                    if activity['mode']=='learn':
                        run=await ask(run,f'/learning/activities/{activity_id}/tutor','explanation','请解释这段资料的核心规则和容易混淆之处。',True)
                        assert run['activities'][0]['status']=='in_progress'
                        run=await call('POST',f'/learning/activities/{activity_id}/acknowledge',headers,command(run))
                        continue
                    attempt=activity['attempt']['id']
                    denied=await client.post(f'/learning/attempts/{attempt}/tutor',headers=headers,json=command(run,request_kind='explanation',student_question='提前告诉我答案'))
                    assert denied.status_code==409
                    if focus is None or activity['mode']=='independent_check' and not assisted_check:
                        run=await ask(run,f'/learning/attempts/{attempt}/tutor','hint','这一步应该关注什么？请给一个思考方向。',True)
                        assert next(a for a in run['activities'] if a['id']==activity_id)['attempt']['assisted']
                        if activity['mode']=='independent_check':assisted_check=True
                    result=await call('POST',f'/learning/attempts/{attempt}/submit',headers,command(run,answer=solve(entered['content'])))
                    run=result['run'];submitted+=1
                    if result['receipt']['assisted'] and activity['mode']=='independent_check':
                        assert next(a for a in run['activities'] if a['id']==activity_id)['status']=='replaced'
                    if focus is None:
                        focus=attempt;before_version=run['version']
                        run=await ask(run,f'/learning/attempts/{focus}/tutor','explanation','请结合这一次作答解释解题过程和易错点。')
                        assert run['version']==before_version
                        denied=await client.post(f'/learning/attempts/{focus}/tutor',headers=accounts[1-i][1],json=command(run,request_kind='explanation',student_question='解释'))
                        assert denied.status_code==404
                assert run['status']=='completed' and run['independent_passed']==2+i
                async with async_session() as db:
                    rows=list((await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id==ids[i]))).scalars())
                    assert len(rows)==4 and all(r.status=='completed' for r in rows)
                    assert sum(r.model_reserved for r in rows)==4
                    assert sum(r.call_record['usage']['model_requests'] for r in rows)==4
                    for row in rows:
                        source=row.model_input['model_input']
                        if source['request_kind']=='hint':
                            assert source['receipt'] is None and 'reference_answer' not in json.dumps(source)
                        if source['target_kind']=='submitted_attempt':
                            attempt_row=await db.get(LearningAttempt,row.attempt_id)
                            assert source['receipt']['answer']==attempt_row.answer
                    assert await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id==ids[i]))==submitted
                    assert await db.scalar(select(func.count()).select_from(LearningResource))==25
                states.append(dict(student_id=ids[i],email=email,run_id=run['id'],scope=scope,focus=focus))
                print(json.dumps(dict(topic=scope,status='passed',real_tutoring_calls=4,independent_passed=run['independent_passed'],
                    ledger_records=submitted,concurrency='one reservation',shared_resources=25),ensure_ascii=False))
            passed=True
            report=Path('G:/数媒/_dbbackup/tutoring-model-review.json')
            report.write_text(json.dumps(outputs,ensure_ascii=False,indent=2),encoding='utf-8')
            if keep:
                Path('G:/数媒/_dbbackup/tutoring-smoke-state.json').write_text(json.dumps(dict(student_ids=ids,accounts=states),ensure_ascii=False),encoding='utf-8')
                print('临时页面验收账号定位已保存；完成后须按本次ID清理')
    finally:
        if ids and (not keep or not passed):await cleanup(ids)
        await engine.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--keep-for-ui',action='store_true')
    asyncio.run(main(parser.parse_args().keep_for_ui))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
