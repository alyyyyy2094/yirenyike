"""题目 → 基准图知识点挂接器

严格执行名字挂接纪律（AGENTS.md 红线 6）：hint 先走 normalize_name，再按
"精确 → 子串 → BGE 语义降级"三级匹配基准图节点，每级带置信度；低于
RESCUE_LINK_MIN_CONFIDENCE 的挂接置空，进人工确认页裁决——错归污染复习
路径，宁可空着（设计文档硬风险 R2）。
"""
import asyncio
import logging

from app.config import settings
from app.agent.node_semantic_search import semantic_search_nodes
from app.engines.rag.embedding import EmbeddingClient
from app.exam_pipeline.models import LinkedQuestion, ParsedQuestion
from app.kg_pipeline.pruning import is_valid_node_name, normalize_name
from app.kg_pipeline.queries import GraphQueryError, search_nodes

logger = logging.getLogger(__name__)

# 置信度分级：精确（归一化后全等）> 唯一子串 > 语义（余弦即置信度）
EXACT_CONFIDENCE = 0.98
SUBSTRING_CONFIDENCE = 0.80


def _linked(q: ParsedQuestion, node: dict, match_type: str, confidence: float) -> LinkedQuestion:
    return LinkedQuestion(
        **q.model_dump(),
        kg_node_name=node.get("name"),
        kg_node_uid=node.get("uid"),
        match_type=match_type,
        confidence=confidence,
    )


class NodeLinker:
    """按名字挂接纪律把题目 hint 挂到指定基准图的知识点节点"""

    def __init__(
        self,
        graph_name: str | None = None,
        embedder: EmbeddingClient | None = None,
        min_confidence: float | None = None,
    ):
        self.graph_name = graph_name
        self.embedder = embedder
        self.min_confidence = (
            min_confidence if min_confidence is not None else settings.RESCUE_LINK_MIN_CONFIDENCE
        )

    async def link(self, questions: list[ParsedQuestion]) -> list[LinkedQuestion]:
        """逐题挂接；单题失败保留题目、挂接置空，不中断整卷"""
        results: list[LinkedQuestion] = []
        for q in questions:
            try:
                results.append(await self._link_one(q))
            except Exception as e:
                logger.warning(f"[Exam] Link failed for Q{q.no}, left for manual confirm: {e}")
                results.append(LinkedQuestion(**q.model_dump()))
        linked_count = sum(1 for r in results if r.kg_node_name)
        logger.info(f"[Exam] Linked {linked_count}/{len(results)} questions to knowledge nodes")
        return await self._review_links(results)

    async def _review_links(self, results: list[LinkedQuestion]) -> list[LinkedQuestion]:
        # 名字命中只是召回；同名跨章节或不同存储实现必须再核对题干语境。
        from app.exam_pipeline.link_context import LinkContextReviewer
        return await LinkContextReviewer().review(results, self.graph_name)

    async def _link_one(self, q: ParsedQuestion) -> LinkedQuestion:
        hint = normalize_name(q.knowledge_hint or "")
        if not hint or not is_valid_node_name(hint):
            return LinkedQuestion(**q.model_dump())

        # ① AGE 名字查询（CONTAINS 子串），归一化后全等视为精确命中
        try:
            candidates = await asyncio.to_thread(search_nodes, hint, self.graph_name)
        except GraphQueryError as e:
            logger.warning(f"[Exam] AGE search unavailable, fallback to semantic only: {e}")
            candidates = []

        for c in candidates:
            if str(c.get("name", "")).casefold() == hint.casefold():
                return _linked(q, c, "exact", EXACT_CONFIDENCE)

        # 子串多候选说明 hint 过泛（如"排序"命中全部排序算法），不猜，交给语义/人工
        if len(candidates) == 1:
            return _linked(q, candidates[0], "substring", SUBSTRING_CONFIDENCE)

        # ② BGE 节点名向量语义降级（BGE 不可用时安静放弃，题目留待人工）
        try:
            hits = await semantic_search_nodes(
                q.knowledge_hint,
                graph_names=[self.graph_name] if self.graph_name else None,
                top_k=1,
                embedder=self.embedder,
            )
        except Exception as e:
            logger.warning(f"[Exam] Semantic search unavailable: {e}")
            hits = []
        if hits:
            score = hits[0].get("semantic_score")
            if isinstance(score, (int, float)) and score >= self.min_confidence:
                return _linked(q, hits[0], "semantic", float(score))

        return LinkedQuestion(**q.model_dump())
