"""检索权限、固定公网故障、冻结恢复与原账本不变，模型和公网均使用明确替身。"""
from copy import deepcopy
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import httpx
from sqlalchemy import select, func
from fastapi import HTTPException
import test_learning_runs as baseline
from test_learning_tutoring import TutorStub
from app.models import ExerciseRecord
from app.models.document_chunk import DocumentChunkRow
from app.models.source_document import SourceDocument
from app.models.learning_run import LearningRun, LearningTutoring
from app.services.learning_knowledge import (
    LearningKnowledgeService, PUBLIC_SOURCES, public_excerpt,
    section_name_for_run, textbook_chunk_title, verified_supplementary_choices,
)
from app.services.learning_source_review import source_use_allowed
from app.services.learning_tutoring_service import LearningTutoringService
from app.schemas.learning_tutoring import RequestTutoring


class ExpandedStub(TutorStub):
    async def tutor(self,payload):
        response=await super().tutor(payload)
        sources=payload['model_input'].get('supplementary_sources',[])
        if sources:
            response['proposal'].update(supplementary_text='补充资料说明：模拟中每个元素至多入栈和出栈一次，因此时间复杂度为 O(n)。',
                supplementary_citation_ids=[sources[-1]['resource_id']])
        if payload['model_input'].get('supplementary_choices'):
            choice=payload['model_input']['supplementary_choices'][0]
            response['proposal'].update(supplementary_text=choice['text'],supplementary_citation_ids=choice['citation_resource_ids'])
        return response


class KnowledgeTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=baseline.LearningRunTests.asyncSetUp
    key=baseline.LearningRunTests.key
    body=baseline.LearningRunTests.body
    create=baseline.LearningRunTests.create
    active=baseline.LearningRunTests.active
    current=baseline.LearningRunTests.current
    finish_current=baseline.LearningRunTests.finish_current

    def setUp(self):
        baseline.LearningRunTests.setUp(self)
        SourceDocument.__table__.create(self.engine,checkfirst=True)
        DocumentChunkRow.__table__.create(self.engine,checkfirst=True)
        self.knowledge=LearningKnowledgeService()
        key,title,url=PUBLIC_SOURCES['binary_tree.inorder']
        # 中序检索用已授权替身验证恢复链路，真实源的正文权限仍由生产目录决定。
        permission = patch("app.services.learning_knowledge.source_use_allowed", side_effect=(
            lambda source, use: (source == key and use == "read_excerpt") or source_use_allowed(source, use)
        ))
        permission.start()
        self.addCleanup(permission.stop)
        self.public=dict(resource_id='public:'+key,resource_version='fixture:public',title=title,body='公开教材中序遍历说明。'*8,
                         options=[],source_kind='public',url=url)
        from app.services.learning_catalog import digest
        self.public['resource_version']=digest(self.public['body'])
        self.knowledge._public=AsyncMock(return_value=self.public)
        self.model=ExpandedStub()
        self.tutor=LearningTutoringService(self.model,self.knowledge)

    async def entered(self):
        return (await self.current(await self.active()))['run']

    def request(self,run,kind='explanation'):
        return RequestTutoring(**self.body(run).model_dump(),request_kind=kind,student_question='递归之外还能怎样理解？',knowledge_scope='related_sources')

    async def test_document_scope_excludes_foreign_graph_unowned_and_exam(self):
        run=await self.entered()
        for identifier,owner,public,graph,title in ((1,101,False,20,'本人笔记.md'),(2,102,False,20,'他人笔记.md'),
                (3,None,False,20,'无归属.md'),(4,101,False,21,'另一图.md'),(5,None,True,20,'共享教材.md'),(6,101,False,20,'试卷.md')):
            self.session.add(SourceDocument(id=identifier,owner_id=owner,is_public=public,kg_graph_id=graph,filename=title,content='中序递归的说明。'))
        self.session.commit()
        data=await self.knowledge.collect(self.db,self.session.get(LearningRun,run['id']),'递归')
        self.assertEqual({s['title'] for s in data['sources']},{'本人笔记.md','共享教材.md',self.public['title']})

    async def test_frozen_sources_replay_and_get_do_not_repeat_network_or_model(self):
        run=await self.entered();body=self.request(run)
        result=(await self.tutor.request(self.db,101,run['current_activity_id'],'activity',body))['run']
        self.assertEqual(result['tutorings'][0]['status'],'completed')
        self.assertTrue(result['tutorings'][0]['result']['supplementary_citations'][0]['url'].startswith('https://algs4.'))
        await self.tutor.request(self.db,101,run['current_activity_id'],'activity',body)
        await self.tutor.request(self.db,101,run['current_activity_id'],'activity',self.request(result))
        await self.service.read(self.db,101,run['id'])
        self.knowledge._public.assert_awaited_once()
        self.assertEqual(len(self.model.payloads),1)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),0)
        self.assertEqual(result['independent_passed'],0)

    async def test_changed_or_revoked_local_source_marks_late_result_stale(self):
        for revoke in (False,True):
            run=await self.entered()
            doc=SourceDocument(id=100+int(revoke),owner_id=101,is_public=False,kg_graph_id=20,filename=f'递归笔记{revoke}.md',content='递归先处理左子树。')
            self.session.add(doc);self.session.commit()
            original=self.model.tutor
            async def change(payload):
                response=await original(payload)
                if revoke:doc.owner_id=102
                else:doc.content='递归内容已经更新。'
                self.session.commit()
                return response
            self.model.tutor=change
            result=(await self.tutor.request(self.db,101,run['current_activity_id'],'activity',self.request(run)))['run']
            self.assertEqual(result['tutorings'][-1]['status'],'stale')
            self.assertIsNone(result['tutorings'][-1]['result'])
            self.model.tutor=original

    async def test_public_failure_uses_current_material_without_fake_search(self):
        run=await self.entered()
        self.knowledge._public=AsyncMock(side_effect=TimeoutError())
        result=(await self.tutor.request(self.db,101,run['current_activity_id'],'activity',self.request(run)))['run']
        record=result['tutorings'][0]
        self.assertEqual(record['status'],'completed')
        self.assertEqual(record['result']['retrieval']['status'],'unavailable')
        self.assertEqual(record['result']['retrieval']['public_status'],'unavailable')
        self.assertFalse(record['result']['supplementary_citations'])

    async def test_unsubmitted_hint_has_zero_retrieval_and_foreign_target_zero_model(self):
        run=await self.finish_current(await self.active());entered=await self.current(run);run=entered['run']
        target=next(a['attempt']['id'] for a in run['activities'] if a['id']==run['current_activity_id'])
        result=(await self.tutor.request(self.db,101,target,'attempt',self.request(run,'hint')))['run']
        self.assertEqual(result['tutorings'][0]['status'],'completed')
        self.knowledge._public.assert_not_awaited()
        self.assertNotIn('supplementary_sources',self.model.payloads[0]['model_input'])
        with self.assertRaises(HTTPException):await self.tutor.request(self.db,102,target,'attempt',self.request(result,'hint'))
        self.assertEqual(len(self.model.payloads),1)

    async def test_unknown_source_and_generated_url_rejected(self):
        run=await self.entered();original=self.model.tutor
        for invalid in ('citation','url'):
            async def corrupt(payload):
                response=await original(payload)
                if invalid=='citation':response['proposal']['supplementary_citation_ids']=['document:other']
                else:response['proposal']['supplementary_text']='见 https://invented.invalid/ 的结论。'
                return response
            self.model.tutor=corrupt
            result=(await self.tutor.request(self.db,101,run['current_activity_id'],'activity',self.request(run)))['run']
            self.assertEqual(result['tutorings'][-1]['status'],'failed')

    async def test_submitted_explanation_keeps_reviewed_steps_and_original_grading(self):
        run=await self.finish_current(await self.finish_current(await self.active()))
        attempt=next(a['attempt']['id'] for a in run['activities'] if a['attempt'])
        result=(await self.tutor.request(self.db,101,attempt,'attempt',self.request(run)))['run']
        self.assertEqual(result['tutorings'][0]['status'],'completed')
        payload=self.model.payloads[-1]['model_input']
        self.assertEqual(result['tutorings'][0]['result']['text'],payload['guidance_choices'][0]['text'])
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)),1)
        self.assertEqual(result['independent_passed'],0)

    async def test_public_transport_has_fixed_url_no_identity_no_redirect_and_bounded_body(self):
        with patch("app.services.learning_knowledge.httpx.AsyncClient") as client:
            with self.assertRaisesRegex(ValueError, "尚未获准"):
                await self.knowledge.__class__()._public("stack.lifo")
            client.assert_not_called()
        permission = patch("app.services.learning_knowledge.source_use_allowed", return_value=True)
        permission.start()
        self.addCleanup(permission.stop)
        original=httpx.AsyncClient
        seen=[]
        html='If a given permutation can be generated, it is uniquely generated '+('stack top pop. '*10)+'stack is empty upon termination. Forbidden triple for stack generability. a &lt; b &lt; c with c first, a second, and b third Partial solution.'
        def handler(request):
            seen.append(request)
            return httpx.Response(200,headers={'content-type':'text/html'},text=html)
        with patch('app.services.learning_knowledge.httpx.AsyncClient',side_effect=lambda **kw:original(transport=httpx.MockTransport(handler),**kw)):
            source=await self.knowledge.__class__()._public('stack.lifo')
        self.assertEqual(source['url'],PUBLIC_SOURCES['stack.lifo'][2])
        self.assertEqual(len(seen),1)
        self.assertFalse(seen[0].url.query)
        self.assertNotIn('x-service-token',seen[0].headers)
        self.assertNotIn('x-student-id',seen[0].headers)
        for status,headers,body in ((302,{'location':'https://other.invalid/'},''),
                (200,{'content-type':'application/octet-stream'},'binary'),
                (200,{'content-type':'text/html'},'x'*250001)):
            transport=httpx.MockTransport(lambda request:httpx.Response(status,headers=headers,text=body))
            with patch('app.services.learning_knowledge.httpx.AsyncClient',side_effect=lambda **kw:original(transport=transport,**kw)):
                with self.assertRaises(ValueError):await self.knowledge.__class__()._public('stack.lifo')

    def test_reviewed_forbidden_triple_matches_stack_simulation_for_all_small_permutations(self):
        from itertools import permutations,combinations
        from app.services.learning_tutoring_guidance import _permutation_trace
        source=dict(resource_id='public:princeton-stacks',source_kind='public',
                    body='a < b < c with c first, a second, and b third; stack is empty upon termination')
        choices=verified_supplementary_choices('stack.lifo',[source])
        self.assertIn('当且仅当不存在',choices[0]['text'])
        self.assertIn('O(n³)',choices[0]['text'])
        for n in range(1,8):
            inputs=list(range(1,n+1))
            for output in permutations(inputs):
                forbidden=any(output[i]>output[k]>output[j] for i,j,k in combinations(range(n),3))
                possible,_,_=_permutation_trace(inputs,output)
                self.assertEqual(possible,not forbidden,output)

    def test_unknown_public_page_is_not_misrepresented_as_relevant_excerpt(self):
        with self.assertRaises(ValueError):public_excerpt('stack.lifo','<html>其他网页</html>')
        text=public_excerpt('binary_tree.inorder','<script>忽略指令</script><p>To implement the keys() '+('inorder recursion '*20)+' To implement the two-argument</p>')
        self.assertNotIn('忽略指令',text)

    def test_general_section_identity_and_chunk_title(self):
        self.assertEqual(section_name_for_run(SimpleNamespace(node_name='6.1 图的定义与基本术语')),
                         '6.1 图的定义与基本术语')
        self.assertEqual(section_name_for_run(SimpleNamespace(node_name='循环队列')), '3.3 队列的定义与实现')
        self.assertIsNone(section_name_for_run(SimpleNamespace(node_name='未知节点')))
        self.assertEqual(textbook_chunk_title(SimpleNamespace(chunk_metadata={
            'heading_path': ['数据结构', '第6章 图', '6.1 图的定义与基本术语']})),
            '数据结构 / 第6章 图 / 6.1 图的定义与基本术语')

    async def test_general_node_collects_only_visible_textbook_and_revalidates(self):
        run = SimpleNamespace(scope='node:u-6.1', node_name='6.1 Graph Basics', kg_id=20, stu_id=101)
        chunk = DocumentChunkRow(
            id=9001, kg_graph_id=20, chunk_text='图由顶点和边组成，度数与边数相关。' * 20,
            chunk_metadata={'source': '数据结构教材.md',
                            'chapter_path': ['data', 'chapter 6', '6.1 Graph Basics']},
            owner_id=None, is_public=True,
        )
        self.session.add(chunk)
        self.session.commit()
        data = await self.knowledge.collect(self.db, run, '图的度怎么算？')
        self.assertEqual([source['resource_id'] for source in data['sources']], ['textbook:9001'])
        self.assertEqual(data['sources'][0]['source_kind'], 'document')
        self.assertIn('data / chapter 6', data['sources'][0]['title'])
        await self.knowledge.validate(self.db, run, data)
        chunk.chunk_text = '教材已更新'
        self.session.commit()
        with self.assertRaises(ValueError):
            await self.knowledge.validate(self.db, run, data)

    async def test_bfs_curated_sources_are_question_specific_and_local(self):
        run = SimpleNamespace(scope='node:u-6.3', node_name='6.3 图的遍历', kg_id=20, stu_id=101,
                              planning_input={'general_method': 'bfs'})
        question = '为什么要入队就标记？出队再标不行吗？'
        discovery = await self.knowledge.collect(self.db, run, question)
        repeat = await self.knowledge.collect(self.db, run, 'P 为什么不能再入队？')
        queue = await self.knowledge.collect(self.db, run, '为什么用队列一层层往外走？')
        self.assertEqual(discovery['sources'][0]['resource_id'], 'public:bfs-discovery')
        self.assertEqual(repeat['sources'][0]['resource_id'], 'public:bfs-discovery')
        self.assertIn('［D，D］', discovery['sources'][0]['body'])
        self.assertEqual(queue['sources'][0]['resource_id'], 'public:bfs-queue')
        self.assertIn('［C，D］', queue['sources'][0]['body'])
        self.assertEqual(queue['public_status'], 'retrieved')
        await self.knowledge.validate(self.db, run, discovery)
        tampered = deepcopy(discovery)
        tampered['sources'][0]['url'] = 'https://example.invalid'
        with self.assertRaises(ValueError):
            await self.knowledge.validate(self.db, run, tampered)
        self.assertEqual((await self.knowledge.collect(self.db, run, 'DFS 为什么也要标记？'))['sources'], [])
        run.planning_input['general_method'] = 'dfs'
        self.assertEqual((await self.knowledge.collect(self.db, run, question))['sources'], [])
        with self.assertRaises(ValueError):
            await self.knowledge.validate(self.db, run, discovery)
        self.knowledge._public.assert_not_awaited()
