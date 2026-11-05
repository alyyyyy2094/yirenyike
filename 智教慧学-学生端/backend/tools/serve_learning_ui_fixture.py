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


class FixtureModel(DecisionStub):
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
            with patch('app.services.learning_run_service.PlanningClient',return_value=model), patch('app.services.learning_diagnosis_service.PlanningClient',return_value=model):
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
    asyncio.run(main(parser.parse_args()))
