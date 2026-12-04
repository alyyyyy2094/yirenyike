"""隔离PG页面替身验收：明确标注、不调用真实模型，结束后显式清理。"""
import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4
import uvicorn
from fastapi import FastAPI, Depends
from sqlalchemy import text
from check_learning_concurrency import database, seed, GRAPH, PlannerStub, DecisionStub
from smoke_learning_run import PASSWORD
from app.core.database import Base, get_db
from app.core.account_scope import account_scope, install_account_filters, actor_id
from app.core.security import hash_password
from app.models import Student
from app.api import auth, learning_runs
from app.services.learning_run_service import LearningRunService
from app.services.learning_agent_decision_service import LearningAgentDecisionService
from app.services.learning_tutoring_service import LearningTutoringService
from app.schemas.learning_tutoring import RequestTutoring
from app.models.learning_run import LearningRun
from fastapi import HTTPException


class FixtureModel(DecisionStub):
    failed_once = False

    async def tutor(self, payload):
        source, context = payload['model_input'], payload['context']
        if '模拟失败' in source['student_question'] and not self.failed_once:
            self.failed_once = True
            raise HTTPException(503, '隔离替身模拟失败；没有真实模型调用')
        choice = source['guidance_choices'][0]
        proposal = {k: source[k] for k in ('schema_version','based_on','activity_id','target_id','target_kind','answer_permission','evidence_digest','request_kind')}
        proposal.update(engine='llm', trace_id=context['trace_id'], decision_id='fixture:tutor:' + str(uuid4()),
            model='explicit-ui-fixture', usage=dict(model_requests=1,tool_calls=0), text=choice['text'],
            reference_answer_included=source['answer_permission']=='reference_allowed', citation_resource_ids=choice['citation_resource_ids'])
        return dict(success=True,error=None,proposal=proposal,call_record=dict(role='tutoring',model=proposal['model'],
            trace_id=context['trace_id'],decision_id=proposal['decision_id'],based_on=source['based_on'],usage=proposal['usage']))

    async def plan(self, payload):
        return await PlannerStub().plan(payload)

    async def replan_local(self, payload):
        result=await super().replan_local(payload)
        candidates=payload['model_input']['candidates']
        chosen=[]
        for mode in ('learn','practice'):
            candidate=next(c for c in candidates if mode in c['modes'] and c['candidate_id'] not in {s['candidate_id'] for s in chosen})
            chosen.append(dict(candidate_id=candidate['candidate_id'],resource_version=candidate['resource_version'],mode=mode))
        result['proposal']['draft'].update(reason='隔离替身验收：先阅读与练习，再返回原活动；补习练习不计独立通过。',activities=chosen)
        return result


async def main(args):
    args.evidence.mkdir(parents=True,exist_ok=True)
    state_path=args.evidence/'fixture-state.json'
    if args.cleanup:
        state=json.loads(state_path.read_text(encoding='utf-8'))
        engine,_=database(state['schema'])
        async with engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{state["schema"]}" CASCADE'))
        await engine.dispose()
        print('本工具定位的隔离schema已清理；业务表未写入。')
        return
    if state_path.exists():
        raise ValueError('证据目录已存在状态，不覆盖旧场景；先核对与清理')
    schema='verify_agent_'+uuid4().hex
    engine,factory=database(schema)
    model=FixtureModel()
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            await connection.execute(text(f'SET LOCAL search_path TO "{schema}", public'))
            await connection.run_sync(lambda c:Base.metadata.create_all(c,checkfirst=False))
        with patch('app.services.mastery_service.MasteryService._fetch_graph_data',new=AsyncMock(return_value=GRAPH)):
            state=await seed(factory)
            token=actor_id.set(101)
            try:
                async with factory() as db:
                    student=await db.get(Student,101)
                    student.stu_email='codex-fixture-ui@example.invalid'
                    student.stu_name='隔离替身验收学生'
                    student.stu_pwd=hash_password(PASSWORD)
                    await db.commit()
                    await LearningAgentDecisionService(model).process(db,101,state['decision_id'])
                    run=await LearningRunService(model).read(db,101,state['run_id'])
                    assert run['decisions'][0]['status']=='awaiting_confirmation'
                    if args.conversation:
                        persisted = await db.get(LearningRun, run['id'])
                        persisted.goal = '隔离替身验收（零真实模型）· 连续追问与失败恢复'
                        await db.commit()
                        run = (await LearningTutoringService(model).request(db,101,state['attempt_id'],'attempt',
                            RequestTutoring(request_id=str(uuid4()),expected_version=run['version'],request_kind='explanation',student_question='请核对这次作答的具体步骤。')))['run']
                    state.update(schema=schema,anchor=run['current_activity_id'],budget=run['agent_budget']['reserved'])
                    state_path.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
            finally:
                actor_id.reset(token)
            install_account_filters()
            app=FastAPI(title='隔离替身页面验收（不是真实模型）')
            app.include_router(auth.router,prefix='/api/auth')
            app.include_router(learning_runs.router,prefix='/api/learning',dependencies=[Depends(account_scope)])
            async def isolated_db():
                async with factory() as db:
                    yield db
            app.dependency_overrides[get_db]=isolated_db
            # 入口仍为真实路由/JWT；所有模型默认客户端明确替换为本地替身。
            with patch('app.services.learning_run_service.PlanningClient',return_value=model), patch('app.services.learning_diagnosis_service.PlanningClient',return_value=model), patch('app.services.learning_tutoring_service.PlanningClient',return_value=model):
                print('仅隔离PG及模型替身，端口8007；不得将本场景称为真实模型建议。',flush=True)
                await uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8007)).serve()
    finally:
        async with engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await engine.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--cleanup',action='store_true')
    parser.add_argument('--conversation',action='store_true')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
