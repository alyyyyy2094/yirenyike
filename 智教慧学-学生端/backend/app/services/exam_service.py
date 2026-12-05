"""期末急救 Service — 试卷生命周期 + 复习路径聚合

试卷生命周期：create（pending）→ 回写解析结果（pending_confirm，题目落表）
→ 人工改挂/确认（completed，统计回写）→ 删除。
聚合（get_rescue_overview）是纯规则引擎：考频 × 分值 × (1−掌握度)，
不调 LLM——路径必须可解释、可复算（LLM 只做建议文案，见 /advice 端点）。

数据访问纪律（Mimosa 审计要求）：条件查询一律 filter_by 关键字参数，
删除语句用 text() 绑定参数占位符；不写任何把值拼进 SQL 文本的表达式。
"""
from app.core.unit_of_work import commit_or_flush
import json
import logging
import os
from collections import defaultdict

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.course import Course
from app.models.exam import ExamPaper, ExamQuestion
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.services.question_lint import lint_question
from app.services.exam_source_review import question_requires_review

logger = logging.getLogger(__name__)

# 复习路径样本量下限：少于 3 张卷时路径仅供参考（明牌，设计文档硬风险 R3）
SAMPLE_WARNING_PAPERS = 3
# 路径长度上限：TopN
PATH_TOP_N = 15


def _coerce_difficulty(value) -> int | None:
    """拆题 LLM 给的难度归一：仅接受 1~5 整数；None/越界/非数 → None（入库回退题型默认档）。"""
    if isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 5 else None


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
        await commit_or_flush(db)
        await db.refresh(paper)
        return paper

    async def get_paper(self, paper_id: int, db: AsyncSession, *, lock: bool = False) -> ExamPaper | None:
        query = select(ExamPaper).filter_by(id=paper_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return (await db.execute(query)).scalar_one_or_none()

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
        await commit_or_flush(db)

    async def replace_paper_questions(
        self, paper_id: int, questions: list[dict], db: AsyncSession
    ) -> int:
        """解析结果落表（pending_confirm 阶段）；轮询幂等由调用方先查状态保证。

        questions 为 ai PaperParseResult.questions 的 dict 列表。
        """
        # 绑定参数占位符删除旧题（轮询重放时全量替换，保持幂等）
        if await self.get_paper(paper_id, db) is None:
            raise ValueError('试卷不存在或不属于当前账号')
        # raw-sql: allowed after owner-scoped get_paper; only deletes that paper's questions.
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
                question_difficulty=_coerce_difficulty(q.get("difficulty")),
                kg_node_name=q.get("kg_node_name"),
                kg_node_uid=q.get("kg_node_uid"),
                match_type=q.get("match_type"),
                confidence=float(q["confidence"]) if q.get("confidence") is not None else None,
            ))
        await commit_or_flush(db)
        return len(questions)

    async def list_questions(self, paper_id: int, db: AsyncSession) -> list[ExamQuestion]:
        return list((await db.execute(
            select(ExamQuestion)
            .filter_by(paper_id=paper_id)
            .order_by(ExamQuestion.id.asc())
        )).scalars())

    async def get_question(self, question_id: int, db: AsyncSession, *, lock: bool = False) -> ExamQuestion | None:
        query = select(ExamQuestion).filter_by(id=question_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return (await db.execute(query)).scalar_one_or_none()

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
        await commit_or_flush(db)
        await db.refresh(q)
        return q

    async def set_question_answer(self, question_id: int, answer: str, db: AsyncSession) -> ExamQuestion | None:
        """人工改参考答案（卷题入库确认面板）：只动 answer 列，不影响挂接"""
        q = await self.get_question(question_id, db)
        if q is None:
            return None
        q.answer = answer
        await commit_or_flush(db)
        await db.refresh(q)
        return q

    async def store_answers(self, paper_id: int, answers: dict[str, str], db: AsyncSession) -> int:
        """按卷内题号把生成的参考答案写回 exam_questions.answer（供确认面板复核、ingest 复用）。

        只补空答案的题（不覆盖卷面已有答案与人工已改）；返回写入题数。
        """
        if not answers:
            return 0
        stored = 0
        for q in await self.list_questions(paper_id, db):
            if q.answer:
                continue
            answer = answers.get(q.question_no)
            if answer:
                q.answer = answer
                stored += 1
        if stored:
            await commit_or_flush(db)
        return stored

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
        await commit_or_flush(db)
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
        await commit_or_flush(db)
        try:
            os.unlink(paper.file_path)
        except OSError:
            pass
        return True

    # ------------------------------------------------------------------
    # M3：卷题入库可练
    # ------------------------------------------------------------------

    async def save_paper_text(self, paper_id: int, text: str, db: AsyncSession) -> None:
        """试卷 markdown 全文落列（解析回写时；confirm 后切片进检索域的原料）"""
        paper = await self.get_paper(paper_id, db)
        if paper is None:
            return
        paper.paper_text = text
        await commit_or_flush(db)

    async def count_ingested(self, paper_id: int, db: AsyncSession) -> int:
        """该卷已入库题库的题目数（详情页展示与幂等判断）"""
        rows = (await db.execute(
            select(Question.question_id).filter_by(source_paper_id=paper_id)
        )).scalars()
        return len(list(rows))

    async def count_ingested_batch(self, db: AsyncSession) -> dict[int, int]:
        """全部卷子的已入库题数（清单页一次 group by，避免 N+1）"""
        rows = (await db.execute(
            select(Question.source_paper_id, func.count(Question.question_id))
            .where(Question.source_paper_id.is_not(None))
            .group_by(Question.source_paper_id)
        )).all()
        return {int(pid): int(cnt) for pid, cnt in rows if pid is not None}

    async def get_course_by_graph(self, kg_graph_id: int, db: AsyncSession) -> Course | None:
        return (await db.execute(
            select(Course).filter_by(kg_id=kg_graph_id)
        )).scalars().first()

    async def ingest_paper_questions(
        self,
        paper: ExamPaper,
        course: Course,
        answers: dict[str, str],
        db: AsyncSession,
    ) -> dict:
        """把已挂接且有可用答案的卷题写入 questions（幂等：同卷同题干已存在则跳过）。

        answers 为 ai 生成的 {卷内题号: 参考答案}，仅补卷面无答案的题。
        删试卷不级联删已入库题——入库即成题库资产，做题记录不受试卷生命周期影响。
        """
        questions = await self.list_questions(paper.id, db)
        existing = (await db.execute(
            select(Question.question_description).filter_by(source_paper_id=paper.id)
        )).scalars()
        existing_contents = set(existing)

        # 难度优先用拆题 LLM 按内容的估值；未给/越界则回退题型默认档（1~5）
        DIFFICULTY = {"true_false": 1, "single_choice": 2, "multiple_choice": 2,
                      "fill_blank": 2, "Q_A": 3}
        # 题型码对齐判分服务的白名单（practice_service.OBJECTIVE/FILL/QA_TYPES）：
        # 拆题映射的 fill_blank 入库为 Fill_blanks（seed 题库同款），否则提交判分直接 ValueError
        TYPECODE = {"fill_blank": "Fill_blanks"}

        ingested = 0
        skipped_duplicated = 0
        lint_flagged = 0
        skipped_unlinked = 0
        skipped_no_answer = 0
        skipped_source_review = 0
        for q in questions:
            if question_requires_review(q):
                skipped_source_review += 1
                continue
            if not q.kg_node_name:
                skipped_unlinked += 1
                continue
            if q.content in existing_contents:
                skipped_duplicated += 1
                continue
            answer = q.answer or answers.get(q.question_no)
            if not answer:
                skipped_no_answer += 1
                continue
            db.add(Question(
                question_description=q.content,
                question_answer=answer,
                question_options=json.loads(q.options) if q.options else None,
                question_type=TYPECODE.get(q.question_type, q.question_type if q.question_type != "unknown" else "Q_A"),
                question_difficulty=(q.question_difficulty if _coerce_difficulty(q.question_difficulty) is not None
                                     else DIFFICULTY.get(q.question_type, 3)),
                course_id=course.course_id,
                kg_id=paper.kg_graph_id,
                kg_node_name=q.kg_node_name,
                kg_node_uid=q.kg_node_uid,
                source_paper_id=paper.id,
            ))
            existing_contents.add(q.content)
            ingested += 1
            opts = json.loads(q.options) if q.options else []
            if lint_question(q.question_type, q.content, opts, answer):
                lint_flagged += 1
        if ingested:
            await commit_or_flush(db)
        return {
            "ingested": ingested,
            "skipped_unlinked": skipped_unlinked,
            "skipped_no_answer": skipped_no_answer,
            "skipped_source_review": skipped_source_review,
            "skipped_duplicated": skipped_duplicated,
            # 选项质量 lint 命中题数（卷题入库规范清理立项 M2）：已入库，确认面板此前已标黄
            "lint_flagged": lint_flagged,
        }

    # ------------------------------------------------------------------
    # M2：多卷聚合 + 复习路径（纯规则引擎）
    # ------------------------------------------------------------------

    async def get_rescue_overview(self, stu_id: int, db: AsyncSession, kg_graph_id: int | None = None) -> dict:
        """聚合全部 completed 卷子，输出 ROI 排序的复习路径 TopN。

        ROI = 考频权重 × 分值权重 × (1 − 掌握度)
          - 考频权重 = 考过卷数 / 总卷数
          - 分值权重 = 该点平均每卷分值 / 全体最大平均每卷分值
          - 掌握度仅采用学生当前课程图、同名、UID兼容且answered_count>0的账本；否则按0并标
            mastery_known=False（"没做过题"与"做了全错"在界面上分开说明）
        """
        papers = await self.list_papers_by_status("completed", db)
        if kg_graph_id is not None:
            papers = [p for p in papers if p.kg_graph_id == kg_graph_id]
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
        paper_graphs = {p.id: p.kg_graph_id for p in papers}
        stats: dict[tuple[int, str], dict] = defaultdict(
            lambda: {"papers": set(), "questions": 0, "score": 0.0, "uids": set()})
        for q in questions:
            if not q.kg_node_name:
                continue
            s = stats[(paper_graphs[q.paper_id], q.kg_node_name)]
            if q.kg_node_uid:
                s["uids"].add(q.kg_node_uid)
            s["papers"].add(q.paper_id)
            s["questions"] += 1
            if q.score is not None:
                s["score"] += float(q.score)

        total_papers = len(papers)
        max_avg = max(
            (s["score"] / len(s["papers"]) for s in stats.values() if s["papers"]),
            default=0.0,
        )

        # 名字仍是关联主键，图与UID只核对身份，不跨图/课程挑较高掌握度。
        from app.services.mastery_service import _utcnow, effective_degree
        now = _utcnow()
        mastery_map = {}
        for gid in sorted({p.kg_graph_id for p in papers}):
            courses = list((await db.execute(select(Course).filter_by(kg_id=gid))).scalars())
            if len(courses) != 1:
                continue  # 无当前课程或同图绑多课程，无法确定个人账本归属。
            course = courses[0]
            rows = (await db.execute(select(StudentKnowledgeMastery).filter_by(
                stu_id=stu_id, course_id=course.course_id, kg_id=gid
            ).where(StudentKnowledgeMastery.answered_count > 0))).scalars()
            for row in rows:
                mastery_map[(gid, row.kg_node_name)] = (
                    round(effective_degree(
                        row.kg_degree, row.answered_count,
                        getattr(row, "last_answered_at", None), now,
                    ) / 5, 2),
                    row.kg_node_uid)

        items = []
        for (gid, name), s in stats.items():
            paper_count = len(s["papers"])
            avg_score = s["score"] / paper_count
            identity_conflict = len(s["uids"]) > 1
            uid = next(iter(s["uids"])) if len(s["uids"]) == 1 else None
            record = mastery_map.get((gid, name))
            known = bool(record is not None and not identity_conflict and (
                uid is None or not record[1] or uid == record[1]))
            mastery = record[0] if known else 0.0
            freq_ratio = paper_count / total_papers
            score_ratio = (avg_score / max_avg) if max_avg > 0 else 0.0
            roi = round(freq_ratio * score_ratio * (1 - mastery), 4)
            items.append({
                "kg_node_name": name,
                "kg_id": gid,
                "kg_node_uid": uid,
                "identity_conflict": identity_conflict,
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

        items.sort(key=lambda x: (-x["roi"], -x["total_score"], x["kg_node_name"], x["kg_id"]))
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
