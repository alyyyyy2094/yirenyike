"""依赖边体检共享核回归（脚本与建图流水线 quality_report.audit 的同一实现）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.dependency_audit import audit_dependency_graph, chapter_order


def _graph():
    """最小图：第1/2章 + 环(A↔B) + 跨章可疑边 + 同章边 + 零前置枢纽。"""
    nodes = {
        "root": {"name": "数据结构", "type": "Chapter"},
        "ch1": {"name": "第1章 绪论", "type": "Chapter"},
        "ch2": {"name": "第2章 线性表", "type": "Chapter"},
        "sub1": {"name": "1.1 基本概念", "type": "Chapter"},
        "stack": {"name": "栈", "type": "Concept"},
        "queue": {"name": "队列", "type": "Concept"},
        "a": {"name": "环甲", "type": "Concept"},
        "b": {"name": "环乙", "type": "Concept"},
        "hub": {"name": "排序", "type": "Concept"},
        "late": {"name": "归并排序", "type": "Concept"},
    }
    edges = [
        ("root", "ch1", "包含"), ("root", "ch2", "包含"),
        ("ch1", "sub1", "包含"), ("sub1", "stack", "包含"),
        ("ch2", "queue", "包含"), ("ch2", "hub", "包含"), ("ch2", "late", "包含"),
        # 同章依赖边（栈→队列 同在第2章……注意栈挂的是 1.1，改用明确同章的）
        ("queue", "late", "依赖"),
        # 跨章可疑：前置在第2章、依赖方在第1章（方向错置）
        ("hub", "stack", "依赖"),
        # 环
        ("a", "b", "依赖"), ("b", "a", "依赖"),
    ]
    return nodes, edges


def test_chapter_order_prefers_digit_prefix_and_numbered():
    assert chapter_order("第3章 栈和队列") == 3
    assert chapter_order("1.1 基本概念") == 1
    assert chapter_order("5.6 哈夫曼树") == 5
    assert chapter_order("我的排序笔记") == 10 ** 9


def test_audit_counts_and_same_chapter():
    nodes, edges = _graph()
    report = audit_dependency_graph(nodes, edges)
    # 依赖边：queue→late（同第2章）、hub→stack（跨章可疑）、a↔b（环成员未挂接→同章档）
    assert report["prereq_edges"] == 4
    assert report["same_chapter_edges"] == [
        {"source": "队列", "target": "归并排序", "chapter": "第2章 线性表"},
        {"source": "环甲", "target": "环乙", "chapter": "未挂接"},
        {"source": "环乙", "target": "环甲", "chapter": "未挂接"},
    ]
    assert report["cross_chapter_suspicious"] == [{
        "source": "排序", "target": "栈",
        "source_chapter": "第2章 线性表", "target_chapter": "第1章 绪论",
    }]


def test_audit_detects_cycle_cluster():
    nodes, edges = _graph()
    report = audit_dependency_graph(nodes, edges)
    assert len(report["cycles"]) == 1
    cyc = report["cycles"][0]
    assert sorted(cyc["members"]) == ["环乙", "环甲"]
    assert sorted(cyc["inner_edges"]) == ["环乙→环甲", "环甲→环乙"]


def test_audit_hubs_and_distribution():
    nodes, edges = _graph()
    # 排序补一条"使用"入边抬升度数：队列/排序同度 3，稳定序队列居首且零前置 → A 类枢纽
    edges.append(("queue", "hub", "使用"))
    report = audit_dependency_graph(nodes, edges)
    assert [h["name"] for h in report["hubs_without_prereq"]] == ["队列"]
    assert report["chapter_distribution"]["第1章 绪论"] == 1
    assert report["chapter_distribution"]["第2章 线性表"] == 3


def test_audit_hub_cut_excludes_nodes_with_prereq():
    """度数前 15% 截断很小的小图里，榜首若已有前置则 A 类为空（不硬凑）。"""
    nodes, edges = _graph()
    report = audit_dependency_graph(nodes, edges)
    assert report["hubs_without_prereq"] == []


def test_audit_empty_graph_safe():
    report = audit_dependency_graph({}, [])
    assert report["knowledge_points"] == 0
    assert report["prereq_edges"] == 0
    assert report["hubs_without_prereq"] == []
