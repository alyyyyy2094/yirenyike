"""期末急救回归：试卷生命周期、确认统计、聚合 ROI 与接口认证。不用本机业务数据。"""
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from types import SimpleNamespace

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.services.exam_service import ExamService


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    ExamPaper.__table__.create(engine)
    ExamQuestion.__table__.create(engine)
    Course.__table__.create(engine)
    StudentKnowledgeMastery.__table__.create(engine)
    return engine


def sample_questions():
    return [
        {"no": "1", "type": "single_choice", "content": "栈题", "options": [], "score": 2,
         "kg_node_name": "栈", "kg_node_uid": "uid-1", "match_type": "exact", "confidence": 0.98},
        {"no": "2", "type": "Q_A", "content": "哈夫曼题", "options": [], "score": 10,
         "kg_node_name": "哈夫曼树", "kg_node_uid": "uid-2", "match_type": "semantic", "confidence": 0.66},
        {"no": "3", "type": "unknown", "content": "无法归类的题", "options": [], "score": 5,
         "kg_node_name": None, "kg_node_uid": None, "match_type": None, "confidence": None},
    ]


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        # service 会 db.add/commit/refresh/delete：一并代理到真实 session
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            add=self.session.add,
            delete=AsyncMock(side_effect=self.session.delete),
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_confirm_writes_stats_and_is_idempotent(self):
        service = ExamService()
        paper = await service.create_paper("卷A.pdf", "/tmp/a.pdf", 12, self.db)
        self.assertEqual(paper.status, "pending")

        await service.replace_paper_questions(paper.id, sample_questions(), self.db)
        self.assertEqual(len(await service.list_questions(paper.id, self.db)), 3)

        # 推进到待确认态（模拟轮询回写后的状态）
        await service.update_paper_status(paper.id, "pending_confirm", self.db)
        confirmed = await service.confirm_paper(paper.id, self.db)
        self.assertEqual(confirmed.status, "completed")
        self.assertEqual(confirmed.question_count, 3)
        # 未归类题计入题数但不计入分值？——设计口径：分值只计有分值题（含未归类）
        self.assertEqual(confirmed.total_score, 17.0)

        # 二次确认幂等：不重复统计
        again = await service.confirm_paper(paper.id, self.db)
        self.assertEqual(again.question_count, 3)

        # 状态非 pending_confirm 时 confirm 直接幂等返回
        await service.update_paper_status(paper.id, "completed", self.db)
        same = await service.confirm_paper(paper.id, self.db)
        self.assertEqual(same.status, "completed")

    async def test_relink_marks_manual_full_confidence(self):
        service = ExamService()
        paper = await service.create_paper("卷B.md", "/tmp/b.md", 12, self.db)
        await service.replace_paper_questions(paper.id, sample_questions(), self.db)
        await service.update_paper_status(paper.id, "pending_confirm", self.db)
        rows = await service.list_questions(paper.id, self.db)
        target = next(q for q in rows if q.kg_node_name is None)

        updated = await service.relink_question(target.id, "二叉树", "uid-tree", self.db)
        self.assertEqual(updated.kg_node_name, "二叉树")
        self.assertEqual(updated.kg_node_uid, "uid-tree")
        self.assertEqual(updated.match_type, "manual")
        self.assertEqual(updated.confidence, 1.0)
        self.assertTrue(updated.confirmed)

    async def test_delete_paper_removes_questions(self):
        service = ExamService()
        paper = await service.create_paper("卷C.txt", "/tmp/c.txt", 12, self.db)
        await service.replace_paper_questions(paper.id, sample_questions(), self.db)
        self.assertTrue(await service.delete_paper(paper.id, self.db))
        self.assertIsNone(await service.get_paper(paper.id, self.db))
        self.assertEqual(await service.list_questions(paper.id, self.db), [])
        self.assertFalse(await service.delete_paper(paper.id, self.db))


class IngestTests(unittest.IsolatedAsyncioTestCase):
    """M3 卷题入库可练：幂等 / 未挂接跳过 / 无答案跳过 / 课程未绑定报错"""

    async def asyncSetUp(self):
        self.engine = make_engine()
        Question.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            add=self.session.add,
            delete=AsyncMock(side_effect=self.session.delete),
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )
        self.service = ExamService()
        self.session.add(Course(is_public=True, course_id=9, course_name="数据结构", kg_id=12))
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def seed_paper(self, status="completed", with_answers=True):
        paper = ExamPaper(owner_id=7, id=1, original_filename="卷A.md", file_path="/tmp/a", kg_graph_id=12, status=status)
        self.session.add(paper)
        answer = "true" if with_answers else None
        self.session.add_all([
            ExamQuestion(id=11, paper_id=1, question_no="1", question_type="true_false",
                         content="栈是先进后出的线性表", answer=answer,
                         kg_node_name="栈", kg_node_uid="u1", match_type="exact", confidence=0.98, score=2),
            ExamQuestion(id=12, paper_id=1, question_no="2", question_type="Q_A",
                         content="简述哈夫曼树构造过程", answer=answer,
                         kg_node_name="哈夫曼树", kg_node_uid="u2", match_type="exact", confidence=0.98, score=5),
            ExamQuestion(id=13, paper_id=1, question_no="3", question_type="single_choice",
                         content="未挂接的题", answer=answer, score=2),
        ])
        self.session.commit()
        return paper

    async def test_ingest_writes_questions_with_source_and_skips(self):
        paper = self.seed_paper()
        result = await self.service.ingest_paper_questions(paper, self.session.get(Course, 9), {}, self.db)
        # 2 题挂接且有答案入库；1 题未挂接跳过
        self.assertEqual(result["ingested"], 2)
        self.assertEqual(result["skipped_unlinked"], 1)
        self.assertEqual(await self.service.count_ingested(1, self.db), 2)
        rows = self.session.query(Question).all()
        by_content = {r.question_description: r for r in rows}
        # 来源标记与挂接字段双写
        self.assertEqual(by_content["栈是先进后出的线性表"].source_paper_id, 1)
        self.assertEqual(by_content["栈是先进后出的线性表"].course_id, 9)
        self.assertEqual(by_content["栈是先进后出的线性表"].kg_id, 12)
        self.assertEqual(by_content["栈是先进后出的线性表"].question_difficulty, 1)  # 判断题难度 1
        self.assertEqual(by_content["简述哈夫曼树构造过程"].question_difficulty, 3)  # 简答难度 3

    async def test_ingest_uses_llm_answer_and_marks_no_answer(self):
        paper = self.seed_paper(with_answers=False)
        # LLM 只补出了第 1 题答案
        result = await self.service.ingest_paper_questions(
            paper, self.session.get(Course, 9), {"1": "true"}, self.db)
        self.assertEqual(result["ingested"], 1)
        self.assertEqual(result["skipped_no_answer"], 1)
        row = self.session.query(Question).filter_by(question_description="栈是先进后出的线性表").one()
        self.assertEqual(row.question_answer, "true")

    async def test_ingest_idempotent_on_second_call(self):
        paper = self.seed_paper()
        course = self.session.get(Course, 9)
        await self.service.ingest_paper_questions(paper, course, {}, self.db)
        again = await self.service.ingest_paper_questions(paper, course, {}, self.db)
        self.assertEqual(again["ingested"], 0)
        self.assertEqual(again["skipped_duplicated"], 2)
        self.assertEqual(await self.service.count_ingested(1, self.db), 2)

    async def test_unknown_type_falls_back_to_qa(self):
        paper = ExamPaper(owner_id=7, id=2, original_filename="卷B.md", file_path="/tmp/b", kg_graph_id=12, status="completed")
        self.session.add(paper)
        self.session.add(ExamQuestion(id=21, paper_id=2, question_no="1", question_type="unknown",
                                      content="未知题型题", answer="参考答案",
                                      kg_node_name="栈", kg_node_uid="u1", match_type="manual",
                                      confidence=1.0, score=2))
        self.session.commit()
        await self.service.ingest_paper_questions(paper, self.session.get(Course, 9), {}, self.db)
        row = self.session.query(Question).filter_by(question_description="未知题型题").one()
        self.assertEqual(row.question_type, "Q_A")

    async def test_fill_blank_typecode_matches_grading_whitelist(self):
        # 拆题映射的 fill_blank 入库须转为 Fill_blanks（判分服务白名单），否则提交直接 ValueError
        paper = ExamPaper(owner_id=7, id=3, original_filename="卷C.md", file_path="/tmp/c", kg_graph_id=12, status="completed")
        self.session.add(paper)
        self.session.add(ExamQuestion(id=31, paper_id=3, question_no="1", question_type="fill_blank",
                                      content="链表删除结点的语句是____", answer="p->next",
                                      kg_node_name="单链表", kg_node_uid="u1", match_type="exact",
                                      confidence=0.98, score=2))
        self.session.commit()
        await self.service.ingest_paper_questions(paper, self.session.get(Course, 9), {}, self.db)
        row = self.session.query(Question).filter_by(question_description="链表删除结点的语句是____").one()
        self.assertEqual(row.question_type, "Fill_blanks")

    async def test_ingest_prefers_llm_difficulty_over_type_default(self):
        # 拆题 LLM 按内容给的难度优先于题型默认（判断题默认 1，这里应为 4）
        paper = ExamPaper(id=4, original_filename="卷D.md", file_path="/tmp/d", kg_graph_id=12, status="completed")
        self.session.add(paper)
        self.session.add_all([
            ExamQuestion(id=41, paper_id=4, question_no="1", question_type="true_false",
                         content="左式堆合并右侧链题", answer="true", kg_node_name="堆", kg_node_uid="u1",
                         match_type="exact", confidence=0.9, score=2, question_difficulty=4),
            ExamQuestion(id=42, paper_id=4, question_no="2", question_type="true_false",
                         content="越界难度回退题", answer="true", kg_node_name="堆", kg_node_uid="u1",
                         match_type="exact", confidence=0.9, score=2, question_difficulty=9),
        ])
        self.session.commit()
        await self.service.ingest_paper_questions(paper, self.session.get(Course, 9), {}, self.db)
        rows = {r.question_description: r for r in self.session.query(Question).all()}
        self.assertEqual(rows["左式堆合并右侧链题"].question_difficulty, 4)  # 用 LLM 估值
        self.assertEqual(rows["越界难度回退题"].question_difficulty, 1)      # 越界 → 判断题默认档


class OverviewTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        # service 会 db.add/commit/refresh/delete：一并代理到真实 session
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            add=self.session.add,
            delete=AsyncMock(side_effect=self.session.delete),
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def seed(self):
        # 课程绑定基准图 12
        self.session.add(Course(is_public=True, course_id=9, course_name="数据结构", kg_id=12))
        paper_a = ExamPaper(owner_id=7, id=1, original_filename="A.pdf", file_path="/tmp/a", kg_graph_id=12, status="completed")
        paper_b = ExamPaper(owner_id=7, id=2, original_filename="B.pdf", file_path="/tmp/b", kg_graph_id=12, status="completed")
        # pending 卷不参与聚合
        paper_c = ExamPaper(owner_id=7, id=3, original_filename="C.pdf", file_path="/tmp/c", kg_graph_id=12, status="pending")
        self.session.add_all([paper_a, paper_b, paper_c])
        rows = [
            # 卷A：栈 2 分×1 题、树遍历 10 分×1 题；1 题未归类
            ExamQuestion(id=11, paper_id=1, question_no="1", question_type="single_choice", content="栈",
                         kg_node_name="栈", kg_node_uid="u1", match_type="exact", confidence=0.98, score=2),
            ExamQuestion(id=12, paper_id=1, question_no="2", question_type="Q_A", content="遍历",
                         kg_node_name="树遍历", kg_node_uid="u2", match_type="exact", confidence=0.98, score=10),
            ExamQuestion(id=13, paper_id=1, question_no="3", question_type="unknown", content="?",
                         score=5),
            # 卷B：栈 2 分×1 题、树遍历 12 分×1 题、哈夫曼 8 分×1 题
            ExamQuestion(id=21, paper_id=2, question_no="1", question_type="single_choice", content="栈",
                         kg_node_name="栈", kg_node_uid="u1", match_type="exact", confidence=0.98, score=2),
            ExamQuestion(id=22, paper_id=2, question_no="2", question_type="Q_A", content="遍历",
                         kg_node_name="树遍历", kg_node_uid="u2", match_type="exact", confidence=0.98, score=12),
            ExamQuestion(id=23, paper_id=2, question_no="3", question_type="Q_A", content="哈夫曼",
                         kg_node_name="哈夫曼树", kg_node_uid="u3", match_type="semantic", confidence=0.7, score=8),
        ]
        self.session.add_all(rows)
        # 学生 7：栈已掌握（degree 5，答过）→ ROI 底；哈夫曼薄弱（degree 0，答过）；树遍历没做过题
        self.session.add(StudentKnowledgeMastery(
            stu_id=7, course_id=9, kg_node_name="栈", kg_degree=5, answered_count=2, correct_count=2, kg_id=12))
        self.session.add(StudentKnowledgeMastery(
            stu_id=7, course_id=9, kg_node_name="哈夫曼树", kg_degree=0, answered_count=1, correct_count=0, kg_id=12))
        self.session.commit()

    async def test_roi_ranking_and_semantics(self):
        self.seed()
        result = await ExamService().get_rescue_overview(7, self.db)

        self.assertEqual(result["paper_count"], 2)  # pending 卷不计
        self.assertEqual(result["unlinked_question_count"], 1)
        self.assertEqual(result["node_count"], 3)
        self.assertTrue(result["sample_warning"])  # <3 张卷弱化提示

        by_name = {i["kg_node_name"]: i for i in result["items"]}
        # 栈：考频 1.0、分值权重 2/11、掌握 1.0 → ROI 0（已掌握不该排前）
        self.assertEqual(by_name["栈"]["roi"], 0.0)
        # 树遍历：考频 1.0、分值权重 1.0（均分 11 最大）、无记录按 0 → ROI 最高
        self.assertEqual(by_name["树遍历"]["mastery"], 0.0)
        self.assertFalse(by_name["树遍历"]["mastery_known"])
        # 哈夫曼：薄弱但分值小 → ROI 介于中间
        self.assertEqual(by_name["哈夫曼树"]["mastery"], 0.0)
        self.assertTrue(by_name["哈夫曼树"]["mastery_known"])

        ranks = [i["kg_node_name"] for i in result["items"]]
        self.assertEqual(ranks[0], "树遍历")
        self.assertEqual(ranks[-1], "栈")
        # rank 连续
        self.assertEqual([i["rank"] for i in result["items"]], [1, 2, 3])

    async def test_other_student_mastery_not_leaked(self):
        self.seed()
        result = await ExamService().get_rescue_overview(99, self.db)
        by_name = {i["kg_node_name"]: i for i in result["items"]}
        # 别的学生的掌握记录不注入：全部按无记录处理
        self.assertTrue(all(not i["mastery_known"] for i in result["items"]))

    async def test_same_name_in_other_graph_never_merges_statistics_or_mastery(self):
        self.seed()
        self.session.add(Course(is_public=True, course_id=10, course_name="另一课程", kg_id=13))
        self.session.add(ExamPaper(owner_id=7, id=4, original_filename="另一图卷", file_path="unused", kg_graph_id=13, status="completed"))
        self.session.add(ExamQuestion(id=41, paper_id=4, question_no="1", content="另图栈", kg_node_name="栈",
            kg_node_uid="other-stack", score=20))
        self.session.add(StudentKnowledgeMastery(stu_id=7, course_id=10, kg_id=13,
            kg_node_name="栈", kg_node_uid="other-stack", kg_degree=0, answered_count=1))
        self.session.commit()
        result = await ExamService().get_rescue_overview(7, self.db)
        stacks = {i["kg_id"]: i for i in result["items"] if i["kg_node_name"] == "栈"}
        self.assertEqual(len(stacks), 2)
        self.assertEqual((stacks[12]["mastery"], stacks[13]["mastery"]), (1, 0))
        self.assertEqual((stacks[12]["total_score"], stacks[13]["total_score"]), (4, 20))
        self.assertEqual((stacks[12]["paper_count"], stacks[13]["paper_count"]), (2, 1))
        self.assertEqual(result["node_count"], 4)
        self.db.commit.assert_not_awaited()

    async def test_old_graph_null_graph_and_zero_answers_are_unknown(self):
        self.seed()
        row = self.session.get(StudentKnowledgeMastery, (7, 9, "栈"))
        for gid, count in [(13, 2), (None, 2), (12, 0)]:
            with self.subTest(graph=gid, count=count):
                row.kg_id, row.answered_count = gid, count
                self.session.commit()
                result = await ExamService().get_rescue_overview(7, self.db)
                item = next(i for i in result["items"] if i["kg_node_name"] == "栈")
                self.assertFalse(item["mastery_known"])
                self.assertEqual(item["mastery"], 0)
        row.kg_id, row.answered_count, row.kg_degree = 12, 1, 0
        self.session.commit()
        item = next(i for i in (await ExamService().get_rescue_overview(7, self.db))["items"] if i["kg_node_name"] == "栈")
        self.assertTrue(item["mastery_known"])  # 真正做过全错与未评估区分。

    async def test_uid_mismatch_rejected_and_legacy_missing_uid_compatible(self):
        self.seed()
        row = self.session.get(StudentKnowledgeMastery, (7, 9, "栈"))
        for uid, expected in [("another", False), ("u1", True), (None, True)]:
            with self.subTest(uid=uid):
                row.kg_node_uid = uid
                self.session.commit()
                item = next(i for i in (await ExamService().get_rescue_overview(7, self.db))["items"] if i["kg_node_name"] == "栈")
                self.assertEqual(item["mastery_known"], expected)
                self.assertEqual(item["kg_node_uid"], "u1")
        row.kg_node_uid = "u1"
        for qid in (11, 21):
            self.session.get(ExamQuestion, qid).kg_node_uid = None
        self.session.commit()
        item = next(i for i in (await ExamService().get_rescue_overview(7, self.db))["items"] if i["kg_node_name"] == "栈")
        self.assertTrue(item["mastery_known"])
        self.assertIsNone(item["kg_node_uid"])

    async def test_conflicting_question_uids_are_reported_without_personal_mastery(self):
        self.seed()
        self.session.get(ExamQuestion, 21).kg_node_uid = "other"
        self.session.commit()
        item = next(i for i in (await ExamService().get_rescue_overview(7, self.db))["items"] if i["kg_node_name"] == "栈")
        self.assertTrue(item["identity_conflict"])
        self.assertIsNone(item["kg_node_uid"])
        self.assertFalse(item["mastery_known"])
        self.assertEqual((item["question_count"], item["total_score"]), (2, 4))

    async def test_course_rebinding_never_borrows_old_graph_or_uid(self):
        self.seed()
        self.session.get(Course, 9).kg_id = 13
        self.session.add(ExamPaper(owner_id=7, id=4, original_filename="新图卷", file_path="unused", kg_graph_id=13, status="completed"))
        self.session.add(ExamQuestion(id=41, paper_id=4, question_no="1", content="新图栈", kg_node_name="栈", kg_node_uid="new-stack", score=2))
        row = self.session.get(StudentKnowledgeMastery, (7, 9, "栈"))
        row.kg_node_uid = "u1"
        self.session.commit()
        service = ExamService()
        for gid, uid, expected in [(12, "u1", False), (13, "u1", False), (13, "new-stack", True)]:
            row.kg_id, row.kg_node_uid = gid, uid
            self.session.commit()
            stacks = {i["kg_id"]: i for i in (await service.get_rescue_overview(7, self.db))["items"] if i["kg_node_name"] == "栈"}
            self.assertFalse(stacks[12]["mastery_known"])
            self.assertEqual(stacks[13]["mastery_known"], expected)

    async def test_same_graph_cannot_bind_multiple_courses(self):
        from sqlalchemy.exc import IntegrityError
        self.seed()
        self.session.add(Course(is_public=True, course_id=10, course_name="同图另一课程", kg_id=12))
        with self.assertRaises(IntegrityError):
            self.session.commit()
        self.session.rollback()
        result = await ExamService().get_rescue_overview(7, self.db)
        item = next(i for i in result["items"] if i["kg_node_name"] == "栈")
        self.assertTrue(item["mastery_known"])

    async def test_graph_filter_counts_empty_scope_and_api_contract(self):
        self.seed()
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                for query in ("kg_graph_id=0", "kg_graph_id=-1", "kg_graph_id=bad"):
                    self.assertEqual((await client.get("/api/exam/overview?" + query)).status_code, 422)
                result = (await client.get("/api/exam/overview?kg_graph_id=12")).json()
                self.assertEqual(result["paper_count"], 2)
                self.assertTrue(all(i["kg_id"] == 12 for i in result["items"]))
                self.assertTrue(all("identity_conflict" in i for i in result["items"]))
                empty = (await client.get("/api/exam/overview?kg_graph_id=99")).json()
                self.assertEqual((empty["paper_count"], empty["items"]), (0, []))
                app.dependency_overrides.pop(get_current_user)
                self.assertIn((await client.get("/api/exam/overview?kg_graph_id=12")).status_code, (401, 403))
        finally:
            app.dependency_overrides.clear()


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_strict_auth_and_not_found(self):
        engine = make_engine()
        session = Session(engine)

        async def db_override():
            # 同步 Session 以 AsyncMock 侧效方式伪装 AsyncSession（惯例同 test_mistakes）
            yield SimpleNamespace(
                execute=AsyncMock(side_effect=session.execute),
                add=session.add,
                delete=AsyncMock(side_effect=session.delete),
                commit=AsyncMock(side_effect=session.commit),
                refresh=AsyncMock(side_effect=session.refresh),
            )

        app.dependency_overrides[get_db] = db_override
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                # 未登录：全部 401（严格认证，无匿名回退）
                for method, url in [
                    (client.get, "/api/exam/papers"),
                    (client.get, "/api/exam/overview"),
                    (client.post, "/api/exam/papers/1/confirm"),
                    (client.put, "/api/exam/questions/1"),
                    (client.put, "/api/exam/questions/1/answer"),
                    (client.post, "/api/exam/papers/1/answer-preview"),
                    (client.post, "/api/exam/papers/1/ingest"),
                    (client.delete, "/api/exam/papers/1"),
                ]:
                    resp = await method(url)
                    # 401=无效凭据；403=HTTPBearer 无凭据——都算拒绝匿名访问
                    self.assertIn(resp.status_code, (401, 403), f"{url} 未拒绝匿名访问")

                # 已登录但资源不存在：404
                async def user_override():
                    return {"id": 7, "user_type": "student"}

                app.dependency_overrides[get_current_user] = user_override
                resp = await client.get("/api/exam/papers/999")
                self.assertEqual(resp.status_code, 404)
                resp = await client.put("/api/exam/questions/999", json={"kg_node_name": "栈"})
                self.assertEqual(resp.status_code, 404)
                resp = await client.post("/api/exam/papers/999/confirm")
                self.assertEqual(resp.status_code, 404)
        finally:
            app.dependency_overrides.clear()
            session.close()
            engine.dispose()


class AnswerPreviewTests(unittest.IsolatedAsyncioTestCase):
    """答案校验闸接入卷题入库确认面板：生成+校验预览、人工改答案、LLM 降级。"""

    async def asyncSetUp(self):
        self.engine = make_engine()
        Question.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            add=self.session.add,
            delete=AsyncMock(side_effect=self.session.delete),
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )
        self.service = ExamService()
        self.session.add(Course(is_public=True, course_id=9, course_name="数据结构", kg_id=12))
        self.session.add(ExamPaper(owner_id=7, id=1, original_filename="卷A.md", file_path="/tmp/a",
                                   kg_graph_id=12, status="completed"))
        self.session.add_all([
            ExamQuestion(id=11, paper_id=1, question_no="1", question_type="single_choice",
                         content='模式串 "abaabc"（下标从 1 开始）的 next 数组值是？',
                         options='["A. 0 1 1 2 2 3","B. 0 1 1 1 2 2"]', answer="B",
                         kg_node_name="KMP算法", kg_node_uid="u1", match_type="exact",
                         confidence=0.98, score=2),
            ExamQuestion(id=12, paper_id=1, question_no="2", question_type="true_false",
                         content="栈是先进后出的线性表", answer=None,
                         kg_node_name="栈", kg_node_uid="u2", match_type="exact",
                         confidence=0.98, score=2),
            ExamQuestion(id=13, paper_id=1, question_no="3", question_type="single_choice",
                         content="未挂接的题", options='["A. x","B. y"]', answer="A", score=2),
        ])
        self.session.commit()

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()

    def _client(self):
        async def db_override():
            yield self.db

        async def user_override():
            return {"id": 7, "user_type": "student"}

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = user_override
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def test_service_store_answers_only_fills_empty(self):
        stored = await self.service.store_answers(1, {"1": "A", "2": "true", "3": "Z"}, self.db)
        self.assertEqual(stored, 1)  # 仅第 2 题（无答案）被写入，不覆盖已有
        self.assertEqual(self.session.get(ExamQuestion, 11).answer, "B")
        self.assertEqual(self.session.get(ExamQuestion, 12).answer, "true")
        self.assertEqual(self.session.get(ExamQuestion, 13).answer, "A")

    async def test_service_set_question_answer(self):
        updated = await self.service.set_question_answer(11, "A", self.db)
        self.assertEqual(updated.answer, "A")

    async def test_answer_preview_generates_and_flags(self):
        async def fake_generate(questions):
            return {"1": "A", "2": "true"}  # 第1题盲测 A（库内 B），第2题 true

        with patch("app.api.exam_gateway._generate_answers", new=AsyncMock(side_effect=fake_generate)):
            async with self._client() as client:
                resp = await client.post("/api/exam/papers/1/answer-preview")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["generated"], 1)   # 第 2 题缺答案被生成
        self.assertEqual(body["verified"], 2)    # 两题已挂接
        self.assertTrue(body["llm_ok"])
        self.assertGreaterEqual(body["flagged"], 1)
        item1 = next(i for i in body["items"] if i["question_no"] == "1")
        self.assertIn("L1", {iss["level"] for iss in item1["issues"]})  # next 复算 B→A
        self.assertEqual(item1["blind_answer"], "A")
        item2 = next(i for i in body["items"] if i["question_no"] == "2")
        self.assertEqual(item2["answer"], "true")

    async def test_answer_preview_degrades_without_llm(self):
        with patch("app.api.exam_gateway._generate_answers",
                   new=AsyncMock(side_effect=RuntimeError("ai down"))):
            async with self._client() as client:
                resp = await client.post("/api/exam/papers/1/answer-preview")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertFalse(body["llm_ok"])  # 降级：仅 L0/L1
        item1 = next(i for i in body["items"] if i["question_no"] == "1")
        self.assertTrue(any(iss["level"] == "L1" for iss in item1["issues"]))

    async def test_update_question_answer_endpoint(self):
        async with self._client() as client:
            resp = await client.put("/api/exam/questions/11/answer", json={"answer": "A"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["answer"], "A")
            self.assertEqual((await client.put("/api/exam/questions/999/answer",
                                               json={"answer": "A"})).status_code, 404)

    async def test_answer_preview_status_guard(self):
        self.session.get(ExamPaper, 1).status = "processing"
        self.session.commit()
        async with self._client() as client:
            self.assertEqual((await client.post("/api/exam/papers/1/answer-preview")).status_code, 409)
