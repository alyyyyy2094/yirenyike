"""跨章收编拦截回归（章节树污染治理，2026-10-09）：

write_append 对笔记章节"包含→基准已有节点"的边一律拦截（annexation_blocked 计数），
不拦"笔记章→新知识点"的正常挂载，不拦"使用/应用"等引用语义边，同名已有边照旧去重。

不连接真实 AGE/BGE：数据库连接用 MagicMock 捕获调用（test_alias_merge 同款）。
"""
from unittest import mock

import networkx as nx

from app.kg_pipeline.storage_append import write_append


class _RecordingStorage:
    _graph_name = "kg_test"

    def __init__(self):
        self.cursor = mock.MagicMock()
        self.conn = mock.MagicMock()
        self.conn.cursor.return_value.__enter__.return_value = self.cursor

    def _get_conn(self):
        return self.conn


def _statement_texts(recorder: _RecordingStorage) -> list[str]:
    """每条 execute 的 SQL 文本 + 绑定参数 JSON 拼接视图

    查询经 age_client 参数化后，写入值在 params（JSON 串）里而非 SQL 文本内，
    断言以 JSON 双引号包值（如 '"链表"'）匹配。
    """
    out = []
    for call in recorder.cursor.execute.call_args_list:
        text = str(call.args[0])
        params = str(call.args[1]) if len(call.args) > 1 else ""
        out.append(f"{text} {params}")
    return out


def _snapshot() -> dict:
    return {
        "node_info": {
            "链表": {"name": "链表", "type": "DataStructure", "description": "链式存储的线性表", "uid": "u-list", "aliases": []},
            "二叉树": {"name": "二叉树", "type": "DataStructure", "description": "每个结点至多两棵子树", "uid": "u-bt", "aliases": []},
        },
        "edge_keys": set(),
    }


def _note_graph() -> nx.DiGraph:
    """笔记图：一个笔记章节 + 三条边（收编 / 正常挂新点 / 引用语义）"""
    g = nx.DiGraph()
    g.add_node("二叉树的退化", name="二叉树的退化", type="Chapter", description="笔记章节")
    g.add_node("链表", name="链表", type="DataStructure", description="笔记补充理解")
    g.add_node("二叉树退化", name="二叉树退化", type="Concept", description="极端情况退化为线性结构")
    g.add_node("二叉树", name="二叉树", type="DataStructure", description="笔记补充理解")
    g.add_edge("二叉树的退化", "链表", relationship_name="包含", description="")
    g.add_edge("二叉树的退化", "二叉树退化", relationship_name="包含", description="")
    g.add_edge("二叉树的退化", "二叉树", relationship_name="使用", description="退化场景使用")
    return g


def test_annexation_edge_blocked():
    """笔记章 →包含→ 基准已有知识点：被拦截，不产生边写入"""
    recorder = _RecordingStorage()
    stats = write_append(recorder, _note_graph(), _snapshot())

    texts = _statement_texts(recorder)
    edge_writes = [t for t in texts if "RELATION" in t]
    # 只写两条边：退化章→新知识点（包含）、退化章→二叉树（使用）
    assert len(edge_writes) == 2
    assert not any('"链表"' in t for t in edge_writes)
    assert stats["annexation_blocked"] == 1
    assert stats["edges_created"] == 2


def test_new_node_contains_not_blocked():
    """笔记章 →包含→ 笔记新知识点：正常挂载不受拦截"""
    recorder = _RecordingStorage()
    stats = write_append(recorder, _note_graph(), _snapshot())

    texts = _statement_texts(recorder)
    edge_writes = [t for t in texts if "RELATION" in t]
    assert any('"二叉树的退化"' in t and '"二叉树退化"' in t for t in edge_writes)


def test_reference_semantic_edges_not_blocked():
    """引用语义边（使用/应用等）→ 基准已有节点：不拦截"""
    recorder = _RecordingStorage()
    stats = write_append(recorder, _note_graph(), _snapshot())

    texts = _statement_texts(recorder)
    edge_writes = [t for t in texts if "RELATION" in t]
    assert any('"使用"' in t and '"二叉树"' in t for t in edge_writes)


def test_stats_field_in_result():
    """annexation_blocked 字段始终存在（confirm 响应透传依赖）"""
    recorder = _RecordingStorage()
    stats = write_append(recorder, _note_graph(), _snapshot())
    assert "annexation_blocked" in stats
