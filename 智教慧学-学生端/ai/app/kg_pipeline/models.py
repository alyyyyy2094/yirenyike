"""知识图谱构建 Pipeline 的数据模型"""

from __future__ import annotations

import re
import uuid
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class EntityType(str, Enum):
    """预定义的计算机学科核心实体类型

    只保留 6 种核心类型（LLM 可产出）+ Chapter（仅规则生成）+ TERM（噪声桶）。
    被删除的低价值类型（Operation/Method/Process/Function/Standard/Tool/Model）
    不再提取；Model 并入 Technology。
    """
    CHAPTER = "Chapter"           # 章（仅由 ChapterBuilder 规则生成，LLM 禁止产出）
    CONCEPT = "Concept"
    ALGORITHM = "Algorithm"
    DATA_STRUCTURE = "DataStructure"
    PROTOCOL = "Protocol"
    PRINCIPLE = "Principle"
    TECHNOLOGY = "Technology"     # 技术/系统/模型（原 Technology + Model）
    TERM = "Term"                 # 噪声/未知类型桶：LLM 不应产出，剪枝白名单丢弃

    @classmethod
    def _missing_(cls, value):
        """未知类型降级：先查别名映射（中文/英文变体），命中则返回对应类型；
        否则降级为 TERM（噪声桶），不中断流水线，由剪枝阶段丢弃"""
        logger = __import__("logging").getLogger(__name__)
        if isinstance(value, str):
            hit = _TYPE_LOOKUP.get(_normalize_type_key(value))
            if hit is not None:
                return hit
        logger.warning(f"[KG] Unknown entity type '{value}', falling back to 'Term'")
        return cls.TERM


# ---------------------------------------------------------------------------
# 类型别名映射 — 处理 LLM 返回中文名 / 英文大小写·空白·下划线变体
# ---------------------------------------------------------------------------


def _normalize_type_key(value: str) -> str:
    """归一化类型字符串：去首尾空白、转小写、去空白/下划线/连字符

    'DataStructure' / 'Data Structure' / 'data_structure' → 'datastructure'
    """
    return re.sub(r"[\s\-_]", "", value.strip().lower())


# 中文别名 → 规范类型（低价值类型映射到 TERM，由剪枝白名单丢弃）
_TYPE_ALIASES: dict[str, EntityType] = {
    "概念": EntityType.CONCEPT,
    "算法": EntityType.ALGORITHM,
    "数据结构": EntityType.DATA_STRUCTURE,
    "协议": EntityType.PROTOCOL,
    "原理": EntityType.PRINCIPLE,
    "原理/定理": EntityType.PRINCIPLE,
    "技术": EntityType.TECHNOLOGY,
    "技术/系统/模型": EntityType.TECHNOLOGY,
    "模型": EntityType.TECHNOLOGY,          # Model 并入 Technology
    # 低价值类型 → TERM 噪声桶
    "术语": EntityType.TERM,
    "函数": EntityType.TERM,
    "操作": EntityType.TERM,
    "方法": EntityType.TERM,
    "流程": EntityType.TERM,
    "工具": EntityType.TERM,
    "标准": EntityType.TERM,
}

# 规范英文值（大小写/空白/下划线变体）+ 中文别名 → EntityType 的查找表
_TYPE_LOOKUP: dict[str, EntityType] = {
    _normalize_type_key(member.value): member for member in EntityType
}
for _alias, _member in _TYPE_ALIASES.items():
    _TYPE_LOOKUP.setdefault(_normalize_type_key(_alias), _member)


class KGNode(BaseModel):
    """知识图谱节点 — 对应 AGE 中的一个 Vertex"""
    id: str
    name: str = ""
    type: EntityType
    description: str = ""
    source_chunk_index: Optional[int] = None
    # 章节归属派生字段（新图落库时写入；存量图由读口现算，见 primary_section.py）
    primary_section_uid: Optional[str] = None
    chapter_kind: Optional[str] = None
    prereq_status: Optional[str] = None
    fact_cards: Optional[list[dict]] = None

    def __init__(self, **data):
        if not data.get("name"):
            data["name"] = data.get("id", "")
        super().__init__(**data)


class KGEdge(BaseModel):
    """知识图谱边 — 对应 AGE 中的一条 Edge。

    合同字段在抽取/建图/落库链路上补齐；旧抽取器未提供时保持空/unknown/draft。
    """
    source_node_id: str
    target_node_id: str
    relationship_name: str
    description: Optional[str] = None
    edge_uid: Optional[str] = None
    source_chunk_index: Optional[int] = None
    source_chunk_id: Optional[str] = None
    evidence_text: Optional[str] = None
    evidence_span: Optional[str] = None
    confidence: Optional[str] = None
    review_status: Optional[str] = None
    layer: Optional[str] = None
    relation_version: Optional[str] = None


class KnowledgeGraph3D(BaseModel):
    """单个切片的知识图谱"""
    nodes: list[KGNode] = Field(default_factory=list)
    edges: list[KGEdge] = Field(default_factory=list)


class DocumentChunk(BaseModel):
    """文档切片"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    text: str
    chunk_index: int = 0
    chunk_size: int = 0
    heading_path: list[str] = []      # 如 ["第3章 栈和队列", "3.1 栈"]
    heading_levels: list[int] = []    # 如 [2, 3]


class MergeNodePlan(BaseModel):
    """追加合并预览中的单个节点条目"""
    name: str
    type: str = "Concept"
    existing_type: Optional[str] = None   # 合并增强时：基准图中已有类型
    description: str = ""
    match_type: Optional[str] = None      # "exact" 同名合并 / "alias" 别名命中合并
    canonical_name: Optional[str] = None  # alias 合并：基准图规范节点名
    suggest_name: Optional[str] = None    # 将新建节点：疑似同义的基准图节点名（向量建议）
    suggest_similarity: Optional[float] = None
    # 默认并入门槛命中（类型一致 + 相似度 ≥0.75 + 名字互含）——前端据此默认勾选。
    # 注意必须在此声明：pydantic 会过滤未声明字段（同 OperationQuestionOut 漏
    # description 的坑），不声明则 worker 产出的标记到不了前端。
    suggest_default: Optional[bool] = None


class MergePlan(BaseModel):
    """追加合并预览 —— 抽取结果与目标基准图的差集（合并前确认制）"""
    target_graph: str
    new_nodes: list[MergeNodePlan] = []       # 将新建
    merge_nodes: list[MergeNodePlan] = []     # 将合并增强（基准图已有同名节点）
    new_edges: int = 0                        # 将新建的边数
    merge_edges: int = 0                      # 目标中已存在、将被跳过的边数


class PipelineResult(BaseModel):
    """Pipeline 执行结果统计"""
    chunks: int = 0
    nodes: int = 0
    edges: int = 0
    status: str = "pending"
    error: Optional[str] = None
    failed_chunks: int = 0
    plan: Optional[MergePlan] = None   # 追加合并模式：pending_confirm 时携带合并预览
    # ── 构建质量报告（改善项 5）──
    pruned_nodes: int = 0              # 剪枝剔除节点总数（孤立点剔除 + 词表兜底 + 规模截断）
    chapter_coverage: float = 0.0      # 章节覆盖率：挂上章节的知识点 / 知识点总数（0~1）
    elapsed_seconds: float = 0.0       # 全流程耗时（秒）
    # 依赖边体检（2026-10-12 立项：与 audit_dependency_edges.py 脚本同一体检核）——
    # 结构化报告 dict（A 跨章零前置枢纽 / B 前置环 / C1 方向可疑 / C2 同章计数 / D 分布），
    # backend 落 kg_graphs.quality_report.audit；体检失败安静降级为 None 不阻断构建
    dependency_audit: Optional[dict] = None
    # 完整性/关系合同审计（2026-12-01）：边合同、关系 spec、先修门禁、归属、重名、
    # 孤立点与反向对；与 audit_kg_integrity.py 同一实现，失败安静降级为 None
    integrity_audit: Optional[dict] = None
