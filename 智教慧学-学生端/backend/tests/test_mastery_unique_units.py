"""掌握度多父与层级布局回归：保留展示并集，汇总唯一学习单元。"""
import unittest
import test_mastery_batch  # noqa: F401
from app.services.mastery_service import MasteryService
from types import SimpleNamespace
from unittest.mock import AsyncMock
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery


class UniqueUnitTests(unittest.TestCase):
    def build(self, children, points, degree=None, answers=None, root='root'):
        return MasteryService()._build_chapter_node(
            {'id':root,'name':root},children,points,degree or {'栈':5},answers or {'栈':1},{})

    def test_shared_node_counts_once_but_both_sections_display_it(self):
        a,b={'id':'a','name':'a'},{'id':'b','name':'b'}
        stack,queue={'id':'s','name':'栈'},{'id':'q','name':'队列'}
        result=self.build({'root':[a,b]},{'a':[stack],'b':[stack,queue]})
        self.assertEqual((result['degree'],result['process']),(2.5,.5))
        self.assertEqual([s['knowledge_points'][0]['name'] for s in result['sections']],['栈','栈'])

    def test_unequal_section_sizes_do_not_change_leaf_weight(self):
        a,b={'id':'a','name':'a'},{'id':'b','name':'b'}
        points=[{'id':str(i),'name':name} for i,name in enumerate(('栈','队列','链表'))]
        nested=self.build({'root':[a,b]},{'a':points[:1],'b':points[1:]})
        flat=self.build({}, {'root':points})
        self.assertEqual((nested['degree'],nested['process']),(flat['degree'],flat['process']))
        self.assertEqual((nested['degree'],nested['process']),(1.67,.33))

    def test_duplicate_contains_edges_do_not_add_weight(self):
        stack,queue={'id':'s','name':'栈'},{'id':'q','name':'队列'}
        result=self.build({}, {'root':[stack,stack,queue]})
        self.assertEqual((result['degree'],result['process']),(2.5,.5))

    def test_virtual_leaf_is_unique_learning_unit(self):
        leaf={'id':'leaf','name':'空小节'}
        result=self.build({'root':[leaf,leaf]}, {}, {'空小节':0},{'空小节':1})
        self.assertEqual((result['degree'],result['process']),(0,1))
        self.assertTrue(result['sections'][0]['knowledge_points'][0]['is_virtual'])

    def test_cycle_cut_does_not_invent_virtual_learning_units(self):
        a={'id':'a','name':'a'}
        root={'id':'root','name':'root'}
        stack={'id':'s','name':'栈'}
        result=self.build({'root':[a],'a':[root]}, {'root':[stack]})
        self.assertEqual((result['degree'],result['process']),(5,1))
        self.assertEqual(result['sections'][0]['knowledge_points'],[])


class UniqueCourseSqlTests(unittest.IsolatedAsyncioTestCase):
    async def test_cross_chapter_sharing_and_unequal_chapters_use_unique_units(self):
        engine=create_engine('sqlite:///:memory:')
        for model in (Course,KgGraph,StudentKnowledgeMastery): model.__table__.create(engine)
        try:
            with Session(engine) as session:
                session.add(KgGraph(id=7,graph_name='scope',original_filename='原创'))
                session.add(Course(course_id=1,course_name='数据结构',kg_id=7))
                session.add(StudentKnowledgeMastery(stu_id=1,course_id=1,kg_id=7,
                    kg_node_name='栈',kg_node_uid='stack',kg_degree=5,answered_count=1))
                session.commit()
                db=SimpleNamespace(execute=AsyncMock(side_effect=session.execute))
                nodes=[{'id':name,'name':name,'type':'Chapter'} for name in ('a','b')]+[
                    {'id':'s','name':'栈','uid':'stack','type':'Concept'},
                    {'id':'q','name':'队列','uid':'queue','type':'Concept'}]
                graph={'nodes':nodes,'edges':[{'source':source,'target':target,'relationship_name':'包含'}
                    for source,target in (('a','s'),('b','s'),('b','q'))]}
                result=await MasteryService().get_mastery_hierarchy(1,1,db,graph_data=graph)
                self.assertEqual((result['course_degree'],result['course_process']),(2.5,.5))
                self.assertEqual([c['knowledge_points'][0]['name'] for c in result['chapters']],['栈','栈'])
                graph['edges']=graph['edges'][:1]+graph['edges'][2:]
                result=await MasteryService().get_mastery_hierarchy(1,1,db,graph_data=graph)
                self.assertEqual((result['course_degree'],result['course_process']),(2.5,.5))
        finally:
            engine.dispose()
