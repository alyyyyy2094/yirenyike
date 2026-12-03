"""显式临时账号、真实模型/HTTP/PG 双专题诊断；默认清理，可暂留供页面验收。"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from smoke_learning_run import PASSWORD, command, solve, cleanup, async_session, engine
import httpx
from sqlalchemy import select, func
from app.models.learning_run import LearningDiagnosis, LearningAttempt, LearningRun
from app.models import ExerciseRecord


async def main(keep=False):
    ids, states = [], []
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
                suffix=uuid4().hex[:12]
                email=f'codex-diagnosis-{suffix}@example.invalid'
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
                focus=None
                while run['status']=='active':
                    activity_id=run['current_activity_id']
                    entered=await call('POST',f'/learning/activities/{activity_id}/enter',headers,command(run))
                    run=entered['run']
                    activity=next(a for a in run['activities'] if a['id']==activity_id)
                    if activity['mode']=='learn':
                        run=await call('POST',f'/learning/activities/{activity_id}/acknowledge',headers,command(run))
                        continue
                    attempt=activity['attempt']['id']
                    denied=await client.post(f'/learning/attempts/{attempt}/diagnose',headers=headers,json=command(run))
                    assert denied.status_code==409
                    answer=solve(entered['content'])
                    if focus is None:
                        answer=next(v for v in 'ABCD' if v!=answer)
                    result=await call('POST',f'/learning/attempts/{attempt}/submit',headers,command(run,answer=answer))
                    run=result['run']
                    if focus is None:
                        focus=attempt
                        before_version=run['version']
                        body=command(run)
                        await asyncio.gather(*(call('POST',f'/learning/attempts/{focus}/diagnose',headers,body) for _ in range(2)))
                        run=await call('GET',f'/learning/runs/{run["id"]}',headers)
                        diagnoses=run['diagnoses']
                        assert len(diagnoses)==1 and diagnoses[0]['status']=='completed',diagnoses
                        assert diagnoses[0]['result']['model']=='deepseek-flash'
                        assert run['version']==before_version
                        await call('POST',f'/learning/attempts/{focus}/diagnose',headers,command(run))
                        assert (await client.get(f'/learning/attempts/{focus}/diagnosis',headers=accounts[1-i][1])).status_code==404
                        assert (await client.post(f'/learning/attempts/{focus}/diagnose',headers=accounts[1-i][1],json=command(run))).status_code==404
                        async with async_session() as db:
                            row=(await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id==ids[i]))).scalars().one()
                            assert row.model_reserved and row.call_record['usage']['model_requests']==1
                            evidence=row.model_input['model_input']['evidence']
                            assert [e['evidence_id'] for e in evidence]==[focus]
                            assert evidence[0]['correct'] is False
                            assert await db.scalar(select(func.count()).select_from(ExerciseRecord).where(ExerciseRecord.stu_id==ids[i]))==1
                checks=2+i
                assert run['status']=='completed' and run['independent_passed']==checks
                # 完成后的历史分析读取/新命令仍复用同一证据成功结果。
                result=await call('POST',f'/learning/attempts/{focus}/diagnose',headers,command(run))
                assert len(result['run']['diagnoses'])==1
                states.append(dict(student_id=ids[i],email=email,run_id=run['id'],scope=scope,focus=focus))
                print(json.dumps(dict(topic=scope,status='passed',diagnosis='real DeepSeek',diagnosis_calls=1,independent_passed=checks,
                    concurrency='same command one reservation',ledger='no diagnosis effects',authorization='other student404'),ensure_ascii=False))
            passed=True
            if keep:
                target=Path(r'G:\数媒\_dbbackup\diagnosis-smoke-state.json')
                target.write_text(json.dumps(dict(student_ids=ids,accounts=states),ensure_ascii=False),encoding='utf-8')
                print('临时页面验收定位信息：'+str(target))
    finally:
        if ids and (not keep or not passed):
            await cleanup(ids)
        await engine.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--keep-for-ui',action='store_true')
    asyncio.run(main(parser.parse_args().keep_for_ui))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
