"""RAG Pipeline — 三阶段排序（向量检索 → 图信号融合 → reranker 精排）"""

import logging
from dataclasses import dataclass, field
from enum import Enum

import asyncpg

from app.config import settings, get_pgvector_dsn
from app.account_scope import current_student
from app.engines.rag.embedding import EmbeddingClient
from app.engines.rag.reranker import RerankerClient

logger = logging.getLogger(__name__)

# 进程级 asyncpg 池：由 lifespan 初始化；测试/单脚本未初始化时回退单连接。
_rag_pool: asyncpg.Pool | None = None


async def init_rag_pool(dsn: str | None = None) -> None:
    global _rag_pool
    if _rag_pool is not None:
        return
    try:
        _rag_pool = await asyncpg.create_pool(dsn or get_pgvector_dsn(), min_size=1, max_size=5)
    except Exception:
        logger.exception("RAG pgvector 连接池初始化失败，回退单连接")
        _rag_pool = None


async def close_rag_pool() -> None:
    global _rag_pool
    pool, _rag_pool = _rag_pool, None
    if pool is not None:
        await pool.close()


def set_rag_pool(pool) -> None:
    """测试注入替身；生产由 init_rag_pool 创建。"""
    global _rag_pool
    _rag_pool = pool


def _build_mastery_lookup(reader_profile: dict | None) -> dict[str, float]:
    """展平 reader_profile 为 {节点名: 掌握度}（跨图同名取最小值=最薄弱优先）

    reader_profile 形如 {graph_name: {node_name: {mastery, answered_count, uid}}}，
    由 backend 服务端构建注入（与 search_kg 标注同源）。仅含 answered_count>0 的
    记录（未作答不等于薄弱）；非法 mastery 值忽略。
    """
    lookup: dict[str, float] = {}
    for nodes in (reader_profile or {}).values():
        if not isinstance(nodes, dict):
            continue
        for name, state in nodes.items():
            if not isinstance(state, dict) or state.get("answered_count", 0) <= 0:
                continue
            m = state.get("mastery")
            if not isinstance(m, (int, float)):
                continue
            if name not in lookup or m < lookup[name]:
                lookup[name] = float(m)
    return lookup


def compute_personal_factor(
    entities: list[str],
    mastery_lookup: dict[str, float],
    alpha: float,
) -> float:
    """个人相关度因子（个性化落地方案方向三 3.2 薄弱加权检索）

    - 命中的知识点按最薄弱者计（薄弱前移）：factor = 1 + α × (1 − mastery)
    - 已掌握（>0.8）恒乘 0.7 阻尼后移，给薄弱/未学相关素材让出名额
    - α≤0（配置关闭）、无画像、无命中实体 → 恒 1.0，行为与未加权完全一致（冷启动纪律）
    """
    if alpha <= 0 or not mastery_lookup or not entities:
        return 1.0
    masteries = [mastery_lookup[e] for e in entities if e in mastery_lookup]
    if not masteries:
        return 1.0
    m = min(masteries)
    if m > 0.8:
        return 0.7
    return 1.0 + alpha * (1.0 - m)


class DetailLevel(str, Enum):
    TEXT = "text"
    ENTITIES = "entities"
    SUBGRAPH = "subgraph"


@dataclass
class ChunkResult:
    """候选切片 — 三阶段逐步填充评分"""
    chunk_id: int
    text: str
    metadata: dict
    entities: list[str] = field(default_factory=list)
    chapter_path: str = ""
    source: str = ""  # 资料来源（原始文件名，对齐 metadata.source）
    kg_graph_id: int | None = None  # 切片所属图（图信号融合按此图查度数，STATUS 问题 4）

    # Stage 1 - 向量检索
    cosine_score: float = 0.0

    # Stage 2 - 图信号融合
    graph_distance: int = -1
    graph_degree: float = 0.0
    fused_score: float = 0.0

    # Stage 3 - Reranker
    rerank_score: float = 0.0


class RagPipeline:
    """RAG 查询管道 — 串联 embedding → pgvector → 图信号 → reranker

    用法:
        pipeline = RagPipeline()
        result = await pipeline.run("什么是共享栈", top_k=5)
    """

    def __init__(
        self,
        embedder: EmbeddingClient | None = None,
        pg_dsn: str = "",
        reranker: RerankerClient | None = None,
    ):
        self.embedder = embedder or EmbeddingClient(
            query_prefix="Represent this sentence for searching relevant passages: ",
        )
        self.pg_dsn = pg_dsn or get_pgvector_dsn()
        self.reranker = reranker or RerankerClient()

    async def run(
        self,
        query: str,
        top_k: int = 5,
        detail_level: DetailLevel = DetailLevel.TEXT,
        course_id: int | None = None,
        kg_graph_ids: list[int] | None = None,
        reader_profile: dict | None = None,
    ) -> str:
        """执行完整 RAG 查询

        Args:
            query: 用户问题
            top_k: 最终返回片段数
            detail_level: 详细程度
            course_id: 按课程过滤（可选）
            kg_graph_ids: 按知识图谱 ID 过滤（可选，None 或空列表不过滤）
            reader_profile: 服务端读者画像（薄弱加权检索，可选；None/空 = 不加权）
        """
        # Stage 1: 查询向量化 + pgvector 粗排
        query_vec = await self.embedder.encode(query)
        candidates = await self._vector_search(query_vec, course_id=course_id, kg_graph_ids=kg_graph_ids)

        if not candidates:
            return self._empty_result(query)

        # Stage 2: 图信号融合 + 个人相关度
        fused = await self._graph_fusion(candidates, reader_profile=reader_profile)

        # Stage 3: Reranker 精排
        ranked = await self._rerank_final(query, fused, top_k)

        # 格式化输出
        return self._format_output(query, ranked, detail_level)

    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
        course_id: int | None = None,
        kg_graph_ids: list[int] | None = None,
        source_names: list[str] | None = None,
        reader_profile: dict | None = None,
    ) -> list[ChunkResult]:
        """检索并返回结构化切片（与 run() 同一三阶段管道，不做展示格式化）

        供 prompt 注入等程序化消费：调用方拿到 ChunkResult（text/chapter_path/
        source/entities/各阶段评分）自行组织上下文。source_names 指定后检索域
        收敛到该资料（deep "指定笔记问答"）。reader_profile 传入时融合阶段叠加
        个人相关度（薄弱前移、已掌握阻尼，见 compute_personal_factor）。
        """
        query_vec = await self.embedder.encode(query)
        candidates = await self._vector_search(
            query_vec, course_id=course_id, kg_graph_ids=kg_graph_ids, source_names=source_names,
            # 指定资料 = 检索域已显式收敛（可能是试卷），不再排除试卷切片
            exclude_exam=not source_names,
        )
        if not candidates:
            return []
        fused = await self._graph_fusion(candidates, reader_profile=reader_profile)
        return await self._rerank_final(query, fused, top_k)

    # ── 向量检索 ──────────────────────────────────────────────

    async def _vector_search(
        self,
        query_vec: list[float],
        course_id: int | None = None,
        kg_graph_ids: list[int] | None = None,
        limit: int | None = None,
        source_names: list[str] | None = None,
        exclude_exam: bool = True,
    ) -> list[ChunkResult]:
        """pgvector ANN 搜索 — 余弦距离

        Args:
            kg_graph_ids: 按知识图谱 ID 过滤（可选，None 或空列表不过滤）
            source_names: 按资料来源过滤（原始文件名，对齐 metadata->>'source'；
                指定后检索域收敛到该资料——deep "指定笔记问答" 的过滤通道）
            exclude_exam: 默认 True——排除试卷切片（metadata source_type='exam'，
                期末急救的试卷资料），保持默认"教材参考"检索域纯净；
                source_names 指定资料时调用方应传 False（指定卷子时正要检索它）
        """
        if limit is None:
            limit = settings.RAG_VECTOR_TOP_K
        pooled = _rag_pool is not None
        conn = None
        try:
            conn = await (_rag_pool.acquire() if pooled else asyncpg.connect(self.pg_dsn))
            try:
                query_vec_str = str(query_vec)
                rows = await conn.fetch(
                    """
                    SELECT id, chunk_text, metadata, kg_graph_id,
                           embedding <=> $1::vector AS distance
                    FROM document_chunks
                    WHERE embedding IS NOT NULL
                      AND (is_public=true OR owner_id=$7)
                      AND ($2::bigint IS NULL OR course_id = $2)
                      AND ($4::bigint[] IS NULL OR kg_graph_id = ANY($4))
                      AND ($5::text[] IS NULL OR metadata->>'source' = ANY($5))
                      AND ($6::bool = false OR COALESCE(metadata->>'source_type','') <> 'exam')
                    ORDER BY distance ASC
                    LIMIT $3
                    """,
                    query_vec_str,
                    course_id,
                    limit,
                    kg_graph_ids if kg_graph_ids else None,
                    source_names if source_names else None,
                    exclude_exam,
                    current_student.get(),
                )
                # Fallback: if course_id filter yields nothing but kg_graph_ids
                # has data, retry without course_id (course_id may be NULL in DB)
                if not rows and course_id is not None and kg_graph_ids:
                    rows = await conn.fetch(
                        """
                        SELECT id, chunk_text, metadata, kg_graph_id,
                               embedding <=> $1::vector AS distance
                        FROM document_chunks
                        WHERE embedding IS NOT NULL
                          AND (is_public=true OR owner_id=$6)
                          AND kg_graph_id = ANY($3)
                          AND ($4::text[] IS NULL OR metadata->>'source' = ANY($4))
                          AND ($5::bool = false OR COALESCE(metadata->>'source_type','') <> 'exam')
                        ORDER BY distance ASC
                        LIMIT $2
                        """,
                        query_vec_str,
                        limit,
                        kg_graph_ids,
                        source_names if source_names else None,
                        exclude_exam,
                        current_student.get(),
                    )
                results = []
                for row in rows:
                    meta = row["metadata"]
                    if isinstance(meta, str):
                        import json
                        meta = json.loads(meta) if meta else {}
                    elif meta is None:
                        meta = {}
                    entities = meta.get("entities", [])
                    chapter_path = meta.get("chapter_path", "")
                    results.append(ChunkResult(
                        chunk_id=row["id"],
                        text=row["chunk_text"],
                        metadata=meta,
                        entities=entities,
                        chapter_path=chapter_path,
                        source=meta.get("source", ""),
                        cosine_score=1.0 - float(row["distance"]),
                        kg_graph_id=row["kg_graph_id"],
                    ))
                return results
            finally:
                if pooled:
                    await _rag_pool.release(conn)
                else:
                    await conn.close()
        except Exception as e:
            logger.error("Vector search failed: %s", e)
            return []

    # ── 图信号融合 ───────────────────────────────────────────

    async def _graph_fusion(
        self,
        candidates: list[ChunkResult],
        reader_profile: dict | None = None,
    ) -> list[ChunkResult]:
        """乘法融合评分: score = cosine × (1 + α × degree − β × hub) × 个人相关度

        图信号从 AGE 获取（通过 psycopg2 + cypher 查询）。
        2026-10-07 由乘性惩罚（cosine × degree_factor）改为乘性增益——原式会把
        "新并入笔记/低度实体"的切片系统性压出结果集（实测余弦第一名沉底），
        违背"合并内容进检索域"的承诺；增益式保持"越核心越靠前"为加分项，
        无实体/零度（冷启动）退化为纯余弦排序，行为不降级。
        2026-12-01 27 概念事实卡评估：度增益把部分核心证据挤出 top-3/top-5，
        默认 `RAG_FUSION_ALPHA=0`；新增 `RAG_HUB_PENALTY_ALPHA` 温和惩罚高
        度实体，top-5 平均度因子下降且 hit@3/hit@5 不降。参数都可通过环境
        变量复评，不改变冷启动退化路径。
        2026-10-09 叠加个人相关度（个性化方向三 3.2）：reader_profile 命中的
        切片按最薄弱知识点前移、已掌握（>0.8）阻尼后移；无画像/无命中因子恒 1，
        退化路径（无实体/AGE 失败→纯余弦）不叠加，保持现状行为。
        2026-10-10 多图治本（STATUS 问题 4）：切片按自身 kg_graph_id 分组，
        度数查各自所属图（原实现对全部实体只查"第一张图"，多图语义不一致）；
        无图身份/该图解析或查询失败 → 该切片图因子 0（退纯余弦+个人相关度）。
        """
        if not candidates:
            return []

        # 按切片所属图分组收集实体（kg_graph_id=None 的切片不参与图信号）
        entities_by_graph: dict[int, set[str]] = {}
        for c in candidates:
            if c.kg_graph_id is not None:
                entities_by_graph.setdefault(c.kg_graph_id, set()).update(c.entities)

        graph_infos: dict[int, dict] = {}
        if entities_by_graph:
            grouped = {gid: sorted(entities) for gid, entities in entities_by_graph.items() if entities}
            if grouped:
                try:
                    graph_infos = await self._query_age_graph(grouped)
                except Exception as e:
                    logger.warning("AGE query failed, fallback to pure vector sort: %s", e)
                    graph_infos = {}

        mastery_lookup = _build_mastery_lookup(reader_profile)

        # 为每个候选计算融合分（图因子用切片自己图的度数信息）
        for c in candidates:
            info = graph_infos.get(c.kg_graph_id) if c.kg_graph_id is not None else None
            degree_factor = self._graph_degree_factor(c.entities, info) if info else 0.0
            personal = compute_personal_factor(c.entities, mastery_lookup, settings.RAG_PERSONAL_ALPHA)
            graph_factor = (
                1
                + settings.RAG_FUSION_ALPHA * degree_factor
                - settings.RAG_HUB_PENALTY_ALPHA * degree_factor
            )
            c.fused_score = c.cosine_score * graph_factor * personal

        candidates.sort(key=lambda c: c.fused_score, reverse=True)
        return candidates[:settings.RAG_FUSION_TOP_K]

    def _graph_degree_factor(
        self, entities: list[str], graph_info: dict,
    ) -> float:
        """实体度因子 ∈ [0, 1] — 反映实体在网络中的核心度（作融合增益项）"""
        if not entities or not graph_info.get("max_degree", 0):
            return 0.0
        degrees = graph_info.get("entity_degrees", {})
        if not degrees:
            return 0.0
        avg_degree = sum(degrees.get(e, 0) for e in entities) / len(entities)
        max_deg = graph_info["max_degree"]
        from math import log
        return (log(avg_degree + 1) / log(max_deg + 1)) if max_deg > 0 else 0.0

    async def _query_age_graph(self, entities_by_graph: dict[int, list[str]]) -> dict[int, dict]:
        """按图查实体出度（通过 asyncio.to_thread 避免阻塞事件循环）

        Args:
            entities_by_graph: {kg_graph_id: [实体名]} — 各图各自实体集
        Returns:
            {kg_graph_id: {"entity_degrees": {实体: 度}, "max_degree": int}}
        """
        import asyncio
        return await asyncio.to_thread(self._query_age_graph_sync, entities_by_graph)

    def _query_age_graph_sync(self, entities_by_graph: dict[int, list[str]]) -> dict[int, dict]:
        """同步按图查询实体出度（STATUS 问题 4 治本：切片用自己图的信号）

        图名由 kg_graphs 表按 id 一次解析（切片携带的 kg_graph_id 是唯一事实源，
        不再依赖"第一张 completed 图"的默认猜测）；解析不到的图直接 absent，
        调用方按空信息处理（该组切片退纯余弦）。实体名经 psycopg3 扩展协议
        参数化下发（问题 6 治本口径，与工程卫生批次对齐）。
        """
        from app.kg_pipeline.age_client import connect_age

        conn = connect_age()
        try:
            with conn.cursor() as cur:
                cur.execute("LOAD 'age'")
                cur.execute("SET search_path TO ag_catalog, public")

                graph_ids = [gid for gid in entities_by_graph if gid is not None]
                if not graph_ids:
                    return {}
                name_by_id = self._resolve_graph_names(cur, graph_ids)
                return self._collect_graph_infos(cur, name_by_id, entities_by_graph)
        finally:
            conn.close()

    def _resolve_graph_names(self, cur, graph_ids: list[int]) -> dict[int, str]:
        """kg_graphs 表按 id 批量解析图名（普通参数化 SQL，一次查询）"""
        cur.execute(
            "SELECT id, graph_name FROM kg_graphs WHERE id = ANY(%s)",
            (graph_ids,),
        )
        return {int(row[0]): row[1] for row in cur.fetchall()}

    def _collect_graph_infos(
        self, cur, name_by_id: dict[int, str], entities_by_graph: dict[int, list[str]],
    ) -> dict[int, dict]:
        """逐图调度数查询组装返回；解析不到的图 absent → 调用方按空信息退纯余弦"""
        graph_infos: dict[int, dict] = {}
        for graph_id, entities in entities_by_graph.items():
            graph_name = name_by_id.get(int(graph_id))
            if not graph_name:
                continue  # 图已删/id 无效：该组 absent → 切片退纯余弦
            graph_infos[int(graph_id)] = self._query_entity_degrees(cur, graph_name, list(entities))
        return graph_infos

    def _query_entity_degrees(self, cur, graph_name: str, entities: list[str]) -> dict:
        """单图实体出度查询（实体名经协议参数化下发；测试通过 mock 本方法注入度数）"""
        from app.kg_pipeline.age_client import execute_cypher
        from app.kg_pipeline.queries import _strip_agtype

        entity_degrees = {ent: 0 for ent in entities}
        if entities:
            # 一次 Cypher 批量取有出边的实体，避免每个实体一次往返；零出边实体保留 0。
            execute_cypher(
                cur, graph_name,
                "MATCH (n:Entity)-[r]->() WHERE n.name IN $names "
                "RETURN n.name, count(r)",
                "name agtype, degree agtype",
                {"names": entities},
            )
            for row in cur.fetchall():
                name = _strip_agtype(row[0])
                degree = int(_strip_agtype(row[1]) or 0)
                if name in entity_degrees:
                    entity_degrees[name] = degree
        return {
            "entity_degrees": entity_degrees,
            "max_degree": max(entity_degrees.values()) if entity_degrees else 0,
        }

    # ── Reranker 精排 ─────────────────────────────────────────

    async def _rerank_final(
        self,
        query: str,
        candidates: list[ChunkResult],
        top_k: int,
    ) -> list[ChunkResult]:
        """BGE-Reranker 重打分"""
        if not candidates:
            return []

        try:
            pairs = [(query, c.text) for c in candidates]
            scores = await self.reranker.rerank(pairs)
            for i, c in enumerate(candidates):
                if i < len(scores):
                    c.rerank_score = scores[i]
            candidates.sort(key=lambda c: c.rerank_score, reverse=True)
        except Exception as e:
            logger.warning("Reranker failed, fallback to fused score sort: %s", e)
            # 如果 reranker 不可用，按融合分排序
            candidates.sort(
                key=lambda c: c.fused_score if c.fused_score != 0.0 else c.cosine_score,
                reverse=True,
            )

        return candidates[:top_k]

    # ── 格式化输出 ─────────────────────────────────────────

    def _empty_result(self, query: str) -> str:
        return f"未在已上传文档中找到与 '{query}' 相关的内容。"

    def _format_output(
        self,
        query: str,
        results: list[ChunkResult],
        detail: DetailLevel,
    ) -> str:
        if not results:
            return self._empty_result(query)

        lines = [
            f"文档检索结果（关键词: {query}，共 {len(results)} 个片段）:\n"
        ]

        for i, r in enumerate(results):
            lines.append(f"--- 片段 {i + 1} ---")
            lines.append(r.text)
            lines.append("")

            if detail == DetailLevel.TEXT:
                continue

            if r.entities:
                lines.append(f"涉及知识点：{'、'.join(r.entities)}")

            if detail == DetailLevel.ENTITIES:
                lines.append("")
                continue

            if r.chapter_path:
                lines.append(f"章节路径：{r.chapter_path}")

            lines.append("")

        return "\n".join(lines)
