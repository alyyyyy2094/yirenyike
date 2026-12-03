"""隔离PG、独立服务进程与本地模型替身；不向真实模型发送故障测试。"""
import argparse
import asyncio
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ['DEBUG'] = 'false'
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.core.config import settings
from app.core.database import Base
from app.core.account_scope import actor_id
from app.models import Student, Course, KgGraph, ExerciseRecord
from app.models.learning_run import LearningRun, LearningResource, LearningAttempt, LearningAgentDecision, LearningDiagnosis, LearningAgentCall
from app.schemas.learning_run import CreateRun, ControlRun, RunCommand, SubmitAttempt
from app.services.learning_catalog import install_catalog
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_agent_decision_service import LearningAgentDecisionService
from app.services.learning_diagnosis_service import LearningDiagnosisService
from test_learning_runs import ModelStub as PlannerStub
from test_learning_agent_decisions import ModelStub as DecisionStub

GRAPH = dict(nodes=[dict(id='n', name='中序遍历', uid='fixture:node')], edges=[])


def database(schema):
    if not re.fullmatch(r'verify_agent_[a-f0-9]{32}', schema):
        raise ValueError('仅允许随机生成的隔离schema')
    engine = create_async_engine(settings.DATABASE_URL, echo=False,
        connect_args={'server_settings': {'search_path': schema, 'timezone': 'UTC'}})
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def command(run, **extra):
    return dict(request_id=str(uuid4()), expected_version=run['version'], **extra)


async def seed(factory):
    async with factory() as db:
        db.add_all([Student(stu_id=101,stu_name='隔离合成学生'),
                    KgGraph(id=20,graph_name='fixture:graph',original_filename='fixture.txt',status='completed',is_public=True)])
        await db.flush()
        db.add(Course(course_id=10,course_name='数据结构',kg_id=20,is_public=True))
        await db.commit()
        await install_catalog(db,10,'fixture:node')
        service=LearningRunService(PlannerStub())
        run=await service.create(db,101,CreateRun(request_id=str(uuid4()),course_id=10,goal='独立完成中序遍历',scope='binary_tree.inorder',scope_confirmed=True,minutes=120))
        run=await service.control(db,101,run['id'],ControlRun(**command(run,action='confirm',decision_id=run['proposal']['decision_id'])))
        for index in range(3):
            entered=await service.enter(db,101,run['current_activity_id'],RunCommand(**command(run)))
            run=entered['run']
            activity=next(a for a in run['activities'] if a['id']==run['current_activity_id'])
            if activity['mode']=='learn':
                run=await service.acknowledge(db,101,activity['id'],RunCommand(**command(run)))
            else:
                attempt=activity['attempt']['id']
                if index==1:
                    run=(await service.help(db,101,attempt,RunCommand(**command(run))))['run']
                persisted=await db.get(LearningAttempt,attempt)
                resource=await db.get(LearningResource,persisted.resource_id)
                wrong=next(c for c in 'ABCD' if c!=resource.content['question_answer'])
                run=(await service.submit(db,101,attempt,SubmitAttempt(**command(run,answer=wrong))))['run']
        row=(await db.execute(select(LearningAgentDecision))).scalars().one()
        assert row.status=='queued'
        return dict(run_id=run['id'],decision_id=row.id,attempt_id=row.evidence_ids[-1],version=run['version'])


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        state=self.server.state
        role=self.path.removeprefix('/')
        if self.headers.get('X-Service-Token')!='fixture:token' or role not in ('diagnose','replan-local'):
            self.send_error(403)
            return
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert payload['context']['student_id']=='101' and payload['context']['learning_run_id']==state['run_id']
        with self.server.guard:
            state['counts'][role]=state['counts'].get(role,0)+1
        if role=='diagnose' and state['hold_http']:
            state['entered'].set()
            if not state['release'].wait(25):
                self.send_error(504)
                return
        model=DecisionStub()
        result=asyncio.run(model.diagnose(payload) if role=='diagnose' else model.replan_local(payload))
        data=json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class FixtureClient:
    def __init__(self, port, fault, marker):
        self.port,self.fault,self.marker=port,fault,marker

    async def call(self, role, payload):
        import httpx
        if self.fault==role+':before':
            self.marker.write_text('预留已提交，尚未发送模型HTTP',encoding='utf-8')
            await asyncio.Event().wait()
        async with httpx.AsyncClient(trust_env=False,timeout=35) as client:
            response=await client.post(f'http://127.0.0.1:{self.port}/{role}',json=payload,headers={'X-Service-Token':'fixture:token'})
            response.raise_for_status()
            result=response.json()
        if self.fault==role+':after':
            self.marker.write_text('模型HTTP响应已读取，业务结果尚未落库',encoding='utf-8')
            await asyncio.Event().wait()
        return result

    async def diagnose(self, payload):
        return await self.call('diagnose',payload)

    async def replan_local(self, payload):
        return await self.call('replan-local',payload)


async def worker(args):
    engine,factory=database(args.schema)
    token=actor_id.set(101)
    try:
        config=json.loads(args.config.read_text(encoding='utf-8'))
        client=FixtureClient(args.port,args.fault,args.marker)
        with patch('app.services.mastery_service.MasteryService._fetch_graph_data',new=AsyncMock(return_value=GRAPH)):
            async with factory() as db:
                if args.worker=='dispatch':
                    await LearningAgentDecisionService(client).process(db,101,config['decision_id'])
                else:
                    await LearningDiagnosisService(client).request(db,101,config['attempt_id'],RunCommand(
                        request_id='fixture:manual-request',expected_version=config['version']))
    finally:
        actor_id.reset(token)
        await engine.dispose()


async def start(args, config, mode='dispatch', fault='none'):
    return await asyncio.create_subprocess_exec(sys.executable,'-B',str(Path(__file__).resolve()),'--worker',mode,
        '--schema',args.schema,'--port',str(args.port),'--config',str(config),'--fault',fault,'--marker',str(config.with_suffix('.marker')),
        cwd=ROOT,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


async def finish(process):
    output,error=await asyncio.wait_for(process.communicate(),35)
    assert process.returncode==0, error.decode(errors='replace')[-2500:]


async def until(predicate):
    for _ in range(250):
        if predicate():
            return
        await asyncio.sleep(.1)
    raise AssertionError('隔离进程未到达预期屏障')


async def main(args):
    args.evidence.mkdir(parents=True,exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
    server.guard=threading.Lock()
    threading.Thread(target=server.serve_forever,daemon=True).start()
    args.port=server.server_port
    reports=[]
    try:
        for scenario in ('two_dispatchers','manual_and_automatic','diagnose:before','diagnose:after','replan-local:after'):
            args.schema='verify_agent_'+uuid4().hex
            engine,factory=database(args.schema)
            children=[]
            config=args.evidence/(args.schema+'.json')
            try:
                async with engine.begin() as connection:
                    await connection.execute(text(f'CREATE SCHEMA "{args.schema}"'))
                    await connection.execute(text(f'SET LOCAL search_path TO "{args.schema}", public'))
                    await connection.run_sync(lambda c:Base.metadata.create_all(c,checkfirst=False))
                with patch('app.services.mastery_service.MasteryService._fetch_graph_data',new=AsyncMock(return_value=GRAPH)):
                    state=await seed(factory)
                config.write_text(json.dumps(state),encoding='utf-8')
                server.state=dict(run_id=state['run_id'],counts={},hold_http=':' not in scenario,
                    entered=threading.Event(),release=threading.Event())
                if ':' not in scenario:
                    first=await start(args,config,'manual' if scenario=='manual_and_automatic' else 'dispatch')
                    children.append(first)
                    await until(server.state['entered'].is_set)
                    second=await start(args,config)
                    children.append(second)
                    await finish(second)
                    assert server.state['counts']=={'diagnose':1}
                    server.state['release'].set()
                    await finish(first)
                    if scenario=='manual_and_automatic':
                        third=await start(args,config)
                        children.append(third)
                        await finish(third)
                else:
                    first=await start(args,config,fault=scenario)
                    children.append(first)
                    await until(config.with_suffix('.marker').exists)
                    first.kill()
                    await first.communicate()
                    second=await start(args,config)
                    children.append(second)
                    await finish(second)
                    async with factory() as db:
                        row=await db.get(LearningAgentDecision,state['decision_id'])
                        row.started_at=now()-timedelta(seconds=91)
                        await db.commit()
                    third=await start(args,config)
                    children.append(third)
                    await finish(third)
                async with factory() as db:
                    row=await db.get(LearningAgentDecision,state['decision_id'])
                    calls=(await db.execute(select(LearningAgentCall))).scalars().all()
                    counts=server.state['counts']
                    if ':' not in scenario:
                        assert row.status=='awaiting_confirmation' and counts=={'diagnose':1,'replan-local':1}
                    else:
                        assert row.status=='failed' and row.error_code=='DISPATCH_UNKNOWN'
                        expected={} if scenario=='diagnose:before' else {'diagnose':1}
                        if scenario=='replan-local:after':expected['replan-local']=1
                        assert counts==expected,(scenario,counts)
                        unknown=[c for c in calls if c.status=='unknown']
                        assert len(unknown)==1 and unknown[0].usage is None
                    assert await db.scalar(select(func.count()).select_from(ExerciseRecord))==2
                    assert len(calls)==(2 if scenario.startswith('diagnose:') else 3)
                    report=dict(scenario=scenario,decision_status=row.status,model_stub_http_calls=counts,
                        reserved_calls=len(calls),ledger_records=2,pids=[p.pid for p in children])
                    reports.append(report)
                    print(json.dumps(report,ensure_ascii=False),flush=True)
            finally:
                if hasattr(server,'state'):server.state['release'].set()
                for child in children:
                    if child.returncode is None:
                        child.kill()
                        await child.communicate()
                async with engine.begin() as connection:
                    # 名称仅由本工具生成并经database白名单校验，禁止删除public。
                    await connection.execute(text(f'DROP SCHEMA IF EXISTS "{args.schema}" CASCADE'))
                await engine.dispose()
        (args.evidence/'learning-concurrency-results.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2),encoding='utf-8')
        print('隔离schema已清理；真实业务表未写入；本地替身调用不计真实模型验收。',flush=True)
    finally:
        server.shutdown()
        server.server_close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',choices=['dispatch','manual'])
    parser.add_argument('--schema')
    parser.add_argument('--port',type=int)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--fault',default='none')
    parser.add_argument('--marker',type=Path)
    parser.add_argument('--evidence',type=Path,default=ROOT.parents[2]/'_dbbackup/teaching-concurrency')
    args=parser.parse_args()
    asyncio.run(worker(args) if args.worker else main(args))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
