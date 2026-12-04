"""别名归并（改善项 6 前半）回归

覆盖：
- resolve_alias_hits：基准节点别名命中待并入节点（归一化走 normalize_name，红线 6）；
- compute_append_plan：alias 合并条目标注 match_type/canonical_name；
  向量疑似同义仅产出预览建议（suggest_name），不自动合并；
- resolve_user_alias_merges：裁决对校验（非法对忽略），用户裁决优先于自动命中；
- write_append：别名节点重定向到基准节点写入、边端点重定向、别名回写。

不连接真实 AGE/BGE：嵌入用替身，数据库连接用 MagicMock 捕获调用。
"""
from unittest import mock

import networkx as nx

from app.kg_pipeline import storage_append
from app.kg_pipeline.storage_append import (
    compute_append_plan,
    resolve_alias_hits,
    resolve_user_alias_merges,
    write_append,
)


def _snapshot(aliases: dict[str, list[str]] | None = None) -> dict:
    base = {
        "B树": {"name": "B树", "type": "DataStructure", "description": "平衡多路搜索树", "uid": "u-btree", "aliases": (aliases or {}).get("B树", [])},
        "红黑树": {"name": "红黑树", "type": "DataStructure", "description": "自平衡二叉搜索树", "uid": "u-rb", "aliases": []},
    }
    return {
        "node_info": base,
        "edge_keys": {("第7章 查找", "B树", "包含")},
    }


def _graph(nodes: dict[str, str], edges: list[tuple[str, str]] | None = None) -> nx.DiGraph:
    g = nx.DiGraph()
    for nid, desc in nodes.items():
        g.add_node(nid, name=nid, type="DataStructure", description=desc)
    for src, dst in edges or []:
        g.add_edge(src, dst, relationship_name="使用", description="")
    return g


# ---------------------------------------------------------------------------
# resolve_alias_hits / compute_append_plan
# ---------------------------------------------------------------------------

def test_alias_hit_resolved():
    """基准节点登记过别名 B-树 → 待并入的 B-树 命中规范节点 B树"""
    snapshot = _snapshot(aliases={"B树": ["B-树"]})
    graph = _graph({"B-树": "B tree 的另一种写法"})

    hits = resolve_alias_hits(graph, snapshot)
    assert hits == {"B-树": "B树"}


def test_exact_match_not_alias():
    """同名节点走精确合并，不进别名解析"""
    snapshot = _snapshot(aliases={"B树": ["B-树"]})
    graph = _graph({"B树": "补充描述"})

    assert resolve_alias_hits(graph, snapshot) == {}


def test_plan_marks_alias_merge():
    """预览条目：alias 命中标 match_type=alias + canonical_name，计入合并清单"""
    snapshot = _snapshot(aliases={"B树": ["B-树"]})
    graph = _graph({"B-树": "B tree 的另一种写法", "新概念": "全新知识点"})

    plan = compute_append_plan(graph, snapshot, suggest=False)

    alias_entry = next(e for e in plan["merge_nodes"] if e["name"] == "B-树")
    assert alias_entry["match_type"] == "alias"
    assert alias_entry["canonical_name"] == "B树"
    assert [e["name"] for e in plan["new_nodes"]] == ["新概念"]


def test_plan_vector_suggestion(monkeypatch):
    """向量疑似同义：top-1 相似度超阈值 → suggest_name 建议项；不自动合并"""
    # 替身嵌入：与 "B树" 同向的向量表示疑似同义，正交向量表示无关
    vecs = {
        "B树的变体讲解": [0.99, 0.01, 0.0],
        "完全无关的内容": [0.0, 0.0, 1.0],
        "B树": [1.0, 0.0, 0.0],
        "红黑树": [0.0, 1.0, 0.0],
    }

    def fake_embed(texts):
        # _node_vector_text 产出 "名字 描述首行"，按首个空白前的名字查表
        return [vecs[t.split(" ")[0]] for t in texts]

    monkeypatch.setattr(storage_append, "_embed_texts", fake_embed)

    snapshot = _snapshot()
    graph = _graph({"B树的变体讲解": "讲解", "完全无关的内容": "无关"})

    plan = compute_append_plan(graph, snapshot, suggest=True)

    by_name = {e["name"]: e for e in plan["new_nodes"]}
    assert by_name["B树的变体讲解"]["suggest_name"] == "B树"
    assert by_name["B树的变体讲解"]["suggest_similarity"] >= 0.7
    assert "suggest_name" not in by_name["完全无关的内容"]
    # 两条都仍在"将新建"清单——建议不改变合并判定
    assert len(plan["new_nodes"]) == 2


def test_plan_without_bge_has_no_suggestion(monkeypatch):
    """BGE 不可用（_embed_texts 返回 None）→ 无建议，预览退化为纯同名差集"""
    monkeypatch.setattr(storage_append, "_embed_texts", lambda texts: None)

    snapshot = _snapshot()
    graph = _graph({"B树的变体讲解": "讲解"})

    plan = compute_append_plan(graph, snapshot, suggest=True)

    assert "suggest_name" not in plan["new_nodes"][0]


def test_plan_suggest_type_mismatch_filtered(monkeypatch):
    """类型一致约束（2026-10-11 复验）：Chapter 与 Concept 同分不建建议；同为 Chapter 正常建议"""
    vecs = {
        "结点的层次与树的深度": [1.0, 0.0, 0.0],
        "树的深度": [1.0, 0.0, 0.0],  # Concept——与上面的 Chapter 节点向量完全同向
        "5.1 树的定义与基本术语": [0.0, 1.0, 0.0],
        "树的定义": [0.0, 1.0, 0.0],
    }

    def fake_embed(texts):
        return [vecs[next(k for k in vecs if t.startswith(k))] for t in texts]

    monkeypatch.setattr(storage_append, "_embed_texts", fake_embed)

    snapshot = {
        "node_info": {
            "树的深度": {"name": "树的深度", "type": "Concept", "description": "最大层次", "uid": "u1"},
            "5.1 树的定义与基本术语": {"name": "5.1 树的定义与基本术语", "type": "Chapter", "description": "", "uid": "u2"},
        },
        "edge_keys": set(),
    }
    g = nx.DiGraph()
    g.add_node("结点的层次与树的深度", name="结点的层次与树的深度", type="Chapter", description="")
    g.add_node("树的定义", name="树的定义", type="Chapter", description="")

    plan = compute_append_plan(g, snapshot, suggest=True)
    by_name = {e["name"]: e for e in plan["new_nodes"]}

    # Chapter 与 Concept 同分不建建议（跨类型在候选阶段即被过滤，而非选全局 top-1 再否决）
    assert "suggest_name" not in by_name["结点的层次与树的深度"]
    # 同为 Chapter 正常建议，且名字互含 + 满相似 → 默认并入
    assert by_name["树的定义"]["suggest_name"] == "5.1 树的定义与基本术语"
    assert by_name["树的定义"]["suggest_default"] is True


def test_plan_suggest_default_gate(monkeypatch):
    """默认并入门槛：≥0.80 且名字互含才默认勾选；高分互不包含（树的度/树的深度类）与低分都不默认"""
    vecs = {
        "树的定义": [1.0, 0.0],
        "5.1 树的定义与基本术语": [1.0, 0.0],  # 与树的定义互含 + 满相似
        "树的度": [1.0, 0.0],
        "树的深度": [1.0, 0.0],  # 与树的度同向但互不包含——实测 0.86 高分错配原型
        "子树的划分": [0.75, 0.6614378277661477],  # 与树的深度余弦恰 0.75
    }

    def fake_embed(texts):
        return [vecs[next(k for k in vecs if t.startswith(k))] for t in texts]

    monkeypatch.setattr(storage_append, "_embed_texts", fake_embed)

    snapshot = {
        "node_info": {
            "5.1 树的定义与基本术语": {"name": "5.1 树的定义与基本术语", "type": "Chapter", "description": "", "uid": "u1"},
            "树的深度": {"name": "树的深度", "type": "Concept", "description": "", "uid": "u2"},
        },
        "edge_keys": set(),
    }
    g = nx.DiGraph()
    g.add_node("树的定义", name="树的定义", type="Chapter", description="")
    g.add_node("树的度", name="树的度", type="Concept", description="")
    g.add_node("子树的划分", name="子树的划分", type="Concept", description="")

    plan = compute_append_plan(g, snapshot, suggest=True)
    by_name = {e["name"]: e for e in plan["new_nodes"]}

    good = by_name["树的定义"]
    assert good["suggest_name"] == "5.1 树的定义与基本术语" and good["suggest_default"] is True
    # 高分（1.0）但互不包含：照常展示建议，不默认勾选——防止顺手确认造成错融
    bad = by_name["树的度"]
    assert bad["suggest_name"] == "树的深度" and bad["suggest_default"] is False
    # 相似度 0.75 在建议阈值之上、默认门槛之下：建议但不默认
    low = by_name["子树的划分"]
    assert low["suggest_name"] == "树的深度" and low["suggest_default"] is False


def test_merge_plan_model_keeps_suggest_default():
    """回归：MergeNodePlan 必须声明 suggest_default——pydantic 过滤未声明字段
    （同 OperationQuestionOut 漏 description 的坑），漏声明则默认勾选标记
    在 worker 序列化时被丢掉、到不了前端（2026-10-12 实测踩坑）"""
    from app.kg_pipeline.models import MergePlan

    plan = MergePlan(target_graph="kg_test", new_nodes=[{
        "name": "树的定义", "type": "Chapter",
        "suggest_name": "5.1 树的定义与基本术语", "suggest_similarity": 0.8,
        "suggest_default": True,
    }])

    assert plan.new_nodes[0].suggest_default is True


# ---------------------------------------------------------------------------
# resolve_user_alias_merges
# ---------------------------------------------------------------------------

def test_user_alias_pairs_validated():
    snapshot = _snapshot()
    graph = _graph({"B树的变体讲解": "讲解", "完全无关的内容": "无关"})

    alias_map, ignored = resolve_user_alias_merges(graph, snapshot, [
        {"alias": "B树的变体讲解", "target": "B树"},   # 合法
        {"alias": "不存在的节点", "target": "B树"},      # alias 不在待并入图 → 忽略
        {"alias": "完全无关的内容", "target": "没有的"},  # target 不在基准图 → 忽略
    ])

    assert alias_map == {"B树的变体讲解": "B树"}
    assert len(ignored) == 2


def test_user_map_overrides_auto_hits():
    """用户裁决优先于快照别名自动命中（同 alias 指向不同规范名时以用户为准）"""
    snapshot = _snapshot(aliases={"红黑树": ["B-树"]})
    graph = _graph({"B-树": "讲解"})

    alias_map, _ignored = resolve_user_alias_merges(graph, snapshot, [
        {"alias": "B-树", "target": "B树"},
    ])

    # 自动命中是 红黑树，用户裁决为 B树 → 裁决覆盖
    assert alias_map == {"B-树": "B树"}


# ---------------------------------------------------------------------------
# write_append：别名重定向 + 回写（MagicMock 捕获数据库调用）
# ---------------------------------------------------------------------------

class _RecordingStorage:
    """_get_conn 返回带 MagicMock cursor 的假连接（write_append 只用这一条路径）"""

    _graph_name = "kg_test"

    def __init__(self):
        self.cursor = mock.MagicMock()
        self.conn = mock.MagicMock()
        self.conn.cursor.return_value.__enter__.return_value = self.cursor

    def _get_conn(self, **_kwargs):
        return self.conn


def _statement_texts(recorder: _RecordingStorage) -> list[str]:
    """每条 execute 的 SQL 文本 + 绑定参数 JSON 拼接视图

    查询经 age_client 参数化后，写入值在 params（JSON 串）里而非 SQL 文本内，
    断言以 JSON 双引号包值（如 '"id": "B树"'）匹配。
    """
    out = []
    for call in recorder.cursor.execute.call_args_list:
        text = str(call.args[0])
        params = str(call.args[1]) if len(call.args) > 1 else ""
        out.append(f"{text} {params}")
    return out


def test_write_append_alias_redirect_and_writeback():
    """别名节点并入规范节点：写入落在 "B树"，边端点重定向，别名追加进 n.aliases"""
    snapshot = _snapshot()  # "B树" 无别名
    graph = _graph(
        {"B-树": "B tree 的另一种写法", "红黑树": "自平衡的补充理解"},
        edges=[("B-树", "红黑树")],
    )
    recorder = _RecordingStorage()

    stats = write_append(recorder, graph, snapshot, alias_map={"B-树": "B树"})

    texts = _statement_texts(recorder)
    node_writes = [t for t in texts if "n.name" in t]
    edge_writes = [t for t in texts if "RELATION" in t]
    alias_writes = [t for t in texts if "aliases" in t]
    # 节点写入落在规范节点，别名 id 不单独建点
    assert len(node_writes) == 2
    assert any('"id": "B树"' in t for t in node_writes)
    assert not any('"id": "B-树"' in t for t in node_writes)
    # 边端点重定向到规范节点
    assert any('"src": "B树"' in t and '"dst": "红黑树"' in t for t in edge_writes)
    # 别名回写：n.aliases 内容包含别名 "B-树"
    assert alias_writes and "B-树" in alias_writes[0]
    assert stats["merged"] == 2 and stats["created"] == 0
    assert stats["aliases_written"] == 1


def test_write_append_auto_alias_hit_without_user_map():
    """快照里已有别名的变体再次合并 → 自动重定向，不再重复回写"""
    snapshot = _snapshot(aliases={"B树": ["B-树"]})
    graph = _graph({"B-树": "重复导入的补充"})

    recorder = _RecordingStorage()
    stats = write_append(recorder, graph, snapshot)

    texts = _statement_texts(recorder)
    node_writes = [t for t in texts if "n.name" in t]
    assert len(node_writes) == 1
    assert '"id": "B树"' in node_writes[0]
    # 别名已登记，无需再回写
    assert not any("aliases" in t for t in texts)
    assert stats["aliases_written"] == 0
    assert stats["merged"] == 1


def test_write_append_alias_edge_remap_self_loop_skipped():
    """别名与规范节点同时出现在待并入图且互有边 → 重定向后自环被剔除"""
    snapshot = _snapshot()
    graph = _graph(
        {"B树": "规范描述", "B-树": "别名描述"},
        edges=[("B-树", "B树")],
    )

    recorder = _RecordingStorage()
    stats = write_append(recorder, graph, snapshot, alias_map={"B-树": "B树"})

    # 重定向后 B树→B树 自环被跳过
    assert stats["edges_skipped"] == 1
    assert stats["edges_created"] == 0


# ---------------------------------------------------------------------------
# drop_excluded_nodes（预览剔除节点，2026-10-11 用户反馈）
# ---------------------------------------------------------------------------

def test_drop_excluded_nodes_removes_nodes_and_incident_edges():
    """剔除的节点从内存图移除，相关边一并消失；返回剔除数"""
    graph = _graph(
        {"目录": "杂质", "树的定义": "正文概念", "新概念": "全新知识点"},
        edges=[("目录", "树的定义"), ("树的定义", "新概念")],
    )

    dropped = storage_append.drop_excluded_nodes(graph, ["目录"])

    assert dropped == 1
    assert "目录" not in graph.nodes
    assert ("目录", "树的定义") not in graph.edges
    assert ("树的定义", "新概念") in graph.edges


def test_drop_excluded_nodes_unknown_names_ignored():
    """未命中的名字忽略不报错；空名单零改动"""
    graph = _graph({"树的定义": "正文概念"})

    assert storage_append.drop_excluded_nodes(graph, ["不存在的节点"]) == 0
    assert set(graph.nodes) == {"树的定义"}
    assert storage_append.drop_excluded_nodes(graph, []) == 0


def test_drop_excluded_nodes_drops_all_ids_sharing_name():
    """同名多节点（历史合并产物）全部剔除"""
    graph = nx.DiGraph()
    for nid in ("目录", "目录#2"):
        graph.add_node(nid, name="目录", type="Chapter", description="")
    graph.add_node("树的定义", name="树的定义", type="Concept", description="")

    assert storage_append.drop_excluded_nodes(graph, ["目录"]) == 2
    assert set(graph.nodes) == {"树的定义"}
