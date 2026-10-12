"""持久暂存真实AGE/HTTP学习闭环；原创夹具保留，禁止原库及恢复副本。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from uuid import uuid4
from datetime import datetime,timezone

import httpx
from sqlalchemy import select,text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker


async def check(args):
    url=make_url(os.environ.get('DATABASE_URL',''))
    if (url.host,url.port,url.database)!=('127.0.0.1',55433,'chuma_b_stage_44f6c371'):
        raise RuntimeError('仅允许已核对的持久暂存库')
    if os.environ.get('REDIS_URL')!='redis://127.0.0.1:16379/1':
        raise RuntimeError('缓存必须使用独立16379/1')
    root=Path(__file__).resolve().parents[1]
    # 报告输出路径：入口已 resolve 规范化的绝对路径，就地物化后仅用于写日志/报告
    output_base=Path(args.output).resolve()
    sys.path.insert(0,str(root))
    engine=create_async_engine(url)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    bridge=root/'tests/stage_age_bridge.py'
    env=dict(os.environ,AI_SERVICE_URL='http://127.0.0.1:8019',PYTHONUTF8='1',
             DEEPSEEK_API_KEY='',DEEPSEEK_BASE_URL='http://127.0.0.1:1',
             QUICK_MODEL_URL='http://127.0.0.1:1',KG_MODEL_BASE_URL='http://127.0.0.1:1',KG_MODEL_API_KEY='')
    from app.models import KgGraph,Course,Question,StudentKnowledgeMastery
    from app.models.consolidation import ReviewItem
    from app.services.plan_service import PlanService
    # 直接服务调用也要使用同一真实AGE上游；配置在应用导入前已设置。
    from app.core.config import settings
    settings.AI_SERVICE_URL=env['AI_SERVICE_URL']
    manifest=Path(args.fixture_manifest)
    ai=backend=None
    report={'model_used':False,'browser_tested':False,'database':url.database,'checks':[]}
    logs=[]
    try:
        async with engine.connect() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version'))=='024'
        if manifest.exists():
            fixture=json.loads(manifest.read_text(encoding='utf-8'))
            assert fixture['database']==url.database
        else:
            async with sessions() as db:
                assert not await db.scalar(select(Course).where(Course.course_name=='数据结构')), '已有课程须先对账，拒绝覆盖'
            names=['b_stage_'+uuid4().hex for _ in range(2)]
            def seed():
                r=subprocess.run([sys.executable,str(bridge),'seed','--confirm-stage-database','--graphs',*names],
                    env=env,cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=60)
                if r.returncode:
                    raise RuntimeError('AGE夹具写入失败')
                return json.loads(r.stdout)
            graphs=await asyncio.to_thread(seed)
            uids=[next(n['uid'] for n in g['nodes'] if n['id']=='stack') for g in graphs]
            assert all(uids) and uids[0]!=uids[1]
            async with sessions() as db:
                records=[KgGraph(graph_name=n,original_filename='原创暂存数据结构',status='completed',
                                 scope='base' if i==0 else 'material') for i,n in enumerate(names)]
                db.add_all(records)
                await db.flush()
                course=Course(course_name='数据结构',kg_id=records[0].id)
                db.add(course)
                await db.flush()
                questions=[]
                for title,kind,answer,gid,uid in (
                    ('【原创暂存】栈遵循哪种访问顺序？','single_choice','A',records[0].id,uids[0]),
                    ('【原创暂存】最后入栈的元素最先出栈。','true_false','true',records[0].id,uids[0]),
                    ('【原创暂存】依次入栈A、B、C，连续出栈两次的元素是？','Fill_blanks','C,B',records[0].id,uids[0]),
                    ('【原创暂存】解释栈的后进先出特性。','Q_A','最后入栈的元素最先出栈。',records[0].id,uids[0]),
                    ('【原创隔离】其它图的同名栈题','single_choice','A',records[1].id,uids[1])):
                    q=Question(course_id=course.course_id,kg_id=gid,kg_node_uid=uid,kg_node_name='栈',
                               question_description=title,question_type=kind,question_answer=answer,
                               question_options={'A':'后进先出','B':'先进先出'} if kind=='single_choice' else None,
                               question_difficulty=1,question_explanation='原创规则答案，用于B后端验收。')
                    db.add(q)
                    questions.append(q)
                await db.commit()
                fixture={'database':url.database,'graphs':names,'gids':[r.id for r in records],
                         'uids':uids,'course_id':course.course_id,'qids':[q.question_id for q in questions]}
            manifest.write_text(json.dumps(fixture,ensure_ascii=False,indent=2),encoding='utf-8')
        for port in (8009,8019):
            with socket.socket() as probe:
                probe.bind(('127.0.0.1',port))
        for label,command in (
            ('age',[sys.executable,str(bridge),'serve','--confirm-stage-database']),
            ('backend',[sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8009'])):
            # output_base 已 resolve 规范化（绝对路径、无 .. 序列）
            log=open(output_base.with_suffix('.'+label+'.log'),'wb')
            logs.append(log)
            process=subprocess.Popen(command,env=env,cwd=root,stdout=log,stderr=subprocess.STDOUT,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
            if label=='age': ai=process
            else: backend=process
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8009',trust_env=False,timeout=15) as client:
            for _ in range(100):
                try:
                    r=await client.get('/health')
                    g=await client.get('http://127.0.0.1:8019/kg/graph/data',params={'graph_name':fixture['graphs'][0]},
                                       headers={'X-Service-Token':env['SERVICE_TOKEN']})
                    if r.status_code==200 and g.status_code==200: break
                except httpx.ConnectError: pass
                await asyncio.sleep(.15)
            else: raise RuntimeError('暂存子服务未就绪')
            tokens=[]
            students=[]
            accounts=[]
            for _ in range(2):
                email=uuid4().hex+'@stage.chuma.local'
                password=secrets.token_urlsafe(20)+'!Aa1'
                r=await client.post('/api/auth/register/student',json={'stu_name':'原创暂存验收','stu_email':email,'stu_pwd':password})
                r.raise_for_status()
                r=await client.post('/api/auth/login',json={'email':email,'password':password,'user_type':'student'})
                r.raise_for_status()
                tokens.append(r.json()['access_token'])
                accounts.append({'email':email,'password':password})
                r=await client.get('/api/auth/me',headers={'Authorization':'Bearer '+tokens[-1]})
                r.raise_for_status()
                students.append(r.json()['id'])
            # 测试登录信息仅写仓库外私有材料，不放进报告或Git。
            output_base.with_suffix('.accounts.json').write_text(
                json.dumps(accounts,ensure_ascii=False,indent=2),encoding='utf-8')
            report['students']=students
            async def req(method,path,student=0,**kwargs):
                r=await client.request(method,path,headers={'Authorization':'Bearer '+tokens[student]},**kwargs)
                r.raise_for_status()
                return r.json()
            cid=fixture['course_id']
            q0,q1,qfill,qqa,qother=fixture['qids']
            async def submit(qid,answer,student=0):
                return await req('POST','/api/practice/submit',student,json={'question_id':qid,'course_id':cid,
                    'kg_node_name':'栈','question_type':'single_choice','question_difficulty':1,'do_stu_answer':answer})
            cold=await req('POST','/api/learning/mastery/batch',json={'course_id':cid,'node_names':['栈']})
            assert cold['masteries']=={}
            report['checks'].append('双JWT冷启动')
            async with sessions() as db:
                saved=await PlanService().save_generated(students[0],[{'status':'ok','course_id':cid,
                    'plan':{'overall_goal':'原创规则计划候选','plan_items':[{'node':'栈','target_mastery':.5,'actions':[]}]}}],db)
                assert saved['plans_saved']==1
                # 固定今日题的原创夹具，确定性验收作答实时状态；随机抽题由对照号另验。
                from app.models.daily import DailyQuestion
                db.add(DailyQuestion(stu_id=students[0],question_date=datetime.now(timezone.utc).date(),
                    course_id=cid,question_id=q0))
                await db.commit()
            before_daily=await req('GET','/api/daily/today')
            assert before_daily['question']['question_id']!=qother
            control_daily=await req('GET','/api/daily/today',1)
            assert control_daily['question']['question_id']!=qother
            assert (await submit(q0,'B'))['do_isTrue'] is False
            async with engine.connect() as conn:
                # 管理连接仍可为上海时区；正式后端写入必须落在实际UTC时间附近。
                offset=await conn.scalar(text("SELECT abs(extract(epoch FROM (created_at - (now() AT TIME ZONE 'UTC')))) "
                    "FROM exercise_records WHERE stu_id=:sid AND question_id=:qid ORDER BY do_id DESC LIMIT 1"),
                    {'sid':students[0],'qid':q0})
                assert offset is not None and offset < 60
            report['checks'].append('正式后端作答server_default在UTC落库（不依赖PG实例时区）')
            wrong=await req('GET','/api/mistakes/patterns',params={'course_id':cid})
            assert '栈' in json.dumps(wrong,ensure_ascii=False)
            due=await req('GET','/api/review/due')
            item=next(i for i in due['items'] if i['question_id']==q0)
            assert (await req('GET','/api/review/due',1))['total']==0
            await req('POST',f"/api/review/{item['id']}/grade",json={'rating':'good'})
            assert (await req('GET','/api/review/due'))['total']==0
            assert (await submit(q0,'A'))['do_isTrue'] is True
            assert (await req('GET','/api/mistakes/patterns',params={'course_id':cid}))['total_wrong_questions']==0
            mastery=await req('POST','/api/learning/mastery/batch',json={'course_id':cid,'node_names':['栈']})
            assert mastery['masteries']['栈']==.5
            assert (await req('POST','/api/learning/mastery/batch',1,json={'course_id':cid,'node_names':['栈']}))['masteries']=={}
            plans=await req('GET','/api/learning/plans/current')
            assert plans['plans'][0]['progress']['done']==1
            daily=await req('GET','/api/daily/today')
            assert daily['question']['question_id']==before_daily['question']['question_id']
            assert daily['question']['answered_today'] is True
            assert daily['profile']['courses'][0]['answered_today']==1
            assert (await req('GET','/api/daily/today'))==daily
            assert (await req('GET','/api/learning/plans/current',1))['plans']==[]
            report['checks'].append('答错入队→SM2评分→重做改对→掌握度.5→计划核销→每日快照更新/一题固定/学生隔离')
            fill=await submit(qfill,'C,X')
            assert fill['do_score']==5
            assert (await submit(qfill,'C,B'))['do_score']==10
            # 判分规则仅来自题库；临时规则夹具验证别名/全角，多余答案不截断。
            async with sessions() as db:
                fill_question=await db.get(Question,qfill)
                old_options=fill_question.question_options
                old_answer=fill_question.question_answer
                fill_question.question_options={'accepted_answers':[['丙'],['乙']]}
                await db.commit()
            try:
                assert (await submit(qfill,'丙,Ｂ'))['do_score']==10
                assert (await submit(qfill,'C,B,额外'))['do_score']==0
                assert (await submit(qfill,'C,B'))['do_score']==10
                async with sessions() as db:
                    fill_question=await db.get(Question,qfill)
                    fill_question.question_answer='后进先出,栈顶'
                    fill_question.question_options={'match_modes':['keyword','keyword']}
                    await db.commit()
                assert (await submit(qfill,'栈采用后进先出的方式,只在栈顶操作'))['do_score']==10
                assert (await submit(qfill,'不是后进先出,栈顶'))['do_score']==5
                assert (await submit(qfill,'先进先出也可能后进先出,栈顶'))['do_score']==5
            finally:
                async with sessions() as db:
                    fill_question=await db.get(Question,qfill)
                    fill_question.question_options=old_options
                    fill_question.question_answer=old_answer
                    await db.commit()
            assert (await submit(qfill,'C,B'))['do_score']==10
            report['checks'].append('真实HTTP填空：题库多答案/全角10分、多余答案0分、规则注入恢复')
            report['checks'].append('真实HTTP规范概念答句10分/否定矛盾首空不得分，原标准恢复')
            point=await req('POST','/api/stuck-points',json={'confirmed':True,'kg_id':fixture['gids'][0],
                'node_name':'栈','description':'原创暂存：出栈顺序困惑','source':'manual'})
            assert point['kg_node_uid']==fixture['uids'][0]
            redo=await req('POST',f"/api/stuck-points/{point['id']}/redo")
            assert q0 in redo['question_ids'] and qother not in redo['question_ids']
            r=await client.patch(f"/api/stuck-points/{point['id']}",headers={'Authorization':'Bearer '+tokens[1]},json={'status':'resolved'})
            assert r.status_code==404
            await req('PATCH',f"/api/stuck-points/{point['id']}",json={'status':'resolved'})
            card=await req('POST','/api/review/cards/generate',json={'kg_node_names':['栈'],'graph_name':fixture['graphs'][0]})
            assert card['created']==['栈']
            async with sessions() as db:
                row=await db.scalar(select(ReviewItem).where(ReviewItem.stu_id==students[0],ReviewItem.target_type=='card'))
                row.card_meta={**row.card_meta,'identity':{**row.card_meta['identity'],'uid':fixture['uids'][1]}}
                await db.commit()
            conflict=await req('POST','/api/review/cards/generate',json={'kg_node_names':['栈'],'graph_name':fixture['graphs'][0]})
            assert conflict['skipped'][0]['reason']=='identity_conflict'
            async with sessions() as db:
                cards=(await db.scalars(select(ReviewItem).where(
                    ReviewItem.stu_id==students[0],ReviewItem.target_type=='card'))).all()
                assert len(cards)==1 and cards[0].card_meta['identity']['uid']==fixture['uids'][1]
            report['checks'].append('填空5→10分/卡点确认UID双写及跨图重做/越权拒绝/解决/闪卡身份冲突')
            async def counts():
                async with engine.connect() as conn:
                    return [await conn.scalar(text('SELECT count(*) FROM '+table)) for table in
                            ('exercise_records','student_knowledge_mastery','review_items')]
            before=await counts()
            r=await client.post('/api/practice/submit',headers={'Authorization':'Bearer '+tokens[0]},json={
                'question_id':qqa,'course_id':cid,'question_type':'Q_A','question_difficulty':1,'do_stu_answer':'后进先出'})
            assert r.status_code==503 and await counts()==before
            recommendation=await req('POST','/api/practice/recommendation/next',json={'course_id':cid})
            assert recommendation['question']['question_id']!=qother
            report['checks'].append('简答上游无评分端点503三表零写入/推荐排除另一图同名题')
            # 仅当前测试学生：注入旧身份账本，真实HTTP作答不得借旧分数改挂。
            fields=('kg_id','kg_node_uid','kg_degree','answered_count','correct_count')
            async with sessions() as db:
                row=await db.scalar(select(StudentKnowledgeMastery).where(
                    StudentKnowledgeMastery.stu_id==students[0],StudentKnowledgeMastery.course_id==cid,
                    StudentKnowledgeMastery.kg_node_name=='栈'))
                original={key:getattr(row,key) for key in fields}
            try:
                for gid,uid in ((fixture['gids'][1],fixture['uids'][0]),
                                (fixture['gids'][0],fixture['uids'][1])):
                    async with sessions() as db:
                        row=await db.get(StudentKnowledgeMastery,(students[0],cid,'栈'))
                        row.kg_id,row.kg_node_uid=gid,uid
                        await db.commit()
                        expected={key:getattr(row,key) for key in fields}
                    assert (await submit(q0,'B'))['do_isTrue'] is False
                    async with sessions() as db:
                        row=await db.get(StudentKnowledgeMastery,(students[0],cid,'栈'))
                        assert {key:getattr(row,key) for key in fields}==expected
            finally:
                async with sessions() as db:
                    row=await db.get(StudentKnowledgeMastery,(students[0],cid,'栈'))
                    for key,value in original.items(): setattr(row,key,value)
                    await db.commit()
            report['checks'].append('真实PG/HTTP：旧图及同图冲突UID账本零加权/零改挂，作答仍有效；测试注入恢复')
            baseline=await counts()
            seen=[]
            for _ in range(len(fixture['qids'])+1):
                result=await req('GET','/api/practice/next-question',params={
                    'course_id':cid,'exclude_question_ids':','.join(map(str,seen))})
                if result['question'] is None:
                    assert result['reason_code']=='session_exhausted'
                    break
                qid=result['question']['question_id']
                assert qid not in seen and qid!=qother
                seen.append(qid)
            else: raise AssertionError('本轮排除失效')
            assert await counts()==baseline
            report['checks'].append('真实HTTP本轮排除无重复/耗尽不回退、统计与三张学习表零写入')
            report.update(passed=True,students=students,fixture=fixture)
            print('暂存真实AGE/HTTP学习闭环通过；原创数据保留，无真实模型或浏览器验收。')
    finally:
        for process in (backend,ai):
            if process is not None:
                process.terminate()
                process.wait(timeout=10)
        for log in logs: log.close()
        await engine.dispose()
        output_base.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


def _safe_cli_path(raw: str) -> str:
    """CLI 传入的读/写路径：显式拒绝含 .. 成分的相对逃逸写法，再 resolve 规范化为绝对路径。

    本工具按设计允许报告输出到仓库外（用户显式指定的任意绝对路径），
    因此校验口径是"禁止 .. 逃逸成分 + 强制绝对路径"，不限制在仓库内。"""
    path = Path(raw)
    if '..' in path.parts:
        raise SystemExit(f'路径不允许包含 .. 成分: {raw!r}')
    if not path.is_absolute():
        raise SystemExit(f'路径必须是绝对路径: {raw!r}')
    return str(path.resolve())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm-stage-database',action='store_true',required=True)
    parser.add_argument('--fixture-manifest',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    args.fixture_manifest=_safe_cli_path(args.fixture_manifest)
    args.output=_safe_cli_path(args.output)
    asyncio.run(check(args))
