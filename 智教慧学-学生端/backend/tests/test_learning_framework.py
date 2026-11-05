"""同一控制器的双专题、实际个人事实与旧任务兼容回归。"""
from pathlib import Path
from copy import deepcopy
import unittest
from unittest.mock import AsyncMock, patch
from sqlalchemy import select, delete
from fastapi import HTTPException
import test_learning_runs as baseline
from app.models import Question, ExerciseRecord, StudentKnowledgeMastery
from app.models.consolidation import UserPreference
from app.models.learning_run import LearningRun, LearningResource, LearningTopic, LearningCatalog
from app.services.learning_catalog import install_catalog
from app.schemas.learning_run import CreateRun, ControlRun
from app.services.learning_topics import resolve_goal, TOPICS
from app.services.learning_evidence import planning_facts
from app.services.stack_resources import install_stack, simulate, PATTERNS


class FrameworkTests(unittest.IsolatedAsyncioTestCase):
    setUp = baseline.LearningRunTests.setUp
    asyncSetUp = baseline.LearningRunTests.asyncSetUp
    key = baseline.LearningRunTests.key
    body = baseline.LearningRunTests.body
    create = baseline.LearningRunTests.create
    current = baseline.LearningRunTests.current
    finish_current = baseline.LearningRunTests.finish_current
    active = baseline.LearningRunTests.active

    async def stack(self, *, verified_grammar=False):
        self.graph_data["nodes"].append(dict(id="stack", name="栈", uid="fixture:stack"))
        q = Question(question_id=500, course_id=10, kg_id=20, kg_node_name="栈", kg_node_uid="fixture:stack", is_public=True,
            question_type="single_choice", question_description=("设元素 1、2、3、4、5 依次进栈（进栈与出栈可交替进行），下列出栈序列中不可能得到的是？"
                if verified_grammar else "设元素1、2、3、4、5依次进栈，下列不可能的出栈序列？"),
            question_options={"A":"4，3，5，2，1", "B":"3，1，4，2，5", "C":"2，3，4，5，1", "D":"1，2，3，4，5"},
            question_answer="B", question_explanation="合成来源说明", question_difficulty=4)
        self.session.add(q)
        self.session.commit()
        source = Path(__file__).resolve().parents[2] / "corpus/数据结构教材.md"
        lesson = source.read_text(encoding="utf-8").split("### 3.1 栈的定义与实现",1)[1].split("### 3.2",1)[0]
        await install_stack(self.db,10,"fixture:stack",lesson,500)
        return await self.service.create(self.db,101,CreateRun(request_id=self.key(),course_id=10,goal="学会栈的入栈出栈顺序",scope="stack.lifo",scope_confirmed=True,minutes=20))

    async def test_second_topic_shares_controller_grading_and_three_variants(self):
        run = await self.stack()
        self.assertEqual(run["status"],"awaiting_confirmation",run)
        self.assertEqual(len(run["proposal"]["activities"]),5)
        self.assertEqual(run["completion_policy"]["required_distinct_new_variants"],3)
        run = await self.service.control(self.db,101,run["id"],ControlRun(**self.body(run).model_dump(),action="confirm",decision_id=run["proposal"]["decision_id"]))
        for _ in range(5):
            run = await self.finish_current(run)
        self.assertEqual((run["status"],run["independent_passed"]),("completed",3))
        self.assertEqual(self.session.get(StudentKnowledgeMastery,(101,10,"栈")).answered_count,4)
        self.assertEqual(len({p for p in PATTERNS}),len(PATTERNS))
        self.assertTrue(all(sorted(simulate(p)) == list(range(1,len(simulate(p))+1)) for p in PATTERNS))

    async def test_stack_help_does_not_satisfy_verification_and_replaces(self):
        run = await self.stack()
        run = await self.service.control(self.db,101,run["id"],ControlRun(**self.body(run).model_dump(),action="confirm",decision_id=run["proposal"]["decision_id"]))
        run = await self.finish_current(await self.finish_current(run))
        run = await self.finish_current(run,help_used=True)
        self.assertEqual(run["independent_passed"],0)
        for _ in range(3):
            run = await self.finish_current(run)
        self.assertEqual((run["status"],run["independent_passed"]),("completed",3))

    async def test_topics_can_be_installed_in_reverse_order_without_rebinding(self):
        for model in (LearningResource, LearningTopic, LearningCatalog):
            self.session.execute(delete(model))
        self.session.commit()
        stack=await self.stack()
        await install_catalog(self.db,10,"fixture:node")
        self.assertEqual(self.session.get(LearningTopic,(10,"stack.lifo")).node_uid,"fixture:stack")
        self.assertEqual(self.session.get(LearningTopic,(10,"binary_tree.inorder")).node_uid,"fixture:node")
        adopted=await self.service.control(self.db,101,stack["id"],ControlRun(**self.body(stack).model_dump(),action="confirm",decision_id=stack["proposal"]["decision_id"]))
        self.assertEqual(adopted["status"],"active")

    async def test_normal_ledger_change_invalidates_proposal_without_counter_change(self):
        run = await self.create()
        q=Question(course_id=10,kg_id=20,kg_node_name="中序遍历",kg_node_uid="fixture:node",is_public=True,question_type="single_choice",question_description="合成历史",question_answer="A",question_difficulty=2)
        self.session.add(q);self.session.flush()
        self.session.add(ExerciseRecord(question_id=q.question_id,stu_id=101,course_id=10,kg_id=20,kg_node_name="中序遍历",question_type="single_choice",do_stu_answer="A",do_isTrue=True,assisted=False,do_score=10))
        self.session.commit()
        with self.assertRaises(HTTPException) as caught:
            await self.service.control(self.db,101,run["id"],ControlRun(**self.body(run).model_dump(),action="confirm",decision_id=run["proposal"]["decision_id"]))
        self.assertEqual(caught.exception.status_code,409)
        row=self.session.get(LearningRun,run["id"])
        facts,_=await planning_facts(self.db,row,True)
        self.assertTrue(any("正确1条" in f["text"] for f in facts))
        facts_other,_=await planning_facts(self.db, type("Run",(),dict(stu_id=102,course_id=10,kg_id=20,node_name=row.node_name,node_uid=row.node_uid))(),True)
        self.assertTrue(any(f["id"]=="personal:cold_start" for f in facts_other))

    async def test_disabled_personalization_does_not_query_records(self):
        run=await self.create()
        row=self.session.get(LearningRun,run["id"])
        original=self.db.execute
        self.db.execute=AsyncMock(side_effect=AssertionError("关闭个性化不得读取作答"))
        facts,_=await planning_facts(self.db,row,False)
        self.assertFalse(any(f["id"].startswith("personal:") for f in facts))
        self.db.execute=original

    async def test_fabricated_evidence_cannot_be_adopted(self):
        run=await self.create()
        row=self.session.get(LearningRun,run["id"])
        row.proposal={**row.proposal,"evidence_ids":["personal:invented"]}
        self.session.commit()
        with self.assertRaises(HTTPException):
            await self.service.control(self.db,101,run["id"],ControlRun(**self.body(run).model_dump(),action="confirm",decision_id=run["proposal"]["decision_id"]))

    async def test_legacy_v01_task_can_confirm_and_complete(self):
        run=await self.create()
        row=self.session.get(LearningRun,run["id"])
        payload=deepcopy(row.planning_input)
        old_policy={"required_distinct_new_trees":2,"require_unassisted":True}
        payload["model_input"]["schema_version"]="learning-planning-model.v0.1"
        payload["context"]["completion_policy"]=old_policy
        row.planning_input=dict(payload)
        row.proposal={**row.proposal,"schema_version":"learning-planning-model.v0.1","completion_policy":old_policy}
        self.session.commit()
        run=await self.service.control(self.db,101,run["id"],ControlRun(**self.body(run).model_dump(),action="confirm",decision_id=run["proposal"]["decision_id"]))
        for _ in range(4):run=await self.finish_current(run)
        self.assertEqual(run["status"],"completed")
        self.assertEqual(run["completion_policy"],old_policy)

    async def test_policy_updates_do_not_lower_adopted_task_requirements(self):
        active=await self.active()
        waiting=await self.create(102)
        changed={**TOPICS["binary_tree.inorder"]["policy"],"required_distinct_new_variants":1,"revision":"changed:v3"}
        with patch.dict(TOPICS["binary_tree.inorder"],{"policy":changed}):
            with self.assertRaises(HTTPException):
                await self.service.control(self.db,102,waiting["id"],ControlRun(**self.body(waiting).model_dump(),action="confirm",decision_id=waiting["proposal"]["decision_id"]))
            self.session.rollback()
            for _ in range(3):
                active=await self.finish_current(active)
            self.assertEqual((active["status"],active["independent_passed"]),("active",1))
            self.assertEqual(active["completion_policy"]["required_distinct_new_variants"],2)
            active=await self.finish_current(active)
            self.assertEqual(active["status"],"completed")

    async def test_goal_resolution_enforces_course_visibility_and_current_uid(self):
        from app.api.learning_runs import resolve
        from app.schemas.learning_run import ResolveGoal
        result=await resolve(ResolveGoal(course_id=10,goal="中序遍历"),{"id":101},self.db)
        self.assertEqual(result["status"],"resolved")
        self.graph_data["nodes"][0]["uid"]="changed"
        with self.assertRaises(HTTPException):
            await resolve(ResolveGoal(course_id=10,goal="中序遍历"),{"id":101},self.db)
        from app.models import Course
        course=self.session.get(Course,10)
        course.owner_id,course.is_public=101,False
        self.session.commit()
        with self.assertRaises(HTTPException) as caught:
            await resolve(ResolveGoal(course_id=10,goal="中序遍历"),{"id":102},self.db)
        self.assertEqual(caught.exception.status_code,404)

    def test_goal_resolution_is_bounded_and_ambiguous_goals_need_confirmation(self):
        available=[dict(scope="binary_tree.inorder"),dict(scope="stack.lifo")]
        self.assertEqual(resolve_goal("我想弄懂栈的入栈出栈",available)["status"],"resolved")
        for goal in ("我想学数据结构","栈和中序遍历","学链栈","队列的出队","中序线索树"):
            self.assertEqual(resolve_goal(goal,available)["status"],"needs_clarification",goal)
        self.assertEqual(resolve_goal("中序遍历",[])["status"],"needs_resources")
