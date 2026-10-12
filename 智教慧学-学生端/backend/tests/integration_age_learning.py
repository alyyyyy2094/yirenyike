"""真实AGE与业务HTTP隔离验收：随机空库/图谱、服务端UID、双JWT，结束清理。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import httpx
import redis.asyncio as aioredis
import uvicorn
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


async def check():
    url = make_url(os.environ.get('DATABASE_URL', ''))
    if url.host != '127.0.0.1' or url.database != 'chuma_b_integration' or url.port != 55433:
        raise RuntimeError('仅允许本机55433/chuma_b_integration独立AGE验收入口')
    if os.environ.get('REDIS_URL') != 'redis://127.0.0.1:16379/0':
        raise RuntimeError('仅允许独立16379 Redis')
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    admin = create_async_engine(url, isolation_level='AUTOCOMMIT')
    name = 'chuma_b_age_' + uuid4().hex
    graph_names = ['b_age_' + uuid4().hex for _ in range(3)]
    created, backend, task, ai, target, cache, business_engine = False, None, None, None, None, None, None
    cache_key = 'kg:migration:b_age_' + uuid4().hex
    try:
        async with admin.connect() as conn:
            available = (await conn.execute(text("SELECT name FROM pg_available_extensions WHERE name IN ('age','vector')"))).scalars().all()
            assert set(available) == {'age','vector'}, '真实AGE/pgvector未安装'
            await conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
        created = True
        test_url = url.set(database=name)
        os.environ.update(DATABASE_URL=test_url.render_as_string(hide_password=False),
            AGE_HOST='127.0.0.1', AGE_PORT='55433', AGE_DB=name, AGE_USER=url.username,
            AGE_PASSWORD=url.password or '', AGE_GRAPH_NAME='', AI_SERVICE_URL='http://127.0.0.1:8019',
            AI_SERVICE_TOKEN='b-age-test-only', SERVICE_TOKEN='b-age-test-only', JWT_SECRET_KEY=uuid4().hex+uuid4().hex,
            LOCAL_MODEL_URL='http://127.0.0.1:1', REMOTE_MODEL_BASE_URL='http://127.0.0.1:1',
            REMOTE_MODEL_API_KEY='', QUICK_MODEL_URL='http://127.0.0.1:1', DEEPSEEK_BASE_URL='http://127.0.0.1:1',
            DEEPSEEK_API_KEY='', KG_MODEL_BASE_URL='http://127.0.0.1:1', KG_MODEL_API_KEY='', PYTHONUTF8='1')
        target = create_async_engine(test_url)
        async with target.begin() as conn:
            await conn.execute(text('CREATE EXTENSION age'))
        env = dict(os.environ)
        def run(*args):
            result = subprocess.run([sys.executable, *args], cwd=root, env=env,
                capture_output=True, text=True, encoding='utf-8', timeout=120)
            if result.returncode:
                raise RuntimeError(result.stderr)
            return result.stdout
        await asyncio.to_thread(run, '-m', 'alembic', 'upgrade', 'head')
        async with target.connect() as conn:
            assert (await conn.execute(text('SELECT version_num FROM alembic_version'))).scalar_one() == '024'
        bridge = str(root / 'tests/integration_age_bridge.py')
        graphs = json.loads(await asyncio.to_thread(run, bridge, 'seed', '--graphs', *graph_names))
        stack_nodes = [next(n for n in g['nodes'] if n['id']=='stack') for g in graphs]
        uids = [n['uid'] for n in stack_nodes]
        assert all(uids) and len(set(uids)) == 3, 'AGE服务端UID未真实生成或跨图串用'
        ai = subprocess.Popen([sys.executable, bridge, 'serve'], cwd=root, env=env)
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            for _ in range(100):
                if ai.poll() is not None:
                    raise RuntimeError('真实AGE查询子服务退出')
                try:
                    resp = await client.get('http://127.0.0.1:8019/kg/graph/data', params={'graph_name':graph_names[0]},
                        headers={'X-Service-Token':'b-age-test-only'})
                    if resp.status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                await asyncio.sleep(.1)
            else:
                raise RuntimeError('AGE查询子服务未就绪')
        from app.main import app
        from app.core.database import async_session, engine
        business_engine = engine
        from app.models import KgGraph, Course, Question, StudentKnowledgeMastery, StuckPoint, ExerciseRecord
        async with async_session() as db:
            metadata = [KgGraph(graph_name=g, original_filename='原创AGE验收', status='completed',
                scope='base' if i<2 else 'material') for i,g in enumerate(graph_names)]
            db.add_all(metadata)
            await db.flush()
            gids = [g.id for g in metadata]
            courses = [Course(course_name='数据结构', kg_id=gids[0]), Course(course_name='隔离对照课程', kg_id=gids[1])]
            db.add_all(courses)
            await db.flush()
            cids = [c.course_id for c in courses]
            questions = [Question(course_id=cids[i], kg_id=gids[i], kg_node_name='栈', kg_node_uid=uids[i],
                question_description='原创AGE隔离题'+str(i), question_answer='A', question_options={'A':'后进先出','B':'先进先出'},
                question_type='single_choice', question_difficulty=1) for i in range(2)]
            db.add_all(questions)
            await db.commit()
            qids = [q.question_id for q in questions]
        backend = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8009, log_level='warning'))
        task = asyncio.create_task(backend.serve())
        for _ in range(100):
            if backend.started or task.done():
                break
            await asyncio.sleep(.05)
        assert backend.started
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8009', trust_env=False, timeout=15) as client:
            tokens, students = [], []
            for _ in range(2):
                email, password = uuid4().hex+'@chuma.local', 'Vv-'+uuid4().hex+'!0'
                r = await client.post('/api/auth/register/student',json={'stu_name':'AGE验收','stu_email':email,'stu_pwd':password})
                r.raise_for_status()
                r = await client.post('/api/auth/login',json={'email':email,'password':password,'user_type':'student'})
                r.raise_for_status()
                tokens.append(r.json()['access_token'])
                r = await client.get('/api/auth/me',headers={'Authorization':'Bearer '+tokens[-1]})
                r.raise_for_status()
                students.append(r.json()['id'])
            async def request(method, path, student=0, **kwargs):
                return await client.request(method,path,headers={'Authorization':'Bearer '+tokens[student]},**kwargs)
            async def colored(index, student=0):
                r = await request('GET','/api/kg/graph/data',student,params={'graph_name':graph_names[index],'with_mastery':'true'})
                r.raise_for_status()
                return next(n for n in r.json()['nodes'] if n['id']=='stack').get('mastery')
            assert await colored(0) is None and await colored(1) is None
            async with async_session() as db:
                db.add_all([StudentKnowledgeMastery(stu_id=students[0],course_id=cids[0],kg_id=gids[2],kg_node_name='栈',
                    kg_node_uid=uids[2],kg_degree=5,answered_count=2), StudentKnowledgeMastery(stu_id=students[0],course_id=cids[1],
                    kg_id=gids[1],kg_node_name='栈',kg_node_uid=uids[1],kg_degree=0,answered_count=1)])
                await db.commit()
            assert await colored(0) is None, '真实图谱染色借用了旧图掌握度'
            assert await colored(1) == 0 and await colored(1,1) is None, '跨图/学生隔离或有效零掌握度错误'
            async def set_anchor(gid, uid, count=2):
                async with async_session() as db:
                    row = await db.get(StudentKnowledgeMastery,(students[0],cids[0],'栈'))
                    row.kg_id,row.kg_node_uid,row.kg_degree,row.answered_count=gid,uid,4,count
                    await db.commit()
            await set_anchor(gids[0],uids[1])
            assert await colored(0) is None, '真实AGE UID不匹配仍染色'
            await set_anchor(gids[0],uids[0],0)
            assert await colored(0) is None, '零作答伪装已学'
            await set_anchor(gids[0],None)
            assert await colored(0) == .8, '缺UID名字兼容失效'
            await set_anchor(gids[0],uids[0])
            assert await colored(0) == .8
            for headers in ({}, {'Authorization':'Bearer invalid'}):
                r = await client.get('/api/kg/graph/data', params={'graph_name':graph_names[0],'with_mastery':'true'}, headers=headers)
                assert r.status_code in (401, 403), '匿名或无效JWT读取个人染色'
            r = await client.get('/api/kg/graph/data', params={'graph_name':graph_names[0]})
            assert r.status_code in (401, 403), '主线图谱数据入口须登录'
            r = await request('POST','/api/practice/recommendation/next',json={'course_id':cids[0]})
            r.raise_for_status()
            assert r.json()['reason_code']=='new_question' and r.json()['question']['kg_node_uid']==uids[0]
            # 正式后端/JWT/数据库与真实HTTP上游；提示正文是显式替身，不调用模型。
            for student, unveil in ((0, False), (0, True), (1, False)):
                r = await request('POST', '/api/ai/chat/guided', student,
                    json={'question_id':qids[0], 'level':3, 'unveil':unveil})
                r.raise_for_status()
                assert '[DONE]' in r.text and '验收替身思考' not in r.text
                frames = [json.loads(line[5:].strip()) for line in r.text.splitlines()
                          if line.startswith('data:') and '[DONE]' not in line]
                context = json.loads(frames[0]['content'])
                assert context == {'judge_status':'unsubmitted', 'has_answer':unveil, 'kg_graph_ids':[gids[0]]}
            assert (await request('POST','/api/ai/chat/guided',json={'question_id':qids[0],'action':'reveal'})).status_code == 422
            assert await colored(0) == .8, '只读引导改写掌握度'
            cards=[]
            for i in (0,1):
                r=await request('POST','/api/stuck-points',json={'confirmed':True,'description':'栈操作的困惑',
                    'kg_id':gids[i],'node_name':'栈'})
                r.raise_for_status()
                assert r.json()['kg_node_uid']==uids[i], '卡点UID未采用真实AGE出口'
                cards.append(r.json()['id'])
            assert (await request('PATCH',f'/api/stuck-points/{cards[0]}',1,json={'description':'越权'})).status_code==404
            r=await request('GET','/api/stuck-points',params={'kg_id':gids[1]})
            assert r.json()['total']==1 and r.json()['items'][0]['id']==cards[1]
            # 缓存来自实际AGE节点出口的裁决对，无模型配对；确认走正式B接口与真实Redis。
            cache=aioredis.from_url(os.environ['REDIS_URL'])
            plan={'old_graph_name':graph_names[0],'new_graph_name':graph_names[2],
                'mappings':[{'old_name':'栈','new_name':'顺序栈','old_uid':uids[0],'new_uid':uids[2]}]}
            await cache.set(cache_key,json.dumps(plan,ensure_ascii=False),ex=300)
            # 真正的PostgreSQL主键冲突不能靠覆盖或合并学习历史消解。
            async with async_session() as db:
                db.add(StudentKnowledgeMastery(stu_id=students[0],course_id=cids[0],kg_id=gids[2],
                    kg_node_name='顺序栈',kg_node_uid=uids[2],kg_degree=1,answered_count=1))
                await db.commit()
            path = '/api/kg/migration/confirm/'+cache_key.split(':')[-1]
            body = {'confirmed':[{'old_name':'栈','new_name':'顺序栈'}]}
            assert (await request('POST',path,json=body)).status_code == 409
            async with async_session() as db:
                assert (await db.get(Question,qids[0])).kg_id == gids[0]
                assert (await db.get(Course,cids[0])).kg_id == gids[0]
                await db.delete(await db.get(StudentKnowledgeMastery,(students[0],cids[0],'顺序栈')))
                await db.commit()
            r=await request('POST','/api/kg/migration/confirm/'+cache_key.split(':')[-1],json={'confirmed':[{'old_name':'栈','new_name':'顺序栈'}]})
            r.raise_for_status()
            async with async_session() as db:
                row=await db.get(StudentKnowledgeMastery,(students[0],cids[0],'顺序栈'))
                assert row is not None and row.kg_node_uid==uids[2] and row.kg_id==gids[2], '迁移掌握度名字/UID未双写'
                q=await db.get(Question,qids[0])
                assert q.kg_node_name=='顺序栈' and q.kg_node_uid==uids[2] and q.kg_id==gids[2]
                card=await db.get(StuckPoint,cards[0])
                assert card.kg_node_name=='顺序栈' and card.kg_node_uid==uids[2]
                assert (await db.get(Course,cids[0])).kg_id==gids[2]
            assert await colored(2)==.8 and await colored(0) is None
            r=await request('POST','/api/practice/recommendation/next',json={'course_id':cids[0]})
            r.raise_for_status()
            assert r.json()['question']['kg_node_uid']==uids[2] and r.json()['question']['kg_node_name']=='顺序栈'
            # 正式服务读取真实AGE，计划和每日快照仍使用现有业务账本。
            from app.services.plan_service import PlanService
            from app.services.daily_service import DailyService
            async with async_session() as db:
                plan_service = PlanService()
                subjects = [{'course_id':cids[0], 'status':'ok', 'plan':{
                    'plan_items':[{'node':'顺序栈', 'current_mastery':1, 'target_mastery':.9}]}}]
                saved = await plan_service.save_generated(students[0], subjects, db)
                assert saved == {'plans_saved':1, 'items_saved':1}
                current = await plan_service.get_current(students[0], db)
                item = current['plans'][0]['items'][0]
                assert item['current_mastery']==.8 and item['live_mastery']==.8
                assert await plan_service.check_and_complete(students[0], cids[0], '顺序栈', db)==0
                subjects[0]['plan']['plan_items'][0]['node']='栈'
                assert (await plan_service.save_generated(students[0], subjects, db))['plans_saved']==0
                assert (await plan_service.get_current(students[0], db))['plans'][0]['plan_id']==current['plans'][0]['plan_id']
                assert (await plan_service.get_current(students[1], db))['plans']==[]
                daily = await DailyService().get_today(students[0], db)
                assert daily['question']['question_id']==qids[0]
                assert daily['question']['kg_node_name']=='顺序栈'
                assert daily['question']['answered_today'] is False
                assert daily['profile']['identity_scope']
                assert await DailyService().get_today(students[0], db)==daily
                from app.services.practice_service import PracticeService
                from app.services.operation_service import OperationService
                from app.services.consolidation_service import ReviewService
                from app.models.operation import OperationQuestion
                from types import SimpleNamespace
                draft = SimpleNamespace(question_description='原创栈验收题', question_answer='A',
                    question_type='single_choice', question_options=['A. 栈','B. 队列'],
                    question_explanation='原创说明', question_difficulty=2, kg_node_name='顺序栈',
                    kg_id=gids[0], kg_node_uid=uids[0])
                assert (await PracticeService().ingest_questions(db,[draft],cids[0]))['ingested']==0
                draft.kg_id, draft.kg_node_uid = gids[2], uids[2]
                assert (await PracticeService().ingest_questions(db,[draft],cids[0]))['ingested']==1
                operation = OperationQuestion(course_id=cids[0], structure_type='stack', title='原创入栈',
                    initial_state={'type':'stack','slots':[None],'top':-1,
                                   '_learning_identity':{'kg_id':gids[2],'uid':uids[2]}},
                    expected_ops=[{'op':'push','value':'A'}], kg_node_name='顺序栈', enabled=True)
                db.add(operation)
                await db.flush()
                operation_id = operation.id
                await db.commit()
                response = await request('POST',f'/api/operation/questions/{operation_id}/submit',
                    json={'actions':[{'op':'pop'},{'op':'push','value':'A'}]})
                response.raise_for_status()
                result = response.json()
                assert result['mastery_recorded'] is True
                assert result['stuck_candidates'][0]['kg_id']==gids[2]
                assert result['stuck_candidates'][0]['kg_node_uid']==uids[2]
                await db.refresh(await db.get(StudentKnowledgeMastery,(students[0],cids[0],'顺序栈')))
                assert (await db.get(StudentKnowledgeMastery,(students[0],cids[0],'顺序栈'))).kg_node_uid==uids[2]
                card_result = await ReviewService().generate_cards(students[0],db,['顺序栈'],graph_names[2])
                assert card_result['created']==['顺序栈']
            print('真实AGE/业务SQL：生成节点校验、权威掌握度、无效生成保留旧计划、双学生与每日快照通过')
            # 随机库中的独立多父图；前述验收结束后换绑测试课程，整库最终清理。
            aggregate_name='b_age_'+uuid4().hex
            aggregate_data=json.loads(await asyncio.to_thread(run,bridge,'aggregate','--aggregate-graph',aggregate_name))
            stack_uid=next(n['uid'] for n in aggregate_data['nodes'] if n['name']=='栈')
            from app.services.mastery_service import MasteryService
            from app.models.learning import StudentCourseMastery
            async with async_session() as db:
                g=KgGraph(graph_name=aggregate_name,original_filename='原创多父聚合',status='completed',scope='material')
                db.add(g)
                await db.flush()
                # 正式PG约束课程名唯一，不创建第二门同名课程。
                c=await db.get(Course,cids[0])
                c.kg_id=g.id
                await db.flush()
                aggregate_cid=c.course_id
                row=await db.get(StudentKnowledgeMastery,(students[0],c.course_id,'栈'))
                if row is None:
                    row=StudentKnowledgeMastery(stu_id=students[0],course_id=c.course_id,kg_node_name='栈')
                    db.add(row)
                row.kg_id,row.kg_node_uid,row.kg_degree=g.id,stack_uid,5
                row.answered_count,row.correct_count=1,1
                await db.commit()
            response=await request('GET','/api/learning/mastery/hierarchy',params={'course_id':aggregate_cid})
            response.raise_for_status()
            h=response.json()
            assert (h['course_degree'],h['course_process'])==(2.5,.5)
            assert [ch['knowledge_points'][0]['name'] for ch in h['chapters']]==['栈','栈']
            response=await request('GET','/api/learning/mastery/hierarchy',1,params={'course_id':aggregate_cid})
            response.raise_for_status()
            assert (response.json()['course_degree'],response.json()['course_process'])==(0,0)
            async with async_session() as db:
                await MasteryService().sync_course_mastery(students[0],aggregate_cid,db)
                await db.commit()
                row=await db.get(StudentCourseMastery,(students[0],aggregate_cid))
                assert (row.course_degree,row.course_process)==(2.5,.5)
            print('真实AGE/PG/HTTP：多父跨章共享展示保留、唯一单元汇总2.5/50%、双学生与课程缓存一致')
        await engine.dispose()
        print('base→024、真实AGE/JWT/跨图、补题确认、操作题HTTP图UID/入账、闪卡快照、引导SSE显式替身及确认迁移零覆盖通过')
    finally:
        if cache is not None:
            await cache.delete(cache_key)
            await cache.aclose()
        if backend is not None:
            backend.should_exit=True
        if task is not None:
            await task
        if ai is not None:
            ai.terminate()
            await asyncio.to_thread(ai.wait,timeout=15)
        if target is not None:
            await target.dispose()
        if business_engine is not None:
            await business_engine.dispose()
        try:
            if created:
                async with admin.connect() as conn:
                    await conn.execute(text(f'DROP DATABASE "{name}"'))
                print('本次随机AGE图谱/业务库已清理；原库未改')
        finally:
            await admin.dispose()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--confirm-isolated-database',action='store_true',required=True)
    parser.parse_args()
    asyncio.run(check())
