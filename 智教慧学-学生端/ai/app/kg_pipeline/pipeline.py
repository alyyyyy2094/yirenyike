"""知识图谱构建 Pipeline — 端到端调度

7 步流程：
1. OCR（仅 PDF）
2. Chunking（携带 heading_path/heading_levels）
3. 章节节点生成（不用 LLM）
4. LLM 知识点抽取（注入章节上下文）
5. GraphBuilder（合并章节节点 + 知识点自动挂载）
6. 跨章节依赖抽取（LLM，可选）
6.5 章节归属派生（只读内存图，写 primary_section_uid/chapter_kind）
7. AGE Storage + pgvector 切片入库

"""
import asyncio
import logging
import os
import tempfile
import datetime
from typing import Optional, Callable, Awaitable

import networkx as nx

from app.config import settings
from app.kg_pipeline.models import DocumentChunk, KnowledgeGraph3D, MergePlan, PipelineResult
from app.kg_pipeline.chunking import MarkdownChunker
from app.kg_pipeline.chapter_builder import ChapterBuilder
from app.kg_pipeline.extraction import KGExtractor, LlmExtractionError
from app.kg_pipeline.graph_builder import GraphBuilder
from app.kg_pipeline.edge_contract import contract_for_kgedge
from app.kg_pipeline.prerequisite_status import apply_prerequisite_status
from app.kg_pipeline.primary_section import apply_primary_sections
from app.kg_pipeline.cross_chapter import CrossChapterExtractor
from app.kg_pipeline.storage import AgeStorage, AgeConnectionError
from app.engines.rag.ingestion import DocIngestion
from app.ocr.service import (
    get_infer_result,
    get_output_parse_dir,
    run_ocr_parse as ocr_parse_files,
)
from app.ocr.schemas import OcrParseParams, StoredUpload
logger = logging.getLogger(__name__)
class OcrServiceError(Exception):
    """OCR 服务故障"""
    pass

class KGPipeline:
    """知识图谱构建 Pipeline"""
    def __init__(
        self,
        chunker: Optional[MarkdownChunker] = None,
        extractor: Optional[KGExtractor] = None,
        chapter_builder: Optional[ChapterBuilder] = None,
        graph_builder: Optional[GraphBuilder] = None,
        cross_chapter_extractor: Optional[CrossChapterExtractor] = None,
        storage: Optional[AgeStorage] = None,
        graph_name: Optional[str] = None,
        enable_cross_chapter: bool = True,
        ingestor: Optional[DocIngestion] = None,
        progress_callback: Optional[Callable[[str, int, int], Awaitable[None]]] = None,
    ):
        self.chunker = chunker or MarkdownChunker()
        self.extractor = extractor or KGExtractor()
        self.chapter_builder = chapter_builder or ChapterBuilder()
        self.graph_builder = graph_builder or GraphBuilder()
        self.cross_chapter_extractor = cross_chapter_extractor or CrossChapterExtractor(enable=enable_cross_chapter)
        self.storage = storage or AgeStorage(graph_name=graph_name)
        self.ingestor = ingestor or DocIngestion()
        # 构建进度回调（改善项 5）：async (stage, done, total)，任务层写 Redis 供状态接口透出
        self._progress_callback = progress_callback
        self._pending_graph: Optional[nx.DiGraph] = None  # 追加模式：待确认的内存图
        self._pending_chunks: list[DocumentChunk] = []  # 追加模式：待确认切片（确认后补灌 pgvector）
        self._pending_kg_graph_id: int | None = None  # 追加模式：目标基准图的 kg_graphs.id

    async def _report_progress(self, stage: str, done: int, total: int) -> None:
        """进度回调兜底：回调异常不阻断构建"""
        if self._progress_callback is None:
            return
        try:
            await self._progress_callback(stage, done, total)
        except Exception as e:
            logger.warning(f"[KG] progress callback failed (stage={stage}): {e}")
    async def _parse_document(self, file_path: str, output_dir: str) -> str:
        """调用 OCR 服务解析文档为 Markdown"""
        filename = os.path.basename(file_path)
        stem = os.path.splitext(filename)[0]
        suffix = os.path.splitext(filename)[1].lstrip(".").lower()
        if suffix not in ("pdf", "jpg", "jpeg", "png", "bmp", "tiff", "tif", "webp"):
            raise OcrServiceError(f"Unsupported file type: .{suffix}")
        try:
            upload = StoredUpload(
                original_name=filename,
                stem=stem,
                path=file_path,
            )
            file_names = await ocr_parse_files(
                output_dir=output_dir,
                uploads=[upload],
                params=OcrParseParams(),
                server_url=settings.OCR_VLM_URL,
            )
        except Exception as e:
            raise OcrServiceError(f"OCR parsing failed: {e}") from e
        if not file_names:
            raise OcrServiceError("OCR returned no output files")
        pdf_name = file_names[0]
        parse_dir = get_output_parse_dir(output_dir, pdf_name)
        md_content = get_infer_result(".md", pdf_name, parse_dir)
        if md_content is None:
            raise OcrServiceError(f"Markdown result not found for {pdf_name}")
        return md_content
    async def _extract_all_chunks(
        self, chunks: list[DocumentChunk]
    ) -> tuple[list[KnowledgeGraph3D], int]:
        """逐块进行 LLM 抽取；单个 chunk 失败时跳过并计数，不中断整个构建

        Returns:
            (chunk_graphs, failed_chunks)：失败的 chunk 以空图占位
        """
        total = len(chunks)
        concurrency = max(1, int(getattr(settings, "KG_EXTRACT_CONCURRENCY", 4)))
        semaphore = asyncio.Semaphore(concurrency)
        completed = 0

        async def _extract_one(index: int, chunk: DocumentChunk):
            """单 chunk 抽取（受并发度约束）；失败返回 None 占位，不中断整本"""
            nonlocal completed
            async with semaphore:
                try:
                    kg = await self.extractor.extract_from_chunk(chunk)
                except LlmExtractionError as e:
                    logger.error(f"[KG] Chunk {index + 1}/{total} extraction failed, skipped: {e}")
                    return index, None
                except Exception as e:
                    logger.error(f"[KG] Chunk {index + 1}/{total} extraction crashed, skipped: {e}")
                    return index, None
            completed += 1
            await self._report_progress("extract", completed, total)
            return index, kg

        if total > 0:
            logger.info(f"[KG] Extracting {total} chunks with concurrency={concurrency}")
        results = await asyncio.gather(*[_extract_one(i, c) for i, c in enumerate(chunks)])
        # 按索引回填：合并行为与串行版本完全一致（graph_builder 按 chunk 顺序合并去重）
        chunk_graphs: list[KnowledgeGraph3D] = []
        failed_chunks = 0
        for _i, kg in sorted(results):
            if kg is None:
                failed_chunks += 1
                chunk_graphs.append(KnowledgeGraph3D())
            else:
                chunk_graphs.append(kg)
        return chunk_graphs, failed_chunks
    async def run_from_markdown(self, markdown_text: str, kg_graph_id: int | None = None, append_target: bool = False) -> PipelineResult:
        """从 Markdown 文本直接构建知识图谱（跳过 OCR）

        7 步流程：

        1. Chunking — 生成携带 heading_path 的 chunks

        2. 章节节点生成 — 从 heading_path 生成 Chapter 节点 + contains 边

        3. LLM 知识点抽取 — 注入章节上下文

        4. GraphBuilder — 合并章节 + 知识点，自动挂载

        5. 跨章节依赖抽取 — LLM 按章节对判断依赖

        6. AGE Storage

        7. pgvector 切片入库 — 关联 kg_graph_id（失败不中断构建）

        Args:
            markdown_text: Markdown 格式的文档内容
            kg_graph_id: 关联的知识图谱 ID（用于向量切片入库）

        Returns:
            PipelineResult 执行统计

        """
        import time
        started = time.monotonic()

        # Step 0: 内容相关性门禁（改善项 5）：非学科内容提前终止，不烧 OCR/抽取配额；
        # 门禁 LLM 失败安静放行（不阻断正常构建），开关 CONTENT_GATE_ENABLED 可关
        await self._report_progress("gate", 0, 1)
        gate_ok = await self._check_content_relevance(markdown_text)
        if not gate_ok:
            return PipelineResult(
                status="failed",
                error="内容相关性预检未通过：文档内容不像计算机学科的教学材料，已终止建图"
                "（如误判可在 .env 将 CONTENT_GATE_ENABLED 置 false 后重传）",
            )
        await self._report_progress("gate", 1, 1)

        # Step 1: Chunking
        logger.info("[KG] Phase 1: Chunking")
        await self._report_progress("chunk", 0, 1)
        chunks = self.chunker.chunk(markdown_text)
        logger.info(f"[KG] Generated {len(chunks)} chunks")
        await self._report_progress("chunk", len(chunks), len(chunks))
        # Step 2: 章节节点生成（不用 LLM）
        logger.info("[KG] Phase 2: Chapter node generation")
        await self._report_progress("chapter", 0, 1)
        chapter_graph = self.chapter_builder.build(chunks)
        logger.info(f"[KG] Generated {len(chapter_graph.nodes)} chapter nodes, {len(chapter_graph.edges)} contains edges")
        await self._report_progress("chapter", 1, 1)
        # Step 3: LLM 知识点抽取
        logger.info("[KG] Phase 3: LLM Knowledge point extraction")
        chunk_graphs, failed_chunks = await self._extract_all_chunks(chunks)
        total_nodes = sum(len(kg.nodes) for kg in chunk_graphs)
        total_edges = sum(len(kg.edges) for kg in chunk_graphs)
        logger.info(f"[KG] Extracted {total_nodes} knowledge points, {total_edges} internal edges from LLM")
        if failed_chunks > 0:
            logger.warning(f"[KG] {failed_chunks}/{len(chunks)} chunks failed extraction, continuing with partial graph")
        # Step 4: GraphBuilder — 合并章节 + 知识点，自动挂载
        logger.info("[KG] Phase 4: Graph building (merge + auto-mount)")
        graph = self.graph_builder.build(
            chunk_graphs=chunk_graphs,
            chapter_graph=chapter_graph,
            chunks=chunks,
            graph_name=self.storage._graph_name,
        )
        logger.info(f"[KG] Merged graph: {graph.number_of_nodes()} nodes, {graph.number_of_edges()} edges")
        await self._report_progress("merge", 1, 1)
        # Step 5: 跨章节依赖抽取（可选）
        if self.cross_chapter_extractor.enable:
            logger.info("[KG] Phase 5: Cross-chapter dependency extraction")
            cross_edges = await self.cross_chapter_extractor.extract(graph)
            if cross_edges:
                from app.kg_pipeline.edge_relations import add_edge_relation

                added = 0
                for edge in cross_edges:
                    # 添加跨章节边到图；同一对端点已有包含/其他关系时追加，不覆盖。
                    if edge.source_node_id in graph and edge.target_node_id in graph:
                        if add_edge_relation(
                            graph,
                            edge.source_node_id,
                            edge.target_node_id,
                            edge.relationship_name,
                            edge.description,
                            contract_for_kgedge(edge, self.storage._graph_name),
                        ):
                            added += 1
                logger.info(f"[KG] Added {added} cross-chapter dependency relations")
        else:
            logger.info("[KG] Phase 5: Cross-chapter extraction disabled, skipping")
        # Step 6.5: 章节归属派生（只读内存图；新图落库时写入字段，存量图读口现算）
        derived = apply_primary_sections(graph)
        anchored = sum(1 for info in derived.values() if info.get("primary_section_uid"))
        logger.info(f"[KG] Derived primary section for {anchored}/{len(derived)} nodes")
        prereq_status = apply_prerequisite_status(graph)
        status_counts = {
            value: sum(1 for item in prereq_status.values() if item == value)
            for value in ("known", "unknown", "none")
        }
        logger.info(f"[KG] Derived prerequisite status: {status_counts}")
        # Step 7: AGE Storage
        if append_target:
            return await self._plan_append(graph, chunks, failed_chunks, kg_graph_id=kg_graph_id)
        logger.info("[KG] Phase 6: AGE Storage")
        # 自环边（LLM 抽取或跨章节同名依赖在同名合并后的副产物）对图谱无意义，
        # 且会破坏前端章节层级解析（顶层章判定），写入前统一剔除
        self_loops = [(u, v) for u, v in graph.edges() if u == v]
        if self_loops:
            graph.remove_edges_from(self_loops)
            logger.info(f"[KG] Removed {len(self_loops)} self-loop edges before storage")
        edge_count = await self._write_to_age(graph)
        logger.info(f"[KG] Written {edge_count} edges to AGE")
        # Step 7b: pgvector Ingestion（失败不中断构建）
        logger.info("[KG] Phase 7: pgvector ingestion")
        try:
            entities_per_chunk: dict[int, list[str]] = {}
            for i, kg in enumerate(chunk_graphs):
                ci = chunks[i].chunk_index if i < len(chunks) else i
                entities_per_chunk[ci] = [n.name for n in kg.nodes]

            sub_count = await self.ingestor.ingest(
                chunks=chunks,
                entities_per_chunk=entities_per_chunk,
                kg_graph_id=kg_graph_id,
                course_id=None,
                source="kg_pipeline",
            )
            logger.info(f"[KG] Ingested {sub_count} vector chunks to pgvector")
        except Exception as e:
            logger.warning(f"[KG] Step 7 (pgvector ingestion) failed: {e}")
            # Step 7 失败不影响整体 Pipeline 结果

        all_failed = failed_chunks > 0 and failed_chunks == len(chunks)
        elapsed = time.monotonic() - started
        return PipelineResult(
            chunks=len(chunks),
            nodes=graph.number_of_nodes(),
            edges=graph.number_of_edges(),
            status="failed" if all_failed else "completed",
            error=(
                f"All {len(chunks)} chunks failed extraction"
                if all_failed
                else None
            ),
            failed_chunks=failed_chunks,
            pruned_nodes=getattr(self.graph_builder, "last_pruned_nodes", 0),
            chapter_coverage=self._chapter_coverage(graph),
            elapsed_seconds=round(elapsed, 1),
            dependency_audit=self._dependency_audit(graph),
            integrity_audit=self._integrity_audit(graph),
        )

    @staticmethod
    def _dependency_audit(graph: nx.DiGraph) -> Optional[dict]:
        """依赖边体检（2026-10-12 立项）：对内存图跑共享体检核，报告并入质量报告。

        与 scripts/audits/audit_dependency_edges.py 同一实现（dependency_audit.py）；
        清单头部截断控制 quality_report 体积；体检失败安静降级为 None 不阻断构建
        （体检是增值环节不是阻塞环节）。"""
        try:
            from app.kg_pipeline.dependency_audit import audit_dependency_graph
            nodes = {
                nid: {"name": d.get("name", ""), "type": d.get("type", "")}
                for nid, d in graph.nodes(data=True)
            }
            edges = [
                (u, v, d.get("relationship_name", ""))
                for u, v, d in graph.edges(data=True)
            ]
            report = audit_dependency_graph(nodes, edges)
            return {
                "knowledge_points": report["knowledge_points"],
                "prereq_edges": report["prereq_edges"],
                "zero_prereq_count": report["zero_prereq_count"],
                "hubs_without_prereq": report["hubs_without_prereq"][:8],
                "cycles": report["cycles"][:3],
                "cross_chapter_suspicious": report["cross_chapter_suspicious"][:12],
                "same_chapter_edges_count": len(report["same_chapter_edges"]),
                "chapter_distribution": report["chapter_distribution"],
            }
        except Exception as e:  # 体检失败不阻断构建（报告缺失即降级明牌）
            logger.warning(f"[KG] dependency audit failed (non-blocking): {e}")
            return None

    @staticmethod
    def _integrity_audit(graph: nx.DiGraph) -> Optional[dict]:
        """完整性/关系合同审计（2026-12-01）：并入 quality_report，失败不阻断构建。

        与 ``scripts/audits/audit_kg_integrity.py`` 共用 ``audit_integrity``；报告只读，
        不修改内存图，也不替代人工语义复核。
        """
        try:
            from app.kg_pipeline.integrity_audit import audit_integrity
            nodes = [
                {"id": nid, **dict(attrs)}
                for nid, attrs in graph.nodes(data=True)
            ]
            edges = [
                {"source": source, "target": target, **dict(attrs)}
                for source, target, attrs in graph.edges(data=True)
            ]
            return audit_integrity(nodes, edges)
        except Exception as e:  # 审计失败不阻断构建（报告缺失即降级明牌）
            logger.warning(f"[KG] integrity audit failed (non-blocking): {e}")
            return None

    @staticmethod
    def _chapter_coverage(graph: nx.DiGraph) -> float:
        """章节覆盖率：有"章节-包含->知识点"入边的知识点 / 知识点总数（无知识点返回 0）"""
        knowledge_points = [
            n for n, d in graph.nodes(data=True)
            if d.get("type") != "Chapter"
        ]
        if not knowledge_points:
            return 0.0
        mounted = sum(
            1 for n in knowledge_points
            if any(
                graph.nodes[src].get("type") == "Chapter"
                for src, _ in graph.in_edges(n)
            )
        )
        return round(mounted / len(knowledge_points), 4)

    async def _check_content_relevance(self, markdown_text: str) -> bool:
        """内容相关性门禁（改善项 5）：LLM 判断文档前缀是否为计算机学科教学材料。

        失败/超时/未配置一律放行（安静降级）——门禁是防垃圾配额消耗的保险丝，
        不能反过来卡死正常建图。
        """
        if not settings.CONTENT_GATE_ENABLED:
            return True
        sample = markdown_text[:settings.CONTENT_GATE_MAX_CHARS]
        if len(sample.strip()) < 50:
            return True
        try:
            from app.engines.llm.client import LLMClient
            from app.kg_pipeline.extraction import _kg_extraction_profile

            llm = LLMClient(default_profile=_kg_extraction_profile())
            messages = [
                {"role": "system", "content": (
                    "你是内容审核员。判断给定的文档片段是否属于计算机学科（数据结构、算法、"
                    "操作系统、网络等）或其他正经学科的教学/讲义/教材内容。"
                    "广告、闲聊、新闻、小说、无意义乱码都算不相关。"
                    '只输出一行 JSON：{"relevant": true} 或 {"relevant": false, "reason": "一句话原因"}'
                )},
                {"role": "user", "content": f"文档片段：\n{sample}"},
            ]
            response = await llm.chat(messages, temperature=0.0, response_format={"type": "json_object"})
            import json as _json
            verdict = _json.loads(response.content or "{}")
            relevant = bool(verdict.get("relevant", True))
            if not relevant:
                logger.warning(f"[KG] 内容门禁拦截: {verdict.get('reason', '')}")
            return relevant
        except Exception as e:
            logger.warning(f"[KG] 内容门禁调用失败，放行: {e}")
            return True

    async def _write_to_age(self, graph: nx.DiGraph) -> int:
        """AGE 写入（同步 psycopg3 调用）——放线程池，避免图大时阻塞事件循环。"""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.storage.initialize_graph)
        return await loop.run_in_executor(None, self.storage.write_graph, graph)

    async def _plan_append(self, graph: nx.DiGraph, chunks: list[DocumentChunk], failed_chunks: int,
                           kg_graph_id: int | None = None) -> PipelineResult:
        """追加模式 Step 6：与目标基准图做差集，产出合并预览（不落库）

        内存图缓存在 self._pending_graph 上，由任务层序列化进 Redis，
        用户确认后经 apply_append 落库（合并预览确认制，改善项 1）。
        切片同步挂在 self._pending_chunks 上，确认落库后补灌 pgvector，
        让合并内容进入 RAG 检索域（deep 问答可引用笔记出处）。
        """
        from app.kg_pipeline import storage_append

        logger.info("[KG] Phase 6 (append): computing merge plan against target graph")
        self._pending_graph = graph
        self._pending_chunks = chunks
        self._pending_kg_graph_id = kg_graph_id
        # 快照读取（AGE）与差集计算（图遍历）均为同步阻塞，放线程池避免占用事件循环
        loop = asyncio.get_running_loop()
        snapshot = await loop.run_in_executor(None, storage_append.snapshot_existing, self.storage)
        plan = await loop.run_in_executor(None, storage_append.compute_append_plan, graph, snapshot)

        all_failed = failed_chunks > 0 and failed_chunks == len(chunks)
        if all_failed:
            return PipelineResult(
                chunks=len(chunks),
                status="failed",
                error=f"All {len(chunks)} chunks failed extraction",
                failed_chunks=failed_chunks,
            )
        return PipelineResult(
            chunks=len(chunks),
            nodes=graph.number_of_nodes(),
            edges=graph.number_of_edges(),
            status="pending_confirm",
            failed_chunks=failed_chunks,
            plan=MergePlan(target_graph=self.storage._graph_name, **plan),
        )

    def apply_append(self, graph: nx.DiGraph) -> dict:
        """落库追加合并（同步版：纯追加描述，无 LLM 融合），返回写入统计与全图总数"""
        from app.kg_pipeline import storage_append

        logger.info("[KG] Phase 6 (append): applying confirmed merge")
        # 快照在 write_append 的合并锁内刷新，避免确认期间图被并发改动后按旧快照重复建边
        stats = storage_append.write_append(self.storage, graph)
        total_nodes, total_edges = storage_append.count_graph(self.storage)
        return {**stats, "total_nodes": total_nodes, "total_edges": total_edges}

    async def apply_merge_confirmed(self, graph: nx.DiGraph, user_alias_pairs: list | None = None) -> dict:
        """确认合并的异步编排：快照 → 别名解析 → 描述 LLM 融合（可降级）→ 落库 → 计数

        AGE 读写是同步阻塞操作，放线程池执行；LLM 融合对会触发截断的合并候选
        先行摘要（description_fusion），失败/未命中安静回退纯追加，不阻断合并。
        user_alias_pairs 为预览页勾选的"疑似同义并入已有"裁决对（alias/target 名字对），
        非法对被忽略并计入 alias_ignored。
        """
        import asyncio

        from app.kg_pipeline import storage_append
        from app.kg_pipeline.description_fusion import fuse_merged_descriptions

        logger.info("[KG] Phase 6 (append): applying confirmed merge (with desc fusion)")
        loop = asyncio.get_running_loop()
        snapshot = await loop.run_in_executor(None, storage_append.snapshot_existing, self.storage)
        user_alias_map, alias_ignored = storage_append.resolve_user_alias_merges(
            graph, snapshot, user_alias_pairs or []
        )
        if alias_ignored:
            logger.warning(f"[KG] user alias pairs ignored (invalid): {alias_ignored}")
        try:
            fused = await fuse_merged_descriptions(graph, snapshot)
        except Exception as e:
            logger.warning(f"[KG] desc fusion crashed, fallback to plain append: {e}")
            fused = {}
        # 快照只用于事务外的描述融合/裁决解析；落库前由 write_append 在合并锁内
        # 重新读取最新快照，避免并发确认按旧快照重复建边（AM-01）。
        stats = await loop.run_in_executor(
            None,
            lambda: storage_append.write_append(
                self.storage, graph,
                fused_descriptions=fused, alias_map=user_alias_map,
            ),
        )
        total_nodes, total_edges = await loop.run_in_executor(None, storage_append.count_graph, self.storage)
        result = {**stats, "total_nodes": total_nodes, "total_edges": total_edges}
        if fused:
            result["description_fused"] = len(fused)
        if alias_ignored:
            result["alias_ignored"] = alias_ignored
        return result

    async def ingest_note_chunks(
        self,
        chunks_payload: list[dict],
        node_names: list[str],
        kg_graph_id: int,
        source: str = "",
    ) -> int:
        """把待合并笔记的切片补灌进 pgvector（确认合并后调用，失败由调用方安静降级）

        chunks_payload 为任务层缓存的切片序列化（text/chunk_index/heading_path）。
        实体标注不重跑 LLM：按"图节点名出现在切片文本"恢复（与 backfill
        脚本同口径，符合名字挂接纪律——节点名直接取自图数据出口）。
        同图同来源已有切片时跳过（幂等：同一份笔记重复合并不重复入检索域）。
        """
        if source and await self.ingestor.has_source(kg_graph_id, source):
            logger.info(
                "[KG] Append ingestion: source=%s already in document_chunks, skip (idempotent)",
                source,
            )
            return 0
        chunks = [
            DocumentChunk(
                text=item.get("text", ""),
                chunk_index=int(item.get("chunk_index", 0)),
                heading_path=list(item.get("heading_path") or []),
            )
            for item in chunks_payload
            if item.get("text")
        ]
        if not chunks:
            return 0
        entities_per_chunk: dict[int, list[str]] = {}
        for chunk in chunks:
            hits = [name for name in node_names if name and name in chunk.text]
            if hits:
                entities_per_chunk[chunk.chunk_index] = hits
        return await self.ingestor.ingest(
            chunks=chunks,
            entities_per_chunk=entities_per_chunk,
            kg_graph_id=kg_graph_id,
            course_id=None,
            source=source or "note_merge",
        )

    async def run_from_file(self, file_path: str, kg_graph_id: int | None = None, append_target: bool = False) -> PipelineResult:
        """从原始文档文件构建知识图谱（PDF → OCR → KG，或 Markdown → 直接处理）

        Args:
            file_path: 原始文档路径
            kg_graph_id: 关联的知识图谱 ID（用于向量切片入库）
            append_target: 追加合并模式——不直接落库，产出与目标图的差集合并预览
                （status=pending_confirm），等待用户确认后由 apply_append 落库

        Returns:
            PipelineResult 执行统计

        """
        logger.info(f"[KG] Starting pipeline for: {file_path}")
        # 检查文件类型：Markdown 直接处理，跳过 OCR
        suffix = os.path.splitext(file_path)[1].lstrip(".").lower()
        logger.info(f"[KG] Filetype: {suffix}")
        if suffix == "md":
            logger.info("[KG] Markdown file detected, skipping OCR")
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    md_content = f.read()
                logger.info(f"[KG] Loaded Markdown, length: {len(md_content)} chars")
                return await self.run_from_markdown(md_content, kg_graph_id=kg_graph_id, append_target=append_target)
            except Exception as e:
                logger.error(f"[KG] Failed to read Markdown file: {e}", exc_info=True)
                return PipelineResult(status="failed", error=str(e))
        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                logger.info("[KG] Phase 0: OCR Parsing")
                md_content = await self._parse_document(file_path, tmpdir)
                logger.info(f"[KG] OCR completed, Markdown length: {len(md_content)} chars")
            except OcrServiceError as e:
                logger.error(f"[KG] OCR failed: {e}")
                return PipelineResult(status="failed", error=str(e))
            try:
                return await self.run_from_markdown(md_content, kg_graph_id=kg_graph_id, append_target=append_target)
            except Exception as e:
                logger.error(f"[KG] Pipeline failed after OCR: {e}", exc_info=True)
                return PipelineResult(status="failed", error=str(e))
