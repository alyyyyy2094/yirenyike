"""NetworkX 内存图构建与去重

合并章节节点 + 知识点节点，自动为知识点添加"所属章节 → 知识点"的包含边。
"""

import logging
import uuid
from typing import Optional

import networkx as nx

from app.config import settings
from app.kg_pipeline.edge_contract import contract_fields, contract_for_kgedge
from app.kg_pipeline.edge_relations import add_edge_relation
from app.kg_pipeline.models import (
    DocumentChunk,
    EntityType,
    KGEdge,
    KGNode,
    KnowledgeGraph3D,
)
from app.kg_pipeline.pruning import prune_global_graph


logger = logging.getLogger(__name__)


class GraphBuilder:
    """合并多个切片的知识图谱为一张统一的内存图

    使用 NetworkX DiGraph 作为中间表示，
    在写入 AGE 前完成实体去重和边验证。
    """

    def build(
        self,
        chunk_graphs: list[KnowledgeGraph3D],
        chapter_graph: Optional[KnowledgeGraph3D] = None,
        chunks: Optional[list[DocumentChunk]] = None,
        graph_name: str = "",
    ) -> nx.DiGraph:
        """合并多个 KnowledgeGraph3D 片段为统一图

        Args:
            chunk_graphs: 每个切片抽取的图片段（知识点）
            chapter_graph: 章节节点和 contains 边（来自 ChapterBuilder）
            chunks: 文档切片列表（用于知识点自动挂载章节）

        Returns:
            NetworkX DiGraph，节点属性含 name/type/description/primary_section_uid，
            边属性含 relationship_name/description/relations（同对端点多关系）
        """
        G = nx.DiGraph()

        # 1. 先添加章节节点和边
        if chapter_graph:
            self._add_knowledge_graph(G, chapter_graph, graph_name)

        # 2. 再添加知识点节点和边
        for kg in chunk_graphs:
            self._add_knowledge_graph(G, kg, graph_name)

        # 3. 自动挂载：为每个知识点添加"所属章节叶节点 → 知识点"的包含边
        if chunks:
            self._auto_mount_chapters(G, chunk_graphs, chunks, graph_name)

        # 4. 全局剪枝：孤立节点剔除、关系词表兜底、规模上限
        before_prune = G.number_of_nodes()
        if settings.KG_PRUNING_ENABLED:
            G = prune_global_graph(G)
        # 剪枝统计（改善项 5 质量报告）：剔除节点数 = 输入 - 输出（含孤立点与截断）
        self.last_pruned_nodes = max(0, before_prune - G.number_of_nodes())

        return G

    def _add_knowledge_graph(self, G: nx.DiGraph, kg: KnowledgeGraph3D, graph_name: str = "") -> None:
        """将一个 KnowledgeGraph3D 的节点和边添加到图中"""
        for node in kg.nodes:
            if node.id in G:
                existing = G.nodes[node.id]
                if len(node.name) > len(existing.get("name", "")):
                    G.nodes[node.id]["name"] = node.name
                if len(node.description) > len(existing.get("description", "")):
                    G.nodes[node.id]["description"] = node.description
                # uid 与先到者保持一致（跨 chunk 同名节点同身份）
            else:
                G.add_node(
                    node.id,
                    name=node.name,
                    type=node.type.value if hasattr(node.type, 'value') else node.type,
                    description=node.description,
                    source_chunk_index=node.source_chunk_index,
                    primary_section_uid=node.primary_section_uid,
                    chapter_kind=node.chapter_kind,
                    prereq_status=node.prereq_status,
                    fact_cards=node.fact_cards,
                    # 稳定节点 UID（改善项 6/7 的地基）：节点首次入图时生成，合并/重建保持身份
                    uid=str(uuid.uuid4()),
                )

        for edge in kg.edges:
            if edge.source_node_id not in G:
                logger.warning(f"Edge source {edge.source_node_id} not in graph, skipping")
                continue
            if edge.target_node_id not in G:
                logger.warning(f"Edge target {edge.target_node_id} not in graph, skipping")
                continue

            # 同一对端点可能同时有“包含/依赖”等关系。过渡期用一条网络边 +
            # relations 列表完整保留；主关系保持先到者，避免改变既有消费方。
            add_edge_relation(
                G,
                edge.source_node_id,
                edge.target_node_id,
                edge.relationship_name,
                edge.description,
                contract_for_kgedge(edge, graph_name),
            )

    def _auto_mount_chapters(
        self,
        G: nx.DiGraph,
        chunk_graphs: list[KnowledgeGraph3D],
        chunks: list[DocumentChunk],
        graph_name: str = "",
    ) -> None:
        """为知识点自动添加"所属章节叶节点 → 知识点"的包含边

        规则：
        - 源节点：chunk 的 heading_path 中最深层章节（叶节点）
        - 目标节点：该 chunk 抽取出的知识点
        - 关系名：包含
        """
        # 构建 chunk_index → heading_path 的映射
        chunk_heading_map: dict[int, list[str]] = {}
        for chunk in chunks:
            if chunk.heading_path:
                chunk_heading_map[chunk.chunk_index] = chunk.heading_path

        # 遍历每个 chunk_graph，为其中的知识点挂载章节
        for kg in chunk_graphs:
            for node in kg.nodes:
                # 跳过章节节点（它们已经在 chapter_graph 中了）
                node_type = node.type.value if hasattr(node.type, 'value') else node.type
                if node_type == EntityType.CHAPTER.value:
                    continue

                # 查找该知识点所属 chunk 的叶章节
                source_index = node.source_chunk_index
                if source_index is None or source_index not in chunk_heading_map:
                    continue

                heading_path = chunk_heading_map[source_index]
                if not heading_path:
                    continue

                # 叶章节 = heading_path 的最后一个元素
                leaf_chapter = heading_path[-1]

                # 检查叶章节节点是否在图中
                if leaf_chapter not in G:
                    logger.warning(f"Leaf chapter '{leaf_chapter}' not in graph, cannot mount '{node.id}'")
                    continue

                # 检查知识点节点是否在图中
                if node.id not in G:
                    continue

                # 同一对端点可能已有其他语义边；只追加“包含”，不覆盖。
                add_edge_relation(
                    G,
                    leaf_chapter,
                    node.id,
                    "包含",
                    f"{leaf_chapter}包含{node.name or node.id}",
                    contract_fields(
                        graph_name=graph_name,
                        source=leaf_chapter,
                        target=node.id,
                        relation="包含",
                        source_chunk_index=source_index,
                        confidence="high",
                        review_status="derived",
                        layer="structure",
                    ),
                )
