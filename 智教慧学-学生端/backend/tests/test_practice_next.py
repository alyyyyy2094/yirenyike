"""刷题流抽题（get_next_question）回归：未做优先/错题重现/按来源试卷过滤。不用本机业务数据。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import httpx

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.question import Question
from app.services.practice_service import PracticeService
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    Course.__table__.create(engine)
    Question.__table__.create(engine)
    ExerciseRecord.__table__.create(engine)
    return engine


def make_db(engine):
    session = Session(engine)
    # service 会 db.execute/commit/refresh：代理到真实 session（同 test_exam 模式）
    db = SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
        flush=AsyncMock(side_effect=session.flush),
        refresh=AsyncMock(side_effect=session.refresh),
    )
    return session, db


def add_question(session, source_paper_id=None):
    q = Question(is_public=True,
        question_description="题干",
        question_answer="A",
        question_type="single_choice",
        question_difficulty=2,
        course_id=1,
        source_paper_id=source_paper_id,
    )
    session.add(q)
    session.commit()
    return q


def add_record(session, question_id, is_true, score=None, student=7, course=1, graph=None, node=None):
    session.add(ExerciseRecord(
        question_id=question_id, stu_id=student, course_id=course,
        kg_id=graph, kg_node_name=node, do_stu_answer="A", do_isTrue=is_true, do_score=score,
    ))
    session.commit()


class NextQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def test_goal_prefers_easy_after_round_exclusion_without_hiding_hard(self):
        self.q2.question_difficulty = 1
        self.q3.question_difficulty = 4
        self.session.commit()
        service = PracticeService()
        result = await service.get_next_question(7, 1, self.db, source_paper_id=1, prefer_easy=True)
        self.assertEqual(result['question'].question_id, self.q2.question_id)
        self.assertEqual(result['stats']['total'], 3)
        result = await service.get_next_question(7, 1, self.db, source_paper_id=1, prefer_easy=True,
                                                 exclude_question_ids=[self.q2.question_id])
        self.assertEqual(result['question'].question_id, self.q3.question_id)

    async def test_easy_preference_keeps_four_tiers_and_free_practice_random_pool(self):
        self.q2.question_difficulty = 5
        self.q3.question_difficulty = 1
        self.session.commit()
        add_record(self.session, self.q3.question_id, False)
        service = PracticeService()
        result = await service.get_next_question(7, 1, self.db, source_paper_id=1, prefer_easy=True)
        self.assertEqual(result['question'].question_id, self.q2.question_id)
        self.assertEqual(result['stats']['served_tier'], 'untouched')
        # 自由练习仍把同档全部候选交给随机选择，不隐式变成低难度模式。
        with patch('app.services.practice_service.random.choice', side_effect=lambda pool: pool[-1]) as choose:
            await service.get_next_question(8, 1, self.db, source_paper_id=1)
            self.assertEqual({q.question_id for q in choose.call_args.args[0]},
                             {self.q1.question_id, self.q2.question_id, self.q3.question_id})

    async def test_http_easy_preference_is_opt_in(self):
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {'id': 7, 'user_type': 'student'}
        self.q2.question_difficulty = 4
        self.q3.question_difficulty = 1
        self.session.commit()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.get('/api/practice/next-question', params={
                'course_id': 1, 'source_paper_id': 1, 'prefer_easy': True})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['question']['question_id'], self.q3.question_id)
            self.assertEqual((await client.get('/api/practice/next-question', params={
                'course_id': 1, 'prefer_easy': 'invalid'})).status_code, 422)

    async def test_round_exclusions_never_fall_back_and_keep_stats(self):
        service=PracticeService()
        seen=[]
        for _ in range(2):
            result=await service.get_next_question(7,1,self.db,source_paper_id=1,exclude_question_ids=seen)
            qid=result['question'].question_id
            self.assertNotIn(qid,seen)
            seen.append(qid)
        result=await service.get_next_question(7,1,self.db,source_paper_id=1,exclude_question_ids=seen)
        self.assertIsNone(result['question'])
        self.assertEqual(result['reason_code'],'session_exhausted')
        self.assertEqual(result['stats']['untouched'],2)
        self.assertEqual(self.session.query(ExerciseRecord).filter(ExerciseRecord.question_id.in_(seen)).count(),0)

    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session, self.db = make_db(self.engine)
        self.session.add(Course(is_public=True, course_id=1, course_name="数据结构"))
        self.session.commit()
        # 卷A 3 题（q1 已做对）、卷B 2 题（q4 做错过）、卷C 1 题（已做对）、题库散题 2 题
        self.q1 = add_question(self.session, source_paper_id=1)
        self.q2 = add_question(self.session, source_paper_id=1)
        self.q3 = add_question(self.session, source_paper_id=1)
        self.q4 = add_question(self.session, source_paper_id=2)
        self.q5 = add_question(self.session, source_paper_id=2)
        self.q6 = add_question(self.session, source_paper_id=3)
        self.q7 = add_question(self.session)
        self.q8 = add_question(self.session)
        add_record(self.session, self.q1.question_id, True)
        add_record(self.session, self.q4.question_id, False)
        add_record(self.session, self.q6.question_id, True)

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()

    async def test_paper_scope_filters_pool_and_stats(self):
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=1)
        self.assertEqual(result["stats"]["total"], 3)
        self.assertEqual(result["stats"]["untouched"], 2)
        self.assertEqual(result["stats"]["done_right"], 1)
        self.assertEqual(result["stats"]["wrong"], 0)
        self.assertIsNotNone(result["question"])
        self.assertIn(result["question"].question_id, {self.q2.question_id, self.q3.question_id})

    async def test_paper_scope_prefers_untouched(self):
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=2)
        self.assertEqual(result["stats"]["total"], 2)
        self.assertEqual(result["stats"]["untouched"], 1)
        self.assertEqual(result["stats"]["wrong"], 1)
        # 未做优先：抽中的是没做过的 q5
        self.assertEqual(result["question"].question_id, self.q5.question_id)

    async def test_exhausted_paper_returns_none(self):
        # 卷C 唯一一题已做对：未做/错题池皆空 → question 为 None（前端显示刷完汇总）
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=3)
        self.assertEqual(result["stats"]["total"], 1)
        self.assertEqual(result["stats"]["done_right"], 1)
        self.assertIsNone(result["question"])

    async def test_no_paper_scope_keeps_whole_course(self):
        result = await PracticeService().get_next_question(7, 1, self.db)
        self.assertEqual(result["stats"]["total"], 8)

    async def test_score_boundary_and_ungraded_have_consistent_stats(self):
        self.q2.question_type = "Fill_blanks"
        self.q3.question_type = "Q_A"
        self.session.commit()
        add_record(self.session, self.q2.question_id, None, score=5.9)
        add_record(self.session, self.q3.question_id, None, score=6)
        add_record(self.session, self.q5.question_id, None)
        service = PracticeService()
        status = await service.get_question_status(7, 1, self.db)
        self.assertEqual(status[self.q2.question_id], "wrong")
        self.assertEqual(status[self.q3.question_id], "right")
        self.assertNotIn(self.q5.question_id, status)
        result = await service.get_next_question(7, 1, self.db, source_paper_id=1)
        self.assertEqual(result["stats"]["total"], 3)
        self.assertEqual(result["stats"]["untouched"], 0)
        self.assertEqual(result["stats"]["wrong"], 1)
        self.assertEqual(result["stats"]["skipped"], 0)
        self.assertEqual(result["stats"]["done_right"], 2)
        self.assertEqual(result["stats"]["served_tier"], "wrong")
        self.assertEqual(result["question"].question_id, self.q2.question_id)
        excluded = await service.get_next_question(7, 1, self.db, source_paper_id=1,
                                                   exclude_question_id=self.q2.question_id)
        self.assertIsNone(excluded["question"])
        self.assertEqual(excluded["stats"]["wrong"], 1)
        self.db.commit.assert_not_awaited()

    async def test_retake_latest_result_and_other_student_isolation(self):
        add_record(self.session, self.q1.question_id, False)
        add_record(self.session, self.q4.question_id, None, score=6)
        add_record(self.session, self.q6.question_id, None)
        status = await PracticeService().get_question_status(7, 1, self.db)
        self.assertEqual(status[self.q1.question_id], "wrong")
        self.assertEqual(status[self.q4.question_id], "right")
        self.assertNotIn(self.q6.question_id, status)
        add_record(self.session, self.q1.question_id, True, student=8)
        self.assertEqual((await PracticeService().get_question_status(7, 1, self.db))[self.q1.question_id], "wrong")
        result = await PracticeService().get_next_question(8, 1, self.db)
        self.assertEqual(result["stats"]["total"], 8)
        self.assertEqual(result["stats"]["untouched"], 7)
        self.assertEqual(result["stats"]["done_right"], 1)

    async def test_latest_identity_mismatch_never_uses_older_grade(self):
        for mismatch in ({"course": 2}, {"graph": 12}, {"node": "另一知识点"}):
            with self.subTest(mismatch=mismatch):
                add_record(self.session, self.q1.question_id, True)
                add_record(self.session, self.q1.question_id, False, **mismatch)
                status = await PracticeService().get_question_status(7, 1, self.db)
                self.assertNotIn(self.q1.question_id, status)
                result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=1)
                self.assertEqual(result["stats"]["untouched"], 3)

    async def test_current_graph_scope_and_filters_apply_to_pool_and_counts(self):
        self.session.get(Course, 1).kg_id = 12
        for q in (self.q1, self.q2, self.q3):
            q.kg_id = 12
            q.kg_node_name = "栈"
        self.q4.kg_id = 14
        self.q4.kg_node_name = "栈"
        self.session.commit()
        add_record(self.session, self.q1.question_id, True, graph=12, node="栈")
        add_record(self.session, self.q2.question_id, False, graph=14, node="栈")
        service = PracticeService()
        self.assertEqual(await service.get_question_status(7, 1, self.db), {self.q1.question_id: "right"})
        result = await service.get_next_question(7, 1, self.db, kg_node_names=["栈"], source_paper_id=1,
                                                 exclude_question_id=self.q2.question_id)
        self.assertEqual(result["stats"]["total"], 3)
        self.assertEqual(result["stats"]["untouched"], 2)
        self.assertEqual(result["stats"]["done_right"], 1)
        self.assertEqual(result["stats"]["served_tier"], "untouched")
        self.assertEqual(result["question"].question_id, self.q3.question_id)
        result = await service.get_next_question(7, 1, self.db, source_paper_id=2)
        self.assertEqual(result["stats"]["total"], 0)
        self.assertIsNone(result["question"])

    async def test_http_requires_login_and_rejects_invalid_ids(self):
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for path in ("/api/practice/next-question", "/api/practice/question-status"):
                response = await client.get(path, params={"course_id": 1})
                self.assertIn(response.status_code, (401, 403))
                response = await client.get(path, params={"course_id": 1},
                                            headers={"Authorization": "Bearer invalid"})
                self.assertEqual(response.status_code, 401)
            app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
            for path in ("/api/practice/next-question", "/api/practice/question-status"):
                self.assertEqual((await client.get(path, params={"course_id": 0})).status_code, 422)
                self.assertEqual((await client.get(path, params={"course_id": 999})).status_code, 404)
            for param in ("source_paper_id", "exclude_question_id"):
                self.assertEqual((await client.get("/api/practice/next-question",
                    params={"course_id": 1, param: 0})).status_code, 422)
            for value in ('0','-1','1,','1.5','１','1,' * 1001,'9' * 5000):
                self.assertEqual((await client.get('/api/practice/next-question',
                    params={'course_id':1,'exclude_question_ids':value})).status_code,422)
            excluded=f'{self.q2.question_id},{self.q3.question_id}'
            result=await client.get('/api/practice/next-question',params={
                'course_id':1,'source_paper_id':1,'exclude_question_ids':excluded})
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['reason_code'],'session_exhausted')
            self.assertIsNone(result.json()['question'])

    async def test_http_score_grade_and_student_context(self):
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        add_record(self.session, self.q2.question_id, None, score=0)
        add_record(self.session, self.q3.question_id, None, score=10)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            params = {"course_id": 1, "source_paper_id": 1, "student_id": 8}
            result = await client.get("/api/practice/next-question", params=params)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["question"]["question_id"], self.q2.question_id)
            status = await client.get("/api/practice/question-status", params=params)
            self.assertEqual(status.json()["status"][str(self.q3.question_id)], "right")
            app.dependency_overrides[get_current_user] = lambda: {"id": 8, "user_type": "student"}
            result = await client.get("/api/practice/next-question", params=params)
            self.assertEqual(result.json()["stats"]["untouched"], 3)
            self.assertEqual((await client.get("/api/practice/question-status", params=params)).json(), {"status": {}})


class SkipSinkTests(unittest.IsolatedAsyncioTestCase):
    """跳过沉底立项（2026-10-12）：跳过落痕 → 独立沉底档 + 会话去重。"""

    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session, self.db = make_db(self.engine)
        self.session.add(Course(is_public=True, course_id=1, course_name="数据结构"))
        self.session.commit()
        self.q1 = add_question(self.session)
        self.q2 = add_question(self.session)
        self.q3 = add_question(self.session)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_skip_lands_ungraded_row_and_status(self):
        await PracticeService().skip_question(7, self.q1.question_id, self.db)
        row = self.session.query(ExerciseRecord).filter_by(stu_id=7).one()
        self.assertEqual(row.do_stu_answer, "__skipped__")
        self.assertIsNone(row.do_isTrue)
        self.assertIsNone(row.do_score)
        status = await PracticeService().get_question_status(7, 1, self.db)
        self.assertEqual(status[self.q1.question_id], "skipped")

    async def test_skipped_sinks_below_untouched_and_wrong(self):
        await PracticeService().skip_question(7, self.q1.question_id, self.db)
        add_record(self.session, self.q2.question_id, False)  # 做错
        # 未做（q3）仍在 → 优先于错题与跳过
        result = await PracticeService().get_next_question(7, 1, self.db)
        self.assertEqual(result["question"].question_id, self.q3.question_id)
        self.assertEqual(result["stats"]["served_tier"], "untouched")
        # 未做被本轮排除 → 落到错题档；错题也排除 → 落到跳过档（沉底语义）
        result = await PracticeService().get_next_question(
            7, 1, self.db, exclude_question_ids=[self.q3.question_id, self.q2.question_id])
        self.assertEqual(result["question"].question_id, self.q1.question_id)
        self.assertEqual(result["stats"]["served_tier"], "skipped")

    async def test_answer_after_skip_leaves_skip_pool(self):
        await PracticeService().skip_question(7, self.q1.question_id, self.db)
        add_record(self.session, self.q1.question_id, True)  # 跳过后重做答对
        status = await PracticeService().get_question_status(7, 1, self.db)
        self.assertEqual(status[self.q1.question_id], "right")
        result = await PracticeService().get_next_question(7, 1, self.db)
        self.assertNotEqual(result["stats"]["skipped"], 1)
        self.assertEqual(result["stats"]["untouched"], 2)

    async def test_skip_then_wrong_returns_to_wrong_tier(self):
        add_record(self.session, self.q1.question_id, True)
        await PracticeService().skip_question(7, self.q1.question_id, self.db)
        add_record(self.session, self.q1.question_id, False)  # 最新一次交互是答错
        status = await PracticeService().get_question_status(7, 1, self.db)
        self.assertEqual(status[self.q1.question_id], "wrong")

    async def test_skip_missing_question_404(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            await PracticeService().skip_question(7, 9999, self.db)
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
