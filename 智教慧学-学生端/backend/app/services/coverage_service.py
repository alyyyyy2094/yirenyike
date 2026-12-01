"""题库覆盖缺口分析 — 覆盖度全景（M1 只读）+ 缺口补题草稿生成（M2 双锚定）

设计：docs/plans/一人一课-题库覆盖缺口分析.md。
- 三档覆盖口径 = "有题"：红=零题 / 黄=1~2 题 / 绿≥3 题——与掌握度染色同视觉语言
  但语义不同（题源口径非掌握度口径），前端图例明牌区分；
- 章节聚合复用 MasteryService._parse_hierarchy 的"包含"边层级口径（子章节知识点
  并入顶级章节，与掌握度层级聚合同源）；
- 缺口优先级（拍板记录 2）：零题节点里"有作答且掌握度低"的最痛置顶（mastery<0.3
  升序），其余零题按章节顺序——与期末急救 ROI 思想同源；
- 缺口补题双锚定（M2）：内容锚定教材切片（chunk 实体标注命中该节点）+ 风格锚定
  同课程最近题 few-shot；LLM 只产草稿（kg_node_name 由服务端强制为缺口节点，不信
  LLM 挑名），入库走 practice/questions/ingest 确认制（与视频笔记出题同一落库口）。
- 视图每次实时查询不缓存（缺口随图谱治理/卷题入库动态变化，诚实边界）。
"""

from app.core.account_scope import service_headers
import logging
from typing import Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.document_chunk import DocumentChunkRow
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.models.course import Course
from app.services.mastery_service import MasteryService
from app.services.course_scope import load_scope, matches

logger = logging.getLogger(__name__)

TIER_UNCOVERED = "uncovered"  # 红：零题
TIER_THIN = "thin"            # 黄：1~2 题
TIER_COVERED = "covered"      # 绿：≥3 题

MAX_GAP_QUESTIONS = 5     # 单次出题数上限
MAX_SLICE_CHARS = 6000    # 内容锚定切片总长截断
MAX_STYLE_EXAMPLES = 3    # 风格锚定样题数
AI_TIMEOUT = 180.0        # LLM 出题超时窗


def _tier(question_count: int) -> str:
    if question_count <= 0:
        return TIER_UNCOVERED
    if question_count <= 2:
        return TIER_THIN
    return TIER_COVERED


class CoverageService:
    """覆盖度全景与缺口补题草稿。纯只读分析 + 草稿生成，不直接写 questions。"""

    async def coverage(self, stu_id: int, course_id: int, db: AsyncSession) -> dict:
        """覆盖度全景：节点级题数 + 章节聚合 + 缺口优先清单（实时查询零缓存）。"""
        ms = MasteryService()
        try:
            course, data, nodes = await load_scope(db, course_id)
        except (ValueError, RuntimeError):
            data = None
        if data is None:
            # 图不可用/课程未绑图：明牌降级为空全景，不猜不美化
            return {
                "course_id": course_id,
                "graph_available": False,
                "summary": {"total_nodes": 0, "uncovered": 0, "thin": 0, "covered": 0},
                "chapters": [],
                "priority_gaps": [],
            }

        hierarchy = ms._parse_hierarchy(data)

        # 题数：按挂接名分组计数（course 内）
        questions = (await db.scalars(select(Question).where(Question.course_id == course_id))).all()
        count_map = {}
        for q in questions:
            if matches(q, course, nodes):
                count_map[q.kg_node_name] = count_map.get(q.kg_node_name, 0) + 1

        # 掌握度（缺口优先级排序用）：0~5 度归一 0~1，P2 时间衰减在读取层实时生效
        from app.services.mastery_service import _utcnow, effective_degree
        now = _utcnow()
        mastery_rows = (await db.scalars(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == stu_id,
                StudentKnowledgeMastery.course_id == course_id,
            )
        )).all()
        mastery_map = {
            m.kg_node_name: round(effective_degree(
                m.kg_degree, m.answered_count,
                getattr(m, "last_answered_at", None), now,
            ) / 5, 2)
            for m in mastery_rows
            if m.answered_count > 0 and matches(m, course, nodes)
        }

        chapters: list[dict] = []
        summary = {"total_nodes": 0, "uncovered": 0, "thin": 0, "covered": 0}
        all_uncovered: list[dict] = []
        # 多父知识点去重：KG 构建管线中同一知识点可被多个章节"包含"（教材多节
        # 讲同一概念），递归收集会按父章节重复产出——覆盖视图按知识点唯一化
        # （挂接/题库/掌握度全部按名字聚合，"这个知识点有没有题"天然按名字唯一）
        seen: set[str] = set()

        groups = []
        for chapter in hierarchy["top_level_chapters"]:
            kps: list[str] = []
            self._collect_knowledge_points(chapter, hierarchy, kps, seen)
            groups.append((chapter.get("name", ""), kps))
        # 章节树不可达的真实知识点也必须明牌计数，不伪造章节归属。
        unassigned = [name for name, node in nodes.items()
                      if node.get("type") != "Chapter" and name not in seen]
        if unassigned:
            groups.append(("未挂接章节", unassigned))
        for chapter_name, kps in groups:
            node_rows = []
            for name in kps:
                if not name:
                    continue
                cnt = count_map.get(name, 0)
                tier = _tier(cnt)
                summary["total_nodes"] += 1
                summary[tier] += 1
                mastery = mastery_map.get(name)
                node_rows.append({
                    "kg_node_name": name,
                    "question_count": cnt,
                    "tier": tier,
                    "mastery": mastery,
                })
                if tier == TIER_UNCOVERED:
                    all_uncovered.append({
                        "kg_node_name": name,
                        "chapter": chapter_name,
                        "mastery": mastery,
                    })
            # 章内排序：缺口前置（红→黄→绿），同档按掌握度低在前（无掌握度排后）
            node_rows.sort(key=lambda r: (r["tier"] != TIER_UNCOVERED,
                                          r["tier"] != TIER_THIN,
                                          r["mastery"] is None,
                                          r["mastery"] if r["mastery"] is not None else 1.0))
            uncovered_cnt = sum(1 for r in node_rows if r["tier"] == TIER_UNCOVERED)
            chapters.append({
                "name": chapter_name,
                "total_nodes": len(node_rows),
                "uncovered": uncovered_cnt,
                "nodes": node_rows,
            })

        # 缺口优先清单（拍板记录 2）：有作答且掌握 <0.3 的零题节点最痛，置顶升序；
        # 其余零题保持章节顺序。只列零题——黄档"有题但薄"不属于"没题练"。
        def gap_rank(g: dict) -> tuple:
            m = g["mastery"]
            if m is not None and m < 0.3:
                return (0, m)
            return (1, 0.0)

        all_uncovered.sort(key=gap_rank)
        return {
            "course_id": course_id,
            "graph_available": True,
            "summary": summary,
            "chapters": chapters,
            "priority_gaps": all_uncovered,
        }

    async def generate_gap_questions(self, stu_id: int, course_id: int,
                                     kg_node_name: str, count: int, db: AsyncSession) -> dict:
        """缺口补题草稿（M2 双锚定）：教材切片锚内容 + 同课程近题锚风格，草稿不入库。"""
        course, data, nodes = await load_scope(db, course_id)
        if kg_node_name not in nodes:
            raise ValueError("知识点不属于当前图或名字有歧义")
        if not kg_node_name:
            raise ValueError("缺少知识点名称")
        count = max(1, min(count, MAX_GAP_QUESTIONS))

        ms = MasteryService()
        graph_name = await ms._get_graph_name(course_id, db)
        if graph_name is None:
            raise ValueError("课程未绑定基准图，无法定位教材切片")
        graph_row = (await db.execute(
            select(KgGraph).where(KgGraph.graph_name == graph_name)
        )).scalar_one_or_none()
        slices = await self._node_slices(db, graph_row.id if graph_row else None, kg_node_name)
        if not slices:
            raise ValueError(f"未找到「{kg_node_name}」的教材切片，无法做内容锚定——请先在知识库导入相关教材")

        content = await self._build_content(kg_node_name, slices, course_id, db)
        drafts = await self._call_ai(content, count)

        # 挂接强制为缺口节点（红线 6 口径的名字来自覆盖查询的图节点出口，不信 LLM 挑名）
        for d in drafts:
            d["kg_node_name"] = kg_node_name
            d["kg_id"] = course.kg_id
            d["kg_node_uid"] = nodes[kg_node_name].get("uid")
        return {
            "kg_node_name": kg_node_name,
            "drafts": drafts,
            "sources": [{"chapter_path": s.get("chapter_path"), "source": s.get("source")}
                        for s in slices],
        }

    async def _node_slices(self, db: AsyncSession, kg_graph_id: Optional[int],
                           kg_node_name: str, limit: int = 2) -> list[dict]:
        """内容锚定切片：实体标注命中该节点的教材切片（闪卡出处同口径）。"""
        if kg_graph_id is None:
            return []
        chunks = (await db.scalars(
            select(DocumentChunkRow).where(DocumentChunkRow.kg_graph_id == kg_graph_id)
        )).all()
        slices: list[dict] = []
        for chunk in chunks:
            meta = chunk.chunk_metadata or {}
            if kg_node_name in (meta.get("entities") or []):
                slices.append({
                    "chunk_text": (chunk.chunk_text or "").strip(),
                    "chapter_path": meta.get("chapter_path"),
                    "source": meta.get("source"),
                })
                if len(slices) >= limit:
                    break
        return slices

    async def _build_content(self, kg_node_name: str, slices: list[dict],
                             course_id: int, db: AsyncSession) -> str:
        """双锚定 prompt 内容：切片正文（截断）+ 同课程最近题风格示例。"""
        parts: list[str] = [f"请只针对知识点「{kg_node_name}」出题，内容严格限定在以下教材切片范围内："]
        used = 0
        for s in slices:
            text = (s["chunk_text"] or "")[: MAX_SLICE_CHARS - used]
            if not text:
                continue
            used += len(text)
            path = s.get("chapter_path") or s.get("source") or "教材切片"
            parts.append(f"【教材切片 · {path}】\n{text}")
            if used >= MAX_SLICE_CHARS:
                break
        examples = await self._style_examples(course_id, db)
        parts.append("【本课程已有题风格示例（仅参考题型与表述风格，不要出与示例相同的题）】")
        for ex in examples:
            options = "\n".join(ex["options"]) if ex["options"] else "（无选项）"
            parts.append(f"- {ex['description']}\n{options}\n答案：{ex['answer']}")
        return "\n\n".join(parts)

    @staticmethod
    async def _style_examples(course_id: int, db: AsyncSession, limit: int = MAX_STYLE_EXAMPLES) -> list[dict]:
        """风格锚定样题：同课程最近入库的单选题（有选项才好模仿格式），不足补任意题。"""
        rows = (await db.scalars(
            select(Question)
            .where(Question.course_id == course_id,
                   Question.kg_id == select(Course.kg_id).where(Course.course_id == course_id).scalar_subquery(),
                   Question.question_type == "single_choice")
            .order_by(Question.question_id.desc())
            .limit(limit)
        )).all()
        if len(rows) < limit:
            extra = (await db.scalars(
                select(Question)
                .where(Question.course_id == course_id,
                       Question.kg_id == select(Course.kg_id).where(Course.course_id == course_id).scalar_subquery(),
                       Question.question_type != "single_choice")
                .order_by(Question.question_id.desc())
                .limit(limit - len(rows))
            )).all()
            rows = list(rows) + list(extra)
        return [{
            "description": r.question_description[:200],
            "options": [str(o) for o in (r.question_options or [])][:4],
            "answer": r.question_answer[:100],
        } for r in rows]

    @staticmethod
    async def _call_ai(content: str, count: int) -> list[dict]:
        """转发 ai 共用出题端点（五题型格式纪律在 ai 侧净化，入库前 backend 还会二次净化）。"""
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=AI_TIMEOUT) as client:
                resp = await client.post(
                    f"{settings.AI_SERVICE_URL}/questions/generate",
                    headers=service_headers(),
                    json={"content": content, "count": count},
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise RuntimeError(f"AI 出题服务不可用：{exc}") from exc
        questions = data.get("questions") if isinstance(data, dict) else None
        return [q for q in (questions or []) if isinstance(q, dict)]

    @staticmethod
    def _collect_knowledge_points(chapter: dict, hierarchy: dict, out: list, seen: set,
                                  visited: Optional[set] = None) -> None:
        """子树知识点并集（顶级章直属 + 子章节递归，与掌握度层级聚合同口径）。

        seen 按名字全局去重：多父知识点（同一名被多个章节"包含"，KG 构建产物
        中约占 1/3）只在首次遇到的章节下产出一行——重复行对覆盖视图无意义
        （同名知识点挂接/题库/掌握度完全相同）。
        """
        if visited is None:
            visited = set()
        chapter_id = chapter.get("id")
        if chapter_id in visited:
            return
        visited.add(chapter_id)
        for kp in hierarchy["chapter_knowledge_points"].get(chapter_id, []):
            name = kp.get("name")
            if name and name not in seen:
                seen.add(name)
                out.append(name)
        for child in hierarchy["chapter_children"].get(chapter.get("id"), []):
            CoverageService._collect_knowledge_points(child, hierarchy, out, seen, visited)
