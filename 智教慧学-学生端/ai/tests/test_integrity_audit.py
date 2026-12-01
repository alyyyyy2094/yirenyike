"""图谱完整性只读审计回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.integrity_audit import audit_integrity, render_markdown


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter"},
        {"id": "ch1", "name": "第1章 绪论", "type": "Chapter"},
        {"id": "s11", "name": "1.1 基本概念", "type": "Chapter"},
        {"id": "note", "name": "我的笔记", "type": "Chapter"},
        {"id": "a", "name": "A", "type": "Concept", "description": "O(1)"},
        {"id": "b", "name": "B", "type": "Concept", "description": ""},
        {"id": "c", "name": "C", "type": "Concept", "description": "条件"},
    ]
    edges = [
        {"source": "root", "target": "ch1", "relationship_name": "包含"},
        {"source": "ch1", "target": "s11", "relationship_name": "包含"},
        {"source": "root", "target": "note", "relationship_name": "包含"},
        {"source": "s11", "target": "a", "relationship_name": "包含"},
        {"source": "ch1", "target": "a", "relationship_name": "包含"},
        {"source": "note", "target": "b", "relationship_name": "包含"},
        {"source": "ch1", "target": "c", "relationship_name": "包含"},
        {"source": "a", "target": "b", "relationship_name": "依赖", "description": "B是A的一种推广"},
        {"source": "b", "target": "a", "relationship_name": "依赖", "description": "反向"},
    ]
    return nodes, edges


def test_audit_reports_contract_identity_and_prerequisites():
    nodes, edges = _graph()
    report = audit_integrity(nodes, edges, graph_name="test")

    assert report["graph"]["nodes"] == 7
    assert report["edge_contract"]["semantic_edges"] == 2
    assert report["edge_contract"]["semantic_evidence_coverage"] == 0
    assert report["chapters"]["multi_anchor_concepts"] == 1
    assert report["chapters"]["direction_anomalies"] == 0
    assert report["prerequisites"]["edges"] == 2
    assert report["prerequisites"]["official_cycles"] == 1
    assert report["prerequisites"]["taxonomy_like"] == 1
    assert any(item["area"] == "先修" for item in report["findings"])


def test_audit_expands_relations_and_detects_evidence():
    nodes, edges = _graph()
    attrs = {
        "source": "c",
        "target": "b",
        "relationship_name": "包含",
        "description": "",
        "relations": [
            {"relationship_name": "包含", "description": ""},
            {"relationship_name": "依赖", "description": "同一对端点"},
        ],
    }
    edges.append(attrs)
    report = audit_integrity(nodes, edges)
    assert report["edge_identity"]["multi_relation_pairs"] == 1
    assert report["prerequisites"]["edges"] == 3

    edges[-1]["relations"][1]["evidence"] = "教材原句"
    report = audit_integrity(nodes, edges)
    assert report["edge_contract"]["semantic_with_evidence"] == 1


def test_markdown_contains_sections():
    report = audit_integrity(*_graph())
    markdown = render_markdown(report)
    assert "# 图谱完整性审计" in markdown
    assert "## 关系合同" in markdown
    assert "## 先修" in markdown
    assert "## 发现" in markdown


def test_pipeline_integrity_audit_reads_networkx_graph():
    """建图流水线与离线脚本共用同一审计核，报告含关系合同。"""
    import networkx as nx

    from app.kg_pipeline.pipeline import KGPipeline

    graph = nx.DiGraph()
    graph.add_node("ch1", name="第1章 绪论", type="Chapter")
    graph.add_node("a", name="A", type="Concept")
    graph.add_node("b", name="B", type="Concept")
    graph.add_edge("ch1", "a", relationship_name="包含",
                   relations=[{"relationship_name": "包含", "description": ""}])
    graph.add_edge("a", "b", relationship_name="依赖",
                   relations=[{"relationship_name": "依赖", "description": ""}],
                   review_status="reviewed", confidence="high",
                   source_chunk_id="12", evidence_text="原文")
    report = KGPipeline._integrity_audit(graph)
    assert report is not None
    assert report["relation_contract"]["relations"] == {"依赖": 1, "包含": 1}
    assert report["relation_contract"]["prerequisite_gate"]["trusted"] == 1

    from app.kg_pipeline.models import PipelineResult

    assert "integrity_audit" in PipelineResult.model_fields
