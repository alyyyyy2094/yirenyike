"""题库覆盖缺口分析回归：三档口径 / 章节子树聚合 / 缺口优先排序 / 双锚定组装。不用本机业务数据。

图数据通过 patch MasteryService._fetch_graph_data 注入（与生产同款数据形状），
口径基准：mastery_service._parse_hierarchy 的"包含"边层级（红线：不发明第二套层级口径）。
"""
import json
import unittest
from types import SimpleNamespace
from unittest import mock
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.services.coverage_service import CoverageService
from app.services.mastery_service import MasteryService

# 与生产 ai /kg/graph/data 同形状的最小图：第1章(含子章 1.2) + 第2章
GRAPH_DATA = {
    "nodes": [
        {"id": "c1", "name": "第1章 绪论", "type": "Chapter"},
        {"id": "c11", "name": "1.1 算法", "type": "Chapter"},
        {"id": "c2", "name": "第2章 线性表", "type": "Chapter"},
        {"id": "k1", "name": "时间复杂度", "type": "Concept"},
        {"id": "k2", "name": "空间复杂度", "type": "Concept"},
        {"id": "k3", "name": "顺序表", "type": "Concept"},
        {"id": "k4", "name": "单链表", "type": "Concept"},
        {"id": "k5", "name": "循环链表", "type": "Concept"},
    ],
    "edges": [
        {"source": "c1", "target": "c11", "relationship_name": "包含"},
        {"source": "c1", "target": "k1", "relationship_name": "包含"},
        {"source": "c11", "target": "k2", "relationship_name": "包含"},
        {"source": "c2", "target": "k3", "relationship_name": "包含"},
        {"source": "c2", "target": "k4", "relationship_name": "包含"},
        {"source": "c2", "target": "k5", "relationship_name": "包含"},
    ],
}


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        scalar=AsyncMock(side_effect=session.scalar),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        flush=AsyncMock(side_effect=session.flush),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
    )


def _seed_course_with_graph(session: Session):
    session.add(KgGraph(id=6, graph_name="基准图", original_filename="教材.pdf", status="completed"))
    session.add(Course(course_id=1, course_name="数据结构", kg_id=6))
    session.commit()


def _question(qid, node, qtype="single_choice", options=None):
    return Question(
        question_id=qid, course_id=1, kg_id=6, kg_node_name=node, question_type=qtype,
        question_description=f"题{qid}", question_answer="A",
        question_options=options or ["A. x", "B. y", "C. z", "D. w"], question_difficulty=2,
    )


class CoverageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for table in (Question, Course, KgGraph, StudentKnowledgeMastery, DocumentChunkRow):
            table.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = CoverageService()
        _seed_course_with_graph(self.session)
        patcher = mock.patch.object(MasteryService, "_fetch_graph_data",
                                    AsyncMock(return_value=GRAPH_DATA))
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_tier_boundaries_and_summary(self):
        # 时间复杂度 3 题=绿；空间复杂度 1 题=黄；顺序表 2 题=黄；单链表/循环链表 0 题=红
        for i, node in enumerate(["时间复杂度"] * 3):
            self.session.add(_question(10 + i, node))
        self.session.add(_question(20, "空间复杂度"))
        self.session.add(_question(21, "顺序表"))
        self.session.add(_question(22, "顺序表"))
        self.session.commit()
        result = await self.svc.coverage(stu_id=7, course_id=1, db=self.db)
        self.assertTrue(result["graph_available"])
        self.assertEqual(result["summary"], {"total_nodes": 5, "uncovered": 2, "thin": 2, "covered": 1})
        by_name = {n["kg_node_name"]: n for c in result["chapters"] for n in c["nodes"]}
        self.assertEqual(by_name["时间复杂度"]["tier"], "covered")
        self.assertEqual(by_name["空间复杂度"]["tier"], "thin")
        self.assertEqual(by_name["单链表"]["tier"], "uncovered")

    async def test_child_chapter_kps_merged_into_top_chapter(self):
        """子章节（1.1）的知识点并入顶级章（第1章）——与掌握度层级聚合同口径。"""
        self.session.commit()
        result = await self.svc.coverage(stu_id=7, course_id=1, db=self.db)
        chapters = {c["name"]: c for c in result["chapters"]}
        self.assertEqual(len(result["chapters"]), 2)  # 只剩顶级章
        ch1 = chapters["第1章 绪论"]
        names = {n["kg_node_name"] for n in ch1["nodes"]}
        self.assertEqual(names, {"时间复杂度", "空间复杂度"})  # 子章 1.1 的"空间复杂度"并入

    async def test_priority_gaps_low_mastery_first(self):
        # 本用例不造题：5 个节点全是零题缺口。单链表有作答且掌握 0.1（最痛置顶），
        # 其余无作答节点保持章节遍历顺序跟后。
        self.session.add(StudentKnowledgeMastery(
            stu_id=7, course_id=1, kg_id=6, kg_node_name="单链表", kg_degree=0.5,
            answered_count=3, correct_count=0))
        self.session.commit()
        result = await self.svc.coverage(stu_id=7, course_id=1, db=self.db)
        gaps = result["priority_gaps"]
        self.assertEqual(len(gaps), 5)
        self.assertEqual(gaps[0]["kg_node_name"], "单链表")
        self.assertEqual(gaps[0]["mastery"], 0.1)  # 0.5/5 归一
        self.assertEqual(gaps[0]["chapter"], "第2章 线性表")
        self.assertTrue(all(g["kg_node_name"] != "单链表" for g in gaps[1:]))

    async def test_multi_parent_kp_collected_once(self):
        """多父知识点去重：KG 构建产物中同一知识点可被多个章节"包含"（真实图
        数据 103 个，如「队列」被第3章 + 3.3/3.4/3.5 同时包含）——覆盖视图按
        名字唯一化，否则同名行重复（用户实测 4 行"队列"）。"""
        graph = {
            "nodes": [
                {"id": "c1", "name": "第3章", "type": "Chapter"},
                {"id": "c11", "name": "3.3 队列", "type": "Chapter"},
                {"id": "q", "name": "队列", "type": "Concept"},
                {"id": "k1", "name": "循环队列", "type": "Concept"},
            ],
            "edges": [
                {"source": "c1", "target": "c11", "relationship_name": "包含"},
                {"source": "c1", "target": "q", "relationship_name": "包含"},
                {"source": "c11", "target": "q", "relationship_name": "包含"},  # 多父
                {"source": "c11", "target": "k1", "relationship_name": "包含"},
            ],
        }
        with mock.patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value=graph)):
            result = await self.svc.coverage(stu_id=7, course_id=1, db=self.db)
        names = [n["kg_node_name"] for c in result["chapters"] for n in c["nodes"]]
        self.assertEqual(names.count("队列"), 1)  # 多父只产出一行
        self.assertEqual(result["summary"]["total_nodes"], 2)  # 队列 + 循环队列

    async def test_unbound_course_degrades_honestly(self):
        self.session.add(Course(course_id=9, course_name="无图课程", kg_id=None))
        self.session.commit()
        result = await self.svc.coverage(stu_id=7, course_id=9, db=self.db)
        self.assertFalse(result["graph_available"])
        self.assertEqual(result["summary"]["total_nodes"], 0)
        self.assertEqual(result["chapters"], [])

    async def test_unreachable_nodes_keep_real_question_counts(self):
        """无章节点及纯章节环内知识点都不能从分母消失。"""
        graph = {"nodes": [*GRAPH_DATA["nodes"],
                           {"id": "orphan", "name": "连通分量", "type": "Concept"},
                           {"id": "ca", "name": "环章甲", "type": "Chapter"},
                           {"id": "cb", "name": "环章乙", "type": "Chapter"},
                           {"id": "hidden", "name": "子树", "type": "Concept"}],
                 "edges": [*GRAPH_DATA["edges"],
                           {"source": "ca", "target": "cb", "relationship_name": "包含"},
                           {"source": "cb", "target": "ca", "relationship_name": "包含"},
                           {"source": "cb", "target": "hidden", "relationship_name": "包含"}]}
        self.session.add(_question(500, "连通分量"))
        self.session.commit()
        with mock.patch.object(MasteryService, "_fetch_graph_data", AsyncMock(return_value=graph)):
            result = await self.svc.coverage(stu_id=7, course_id=1, db=self.db)
        self.assertEqual(result["summary"]["total_nodes"], 7)
        group = next(c for c in result["chapters"] if c["name"] == "未挂接章节")
        self.assertEqual({n["kg_node_name"]: n["question_count"] for n in group["nodes"]},
                         {"连通分量": 1, "子树": 0})

    def test_reachable_chapter_cycle_terminates_without_duplicate_nodes(self):
        a, b = {"id": "a"}, {"id": "b"}
        hierarchy = {"chapter_children": {"a": [b], "b": [a]},
                     "chapter_knowledge_points": {"a": [{"name": "甲"}], "b": [{"name": "乙"}]}}
        out = []
        self.svc._collect_knowledge_points(a, hierarchy, out, set())
        self.assertEqual(out, ["甲", "乙"])


class GapGenerateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for table in (Question, Course, KgGraph, StudentKnowledgeMastery, DocumentChunkRow):
            table.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = CoverageService()
        _seed_course_with_graph(self.session)
        # 教材切片：实体标注命中"单链表"与"顺序表"（模型 id 非自增 variant，显式给 id）
        self.session.add(DocumentChunkRow(
            id=1, kg_graph_id=6, chunk_text="单链表的插入需要先找到前驱结点，再修改指针域。",
            chunk_metadata={"entities": ["单链表"], "chapter_path": "数据结构 > 第2章 > 2.2 链表",
                            "source": "教材.pdf"}))
        self.session.add(DocumentChunkRow(
            id=2, kg_graph_id=6, chunk_text="顺序表按位置存储。", chunk_metadata={"entities": ["顺序表"]}))
        self.session.add(DocumentChunkRow(
            id=3, kg_graph_id=6, chunk_text="无关切片。", chunk_metadata={"entities": ["图"]}))
        # 风格样题
        self.session.add(_question(30, "顺序表"))
        self.session.commit()
        patcher = mock.patch.object(MasteryService, "_fetch_graph_data",
                                    AsyncMock(return_value=GRAPH_DATA))
        patcher.start()
        self.addCleanup(patcher.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_dual_anchoring_content_and_forced_node(self):
        captured = {}

        async def fake_call_ai(content, count):
            captured["content"] = content
            captured["count"] = count
            return [{"question_type": "single_choice", "question_description": "草稿题",
                     "question_options": ["A. 1", "B. 2"], "question_answer": "A",
                     "question_difficulty": 2, "kg_node_name": "LLM 乱挑的名"}]

        with mock.patch.object(CoverageService, "_call_ai", side_effect=fake_call_ai):
            result = await self.svc.generate_gap_questions(7, 1, "单链表", 3, db=self.db)
        content = captured["content"]
        # 内容锚定：只含命中节点的切片正文，无关切片不进入
        self.assertIn("请只针对知识点「单链表」出题", content)
        self.assertIn("前驱结点", content)
        self.assertNotIn("无关切片", content)
        self.assertNotIn("顺序表按位置存储", content)
        # 风格锚定：最近单选题进入示例段
        self.assertIn("风格示例", content)
        self.assertIn("题30", content)
        # 挂接强制为缺口节点（不信 LLM 挑名）+ 切片出处回显
        self.assertEqual(result["drafts"][0]["kg_node_name"], "单链表")
        self.assertEqual(result["sources"][0]["chapter_path"], "数据结构 > 第2章 > 2.2 链表")

    async def test_no_slice_rejects_honestly(self):
        with self.assertRaises(ValueError):
            await self.svc.generate_gap_questions(7, 1, "循环链表", 3, db=self.db)

    async def test_ai_down_raises_runtime_error(self):
        async def boom(content, count):
            raise RuntimeError("AI 出题服务不可用")
        with mock.patch.object(CoverageService, "_call_ai", side_effect=boom):
            with self.assertRaises(RuntimeError):
                await self.svc.generate_gap_questions(7, 1, "单链表", 3, db=self.db)


if __name__ == "__main__":
    unittest.main()
