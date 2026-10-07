"""期末急救 Service — 试卷生命周期 + 复习路径聚合

试卷生命周期：create（pending）→ 回写解析结果（pending_confirm，题目落表）
→ 人工改挂/确认（completed，统计回写）→ 删除。
聚合（get_rescue_overview）是纯规则引擎：考频 × 分值 × (1−掌握度)，
不调 LLM——路径必须可解释、可复算（LLM 只做建议文案，见 /advice 端点）。

数据访问纪律（Mimosa 审计要求）：条件查询一律 filter_by 关键字参数，
删除语句用 text() 绑定参数占位符；不写任何把值拼进 SQL 文本的表达式。
"""
import json
import logging
import os
from collections import defaultdict

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.learning import StudentKnowledgeMastery

logger = logging.getLogger(__name__)

# 复习路径样本量下限：少于 3 张卷时路径仅供参考（明牌，设计文档硬风险 R3）
SAMPLE_WARNING_PAPERS = 3
# 路径长度上限：TopN
PATH_TOP_N = 15


class ExamService:
    # ------------------------------------------------------------------
    # 试卷生命周期
    # ------------------------------------------------------------------

    async def create_paper(
        self, original_filename: str, file_path: str, kg_graph_id: int, db: AsyncSession
    ) -> ExamPaper:
        paper = ExamPaper(
            original_filename=original_filename,
            file_path=file_path,
            kg_graph_id=kg_graph_id,
            status="pending",
        )
        db.add(paper)
        await db.commit()
        await db.refresh(paper)
        return paper

    async def get_paper(self, paper_id: int, db: AsyncSession) -> ExamPaper | None:
        return (await db.execute(
            select(ExamPaper).filter_by(id=paper_id)
        )).scalar_one_or_none()

    async def list_papers(self, db: AsyncSession) -> list[ExamPaper]:
        return list((await db.execute(select(ExamPaper).order_by(ExamPaper.id.desc()))).scalars())

    async def list_papers_by_status(self, status: str, db: AsyncSession) -> list[ExamPaper]:
        return list((await db.execute(
            select(ExamPaper).filter_by(status=status).order_by(ExamPaper.id.asc())
        )).scalars())

    async def update_paper_status(
        self, paper_id: int, status: str, db: AsyncSession, error: str | None = None
    ) -> None:
        paper = await self.get_paper(paper_id, db)
        if paper is None:
            return
        paper.status = status
        paper.error = (error or "")[:512] or None
        await db.commit()

    async def replace_paper_questions(
        self, paper_id: int, questions: list[dict], db: AsyncSession
    ) -> int:
        """解析结果落表（pending_confirm 阶段）；轮询幂等由调用方先查状态保证。

        questions 为 ai PaperParseResult.questions 的 dict 列表。
        """
        # 绑定参数占位符删除旧题（轮询重放时全量替换，保持幂等）
        await db.execute(
            text("DELETE FROM exam_questions WHERE paper_id = :pid"), {"pid": paper_id}
        )
        for q in questions:
            db.add(ExamQuestion(
                paper_id=paper_id,
                question_no=str(q.get("no", ""))[:32] or "?",
                question_type=str(q.get("type", "unknown"))[:20],
                content=str(q.get("content", "")),
                options=json.dumps(q.get("options") or [], ensure_ascii=False) if q.get("options") else None,
                score=float(q["score"]) if q.get("score") is not None else None,
                answer=q.get("answer"),
                kg_node_name=q.get("kg_node_name"),
                kg_node_uid=q.get("kg_node_uid"),
                match_type=q.get("match_type"),
                confidence=float(q["confidence"]) if q.get("confidence") is not None else None,
            ))
        await db.commit()
        return len(questions)

    async def list_questions(self, paper_id: int, db: AsyncSession) -> list[ExamQuestion]:
        return list((await db.execute(
            select(ExamQuestion)
            .filter_by(paper_id=paper_id)
            .order_by(ExamQuestion.id.asc())
        )).scalars())

    async def get_question(self, question_id: int, db: AsyncSession) -> ExamQuestion | None:
        return (await db.execute(
            select(ExamQuestion).filter_by(id=question_id)
        )).scalar_one_or_none()

    async def relink_question(
        self, question_id: int, kg_node_name: str, kg_node_uid: str | None, db: AsyncSession
    ) -> ExamQuestion | None:
        """人工改挂：名字来自图谱接口出口（红线 6：不做第二套归一化），manual 满置信"""
        q = await self.get_question(question_id, db)
        if q is None:
            return None
        q.kg_node_name = kg_node_name
        q.kg_node_uid = kg_node_uid
        q.match_type = "manual"
        q.confidence = 1.0
        q.confirmed = True
        await db.commit()
        await db.refresh(q)
        return q

    async def confirm_paper(self, paper_id: int, db: AsyncSession) -> ExamPaper | None:
        """确认落定：pending_confirm → completed，回写统计（含未归类题，分值只计非空）"""
        paper = await self.get_paper(paper_id, db)
        if paper is None:
            return None
        if paper.status != "pending_confirm":
            return paper  # 已确认/失败等状态：幂等返回，不重复统计
        questions = await self.list_questions(paper_id, db)
        paper.question_count = len(questions)
        scores = [q.score for q in questions if q.score is not None]
        paper.total_score = round(sum(scores), 1) if scores else None
        paper.status = "completed"
        await db.commit()
        await db.refresh(paper)
        return paper

    async def delete_paper(self, paper_id: int, db: AsyncSession) -> bool:
        paper = await self.get_paper(paper_id, db)
        if paper is None:
            return False
        # ORM 单位工作逐对象删除（题目量级为个位数十位，无需批量语句）
        questions = await self.list_questions(paper_id, db)
        for q in questions:
            await db.delete(q)
        await db.delete(paper)
        await db.commit()
        await db.commit()
        try:
            os.unlink(paper.file_path)
        except OSError:
            pass
        return True

    # ------------------------------------------------------------------
    # M2：多卷聚合 + 复习路径（纯规则引擎）
    # ------------------------------------------------------------------

    async def get_rescue_overview(self, stu_id: int, db: AsyncSession) -> dict:
        """聚合全部 completed 卷子，输出 ROI 排序的复习路径 TopN。

        ROI = 考频权重 × 分值权重 × (1 − 掌握度)
          - 考频权重 = 考过卷数 / 总卷数
          - 分值权重 = 该点平均每卷分值 / 全体最大平均每卷分值
          - 掌握度 = student_knowledge_mastery（按卷子所挂课程）；无记录按 0 并标
            mastery_known=False（"没做过题"与"做了全错"在界面上分开说明）
        """
        papers = await self.list_papers_by_status("completed", db)
        paper_ids = [p.id for p in papers]
        if not paper_ids:
            return {
                "paper_count": 0, "linked_question_count": 0, "unlinked_question_count": 0,
                "node_count": 0, "sample_warning": True, "items": [],
            }

        # 卷子数量为个位数，逐卷 filter_by 取题（无 IN 列表拼接）
        questions: list[ExamQuestion] = []
        for pid in paper_ids:
            questions.extend(await self.list_questions(pid, db))
        unlinked = sum(1 for q in questions if not q.kg_node_name)

        # 按知识点聚合：考过卷数、累计题数、累计分值（未挂接题不进路径）
        stats: dict[str, dict] = defaultdict(lambda: {"papers": set(), "questions": 0, "score": 0.0})
        for q in questions:
            if not q.kg_node_name:
                continue
            s = stats[q.kg_node_name]
            s["papers"].add(q.paper_id)
            s["questions"] += 1
            if q.score is not None:
                s["score"] += float(q.score)

        total_papers = len(papers)
        max_avg = max(
            (s["score"] / len(s["papers"]) for s in stats.values() if s["papers"]),
            default=0.0,
        )

        # 掌握度：卷子挂在基准图上，课程绑 kg_id=基准图 id——按这些课程查账本
        courses: list[Course] = []
        for gid in {p.kg_graph_id for p in papers}:
            courses.extend((await db.execute(
                select(Course).filter_by(kg_id=gid)
            )).scalars())
        mastery_map: dict[str, tuple[float, bool]] = {}
        for course in courses:
            rows = (await db.execute(
                select(StudentKnowledgeMastery).filter_by(
                    stu_id=stu_id, course_id=course.course_id
                )
            )).scalars()
            for row in rows:
                known = int(row.answered_count or 0) > 0
                ratio = round(float(row.kg_degree or 0) / 5, 2)
                # 多课程同名时取较优记录（单人单科场景基本不触发）
                prev = mastery_map.get(row.kg_node_name)
                if prev is None or ratio > prev[0]:
                    mastery_map[row.kg_node_name] = (ratio, known)

        items = []
        for name, s in stats.items():
            paper_count = len(s["papers"])
            avg_score = s["score"] / paper_count
            mastery, known = mastery_map.get(name, (0.0, False))
            freq_ratio = paper_count / total_papers
            score_ratio = (avg_score / max_avg) if max_avg > 0 else 0.0
            roi = round(freq_ratio * score_ratio * (1 - mastery), 4)
            items.append({
                "kg_node_name": name,
                "paper_count": paper_count,
                "question_count": s["questions"],
                "total_score": round(s["score"], 1),
                "avg_score_per_paper": round(avg_score, 1),
                "freq_ratio": round(freq_ratio, 3),
                "score_ratio": round(score_ratio, 3),
                "mastery": mastery,
                "mastery_known": known,
                "roi": roi,
            })

        items.sort(key=lambda x: (-x["roi"], -x["total_score"], x["kg_node_name"]))
        for rank, item in enumerate(items, start=1):
            item["rank"] = rank
        return {
            "paper_count": total_papers,
            "linked_question_count": len(questions) - unlinked,
            "unlinked_question_count": unlinked,
            "node_count": len(items),
            "sample_warning": total_papers < SAMPLE_WARNING_PAPERS,
            "items": items[:PATH_TOP_N],
        }
