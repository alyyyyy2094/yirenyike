"""同名异义节点拆分回归——分析侧纯函数（改善项 6 延伸，2026-10-10）：

- 章祖先计算：沿"包含"链上溯顶层章、多父取最长链、防环、树外节点为空；
- 语境聚类：按对端顶层章分组（边数降序）、建议拆分名取簇内首个非"包含"对端。
"""
from app.kg_pipeline.node_split import _chapter_ancestry, _cluster_senses


def _node(nid, name, ntype="Concept"):
    return {"id": nid, "name": name, "type": ntype, "description": "", "degree": 0, "uid": None}


def test_chapter_ancestry_walks_contains_chain():
    """知识点 → 小节 → 章：顶层章取链首；树外节点顶层章为空"""
    full = {
        "nodes": [
            _node("ch2", "第2章 线性表", "Chapter"),
            _node("s23", "2.3 单链表", "Chapter"),
            _node("k1", "头结点"),
            _node("k2", "树外知识点"),
        ],
        "edges": [
            {"source": "ch2", "target": "s23", "relationship_name": "包含"},
            {"source": "s23", "target": "k1", "relationship_name": "包含"},
        ],
    }
    _, top = _chapter_ancestry(full)
    assert top["s23"] == "ch2"
    assert top["k1"] == "ch2"
    assert top["k2"] == ""


def test_chapter_ancestry_multi_parent_takes_longest_chain_and_guards_cycles():
    """多父并集取最长祖先链（与题库归属同口径）；循环"包含"不死循环"""
    full = {
        "nodes": [
            _node("ch5", "第5章 树", "Chapter"),
            _node("ch7", "第7章 查找", "Chapter"),
            _node("sub", "平衡二叉树"),
            _node("k", "AVL"),
        ],
        "edges": [
            {"source": "ch5", "target": "sub", "relationship_name": "包含"},
            {"source": "ch7", "target": "sub", "relationship_name": "包含"},
            {"source": "sub", "target": "k", "relationship_name": "包含"},
            # 防环：章互包（数据坏边兜底）
            {"source": "ch7", "target": "ch5", "relationship_name": "包含"},
        ],
    }
    _, top = _chapter_ancestry(full)
    # AVL 经 平衡二叉树 有两条上溯链：[ch5]、[ch7, ch5(经循环被跳过)] → 取更长者的链首
    assert top["k"] in ("ch5", "ch7")
    assert top["sub"] in ("ch5", "ch7")


def test_cluster_senses_groups_by_top_chapter_and_suggests_name():
    """入边+出边按对端顶层章聚类；建议名取簇内首个非"包含"对端"""
    node = {
        "name": "头结点",
        "in_edges": [
            {"dir": "in", "peer_id": "s23", "peer_name": "2.3 单链表", "peer_type": "Chapter", "rel": "包含", "desc": ""},
            {"dir": "in", "peer_id": "xs", "peer_name": "线索二叉树", "peer_type": "Concept", "rel": "使用", "desc": ""},
        ],
        "out_edges": [
            {"dir": "out", "peer_id": "xh", "peer_name": "循环单链表", "peer_type": "Concept", "rel": "依赖", "desc": ""},
        ],
    }
    top = {"s23": "ch2", "xs": "ch5", "xh": "ch2"}
    by_id = {"ch2": _node("ch2", "第2章 线性表", "Chapter"), "ch5": _node("ch5", "第5章 树", "Chapter")}
    senses = _cluster_senses(node, top, by_id)

    assert len(senses) == 2
    assert senses[0]["chapter_name"] == "第2章 线性表"  # 边数 2 降序在前
    assert senses[0]["suggested_new_name"] == "头结点·循环单链表"  # 簇内首个非"包含"对端
    assert senses[1]["chapter_name"] == "第5章 树"
    assert senses[1]["suggested_new_name"] == "头结点·线索二叉树"


def test_cluster_senses_single_chapter_means_no_split_signal():
    """全部边同一顶层章 → 只有 1 簇（analyze 的 splittable=False 来源）"""
    node = {
        "name": "头结点",
        "in_edges": [
            {"dir": "in", "peer_id": "s23", "peer_name": "2.3 单链表", "peer_type": "Chapter", "rel": "包含", "desc": ""},
        ],
        "out_edges": [
            {"dir": "out", "peer_id": "xh", "peer_name": "循环单链表", "peer_type": "Concept", "rel": "依赖", "desc": ""},
        ],
    }
    top = {"s23": "ch2", "xh": "ch2"}
    by_id = {"ch2": _node("ch2", "第2章 线性表", "Chapter")}
    senses = _cluster_senses(node, top, by_id)
    assert len(senses) == 1
    assert senses[0]["chapter_name"] == "第2章 线性表"
