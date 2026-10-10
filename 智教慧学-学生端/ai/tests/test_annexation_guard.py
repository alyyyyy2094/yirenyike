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


# ---------------------------------------------------------------------------
# 同名异义节点拆分 confirm 回归（改善项 6 延伸，2026-10-10）
# 断言说明：写入经 age_client.execute_cypher 参数化——语句为固定模板、外部值全在
# 绑定参数里，因此按调用序核对绑定参数还原执行序列语义。
# ---------------------------------------------------------------------------

import json

import pytest

from app.kg_pipeline.node_split import NodeSplitError, confirm_split


def _split_plan(tmp_edges):
    return {
        "graph_name": "kg_test",
        "node": {"id": "old1", "name": "头结点", "type": "Concept", "description": "", "uid": "u-old"},
        "senses": [
            {"chapter_id": "ch2", "chapter_name": "第2章", "edges": tmp_edges[0]},
            {"chapter_id": "ch5", "chapter_name": "第5章", "edges": tmp_edges[1]},
        ],
        "questions": [{"id": 1, "type": "single_choice", "stem": "s"}],
        "mastery_count": 1,
    }


def _bind_params(call) -> dict:
    value = call.args[1][0] if len(call.args) > 1 else None
    return json.loads(value) if isinstance(value, str) else (value or {})


def test_confirm_split_creates_node_and_moves_edges():
    """确认拆分：按绑定参数还原序列——查重 → 新建 → 挂章 → 入边对(删旧+建新) → 出边对"""
    sense2_edges = [
        {"dir": "in", "peer_id": "xs", "peer_name": "线索二叉树", "peer_type": "Concept", "rel": "使用", "desc": ""},
        {"dir": "out", "peer_id": "xz", "peer_name": "线索链表", "peer_type": "Concept", "rel": "依赖", "desc": ""},
    ]
    plan = _split_plan([
        [{"dir": "in", "peer_id": "s23", "peer_name": "2.3 单链表", "peer_type": "Chapter", "rel": "包含", "desc": ""}],
        sense2_edges,
    ])

    recorder = _RecordingStorage()
    # fetchone 消费顺序：查重 → 新建 → 挂章 → 每条边(删+建)各一次；重名检查返回无命中
    recorder.cursor.fetchone.side_effect = [None] * 7

    with mock.patch("app.kg_pipeline.node_split.connect_age", return_value=recorder.conn), \
         mock.patch.object(_RecordingStorage, "_get_conn", return_value=recorder.conn):
        result = confirm_split(plan, sense_index=1, new_name="头结点·线索二叉树")

    assert result["moved_edges"] == 2
    assert result["new_name"] == "头结点·线索二叉树"
    assert result["questions_kept"] == 1

    calls = recorder.cursor.execute.call_args_list
    assert len(calls) == 7
    assert _bind_params(calls[0]) == {"name": "头结点·线索二叉树"}  # 查重
    p1 = _bind_params(calls[1])  # 新建节点
    assert p1["name"] == "头结点·线索二叉树" and p1["type"] == "Concept"
    assert "同名异义拆分" in p1["desc"] and "第5章" in p1["desc"]
    assert p1["id"] != p1["uid"] and p1["uid"]
    assert _bind_params(calls[2]) == {"cid": "ch5", "nid": p1["id"]}  # 挂载来源簇顶层章
    assert _bind_params(calls[3]) == {"src": "xs", "old": "old1"}  # 入边：删旧
    assert _bind_params(calls[4]) == {"src": "xs", "nid": p1["id"], "rel": "使用", "desc": ""}  # 入边：建新
    assert _bind_params(calls[5]) == {"old": "old1", "dst": "xz"}  # 出边：删旧
    assert _bind_params(calls[6]) == {"nid": p1["id"], "dst": "xz", "rel": "依赖", "desc": ""}  # 出边：建新
    recorder.conn.commit.assert_called_once()
    recorder.conn.rollback.assert_not_called()


def test_confirm_split_duplicate_name_rolls_back():
    """目标名已存在 → NodeSplitError 且回滚不提交"""
    plan = _split_plan([[{"dir": "in", "peer_id": "s23", "peer_name": "2.3 单链表", "peer_type": "Chapter", "rel": "包含", "desc": ""}], []])

    recorder = _RecordingStorage()
    recorder.cursor.fetchone.side_effect = [{"id": "exists"}]

    with mock.patch("app.kg_pipeline.node_split.connect_age", return_value=recorder.conn), \
         mock.patch.object(_RecordingStorage, "_get_conn", return_value=recorder.conn):
        with pytest.raises(NodeSplitError, match="已存在"):
            confirm_split(plan, sense_index=1, new_name="已有节点")
    recorder.conn.rollback.assert_called_once()
    recorder.conn.commit.assert_not_called()


def test_confirm_split_rejects_same_name_and_bad_index():
    plan = _split_plan([[], []])
    recorder = _RecordingStorage()
    with mock.patch("app.kg_pipeline.node_split.connect_age", return_value=recorder.conn), \
         mock.patch.object(_RecordingStorage, "_get_conn", return_value=recorder.conn):
        with pytest.raises(NodeSplitError, match="不能与原名相同"):
            confirm_split(plan, sense_index=0, new_name="头结点")
        with pytest.raises(NodeSplitError, match="越界"):
            confirm_split(plan, sense_index=5, new_name="x")
    # 两个校验都在取连接之前拦截：不触碰数据库、不提交
    recorder.conn.rollback.assert_not_called()
    recorder.conn.commit.assert_not_called()


def test_confirm_split_empty_name_rejected():
    plan = _split_plan([[], []])
    recorder = _RecordingStorage()
    with mock.patch("app.kg_pipeline.node_split.connect_age", return_value=recorder.conn), \
         mock.patch.object(_RecordingStorage, "_get_conn", return_value=recorder.conn):
        with pytest.raises(NodeSplitError, match="不能为空"):
            confirm_split(plan, sense_index=0, new_name="  ")
