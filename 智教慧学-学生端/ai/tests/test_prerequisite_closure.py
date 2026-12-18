"""AI 侧先修闭包：可信边、方向、深度、软先修与端点契约。"""
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.kg_pipeline.one_hop_context import select_upstream_closure
from app.kg_pipeline.prerequisite_gap import (
    build_prerequisite_closure,
    get_prerequisite_closure,
)
from app.kg_pipeline.queries import GraphQueryError
from app.kg_pipeline.relation_specs import (
    is_soft_prerequisite_edge,
    is_trusted_prerequisite_edge,
    prerequisite_endpoints,
)


def _node(node_id, uid, name, node_type="Algorithm"):
    return {"id": node_id, "uid": uid, "name": name, "type": node_type}


def _edge(source, target, relationship_name="依赖", **overrides):
    base = {
        "source": source,
        "target": target,
        "relationship_name": relationship_name,
        "layer": "fact",
        "review_status": "reviewed",
        "evidence_text": "教材原文证据",
        "confidence": "high",
    }
    base.update(overrides)
    return base


NODES = [
    _node("bfs", "uid-bfs", "广度优先搜索"),
    _node("fifo", "uid-fifo", "队列：先进先出", "Concept"),
    _node("linear", "uid-linear", "线性表", "DataStructure"),
    _node("chapter", "uid-6.3", "6.3 图的遍历", "Chapter"),
    _node("dup1", "uid-dup1", "队列", "DataStructure"),
    _node("dup2", "uid-dup2", "队列", "DataStructure"),
    _node("same1", "uid-same", "同名一", "DataStructure"),
    _node("same2", "uid-same", "同名二", "DataStructure"),
]

EDGES = [
    _edge("fifo", "bfs", evidence_text="BFS 用队列保存待访问节点，队首出队决定访问顺序。"),
    _edge("linear", "fifo", evidence_text="先理解线性表，再学队列。"),
    _edge("chapter", "bfs", evidence_text="章节包含关系，不应进入先修闭包。"),
    _edge("linear", "bfs", layer="pedagogy", evidence_text="教学提示，不应作为硬先修。"),
    _edge("linear", "bfs", review_status="draft", evidence_text="未复核，不应作为硬先修。"),
]


def _closure(**overrides):
    values = {
        "current_uid": "uid-bfs", "nodes": NODES, "edges": EDGES,
    }
    values.update(overrides)
    return build_prerequisite_closure(**values)


def _by_uid(result):
    return {item["node_uid"]: item for item in result["closure"]}


class TestRelationSpecSoft:
    def test_soft_relations_and_reversed_direction(self):
        for relation in ("使用", "基于"):
            edge = _edge("a", "b", relation)
            assert is_trusted_prerequisite_edge(edge) is False
            assert is_soft_prerequisite_edge(edge) is True
            assert prerequisite_endpoints(edge) == ("a", "b", "soft")
        assert prerequisite_endpoints(_edge("a", "b", "依赖")) == ("b", "a", "hard")
        assert prerequisite_endpoints(_edge("a", "b", "前提")) == ("b", "a", "hard")

    def test_soft_edge_requires_fact_review_evidence_and_confidence(self):
        assert not is_soft_prerequisite_edge(_edge("a", "b", "使用", layer="pedagogy"))
        assert not is_soft_prerequisite_edge(_edge("a", "b", "使用", review_status="draft"))
        assert not is_soft_prerequisite_edge(_edge("a", "b", "使用", evidence_text=""))
        assert not is_soft_prerequisite_edge(_edge("a", "b", "使用", confidence="low"))
        assert not is_soft_prerequisite_edge(_edge("a", "a", "使用"))


class TestClosure:
    def test_hard_closure_depth_and_trusted_gate(self):
        result = _closure()
        assert result["status"] == "ok"
        gaps = _by_uid(result)
        assert gaps["uid-fifo"]["depth"] == 1
        assert gaps["uid-fifo"]["relation_kind"] == "hard"
        assert gaps["uid-linear"]["depth"] == 2
        assert gaps["uid-linear"]["path_soft"] is False
        # chapter/pedagogy/draft 不进入闭包
        assert "uid-6.3" not in gaps
        assert gaps["uid-linear"]["review_status"] == "reviewed"

    def test_direction_is_upstream_only(self):
        nodes = [_node("a", "uid-a", "A"), _node("b", "uid-b", "B")]
        forward = build_prerequisite_closure(
            current_uid="uid-b", nodes=nodes, edges=[_edge("a", "b")], max_depth=2,
        )
        assert [item["node_uid"] for item in forward["closure"]] == ["uid-a"]
        reverse = build_prerequisite_closure(
            current_uid="uid-a", nodes=nodes, edges=[_edge("a", "b")],
        )
        assert reverse["status"] == "no_prerequisite_edges"

    def test_depth_limit_and_cycle(self):
        nodes = [
            _node("top", "uid-top", "Top"),
            _node("mid", "uid-mid", "Mid"),
            _node("deep", "uid-deep", "Deep"),
            _node("root", "uid-root", "Root"),
        ]
        edges = [_edge("mid", "top"), _edge("deep", "mid"), _edge("root", "deep")]
        shallow = build_prerequisite_closure(
            current_uid="uid-top", nodes=nodes, edges=edges, max_depth=2,
        )
        assert {item["node_uid"]: item["depth"] for item in shallow["closure"]} == {
            "uid-mid": 1, "uid-deep": 2,
        }
        deeper = build_prerequisite_closure(
            current_uid="uid-top", nodes=nodes, edges=edges, max_depth=3,
        )
        assert {item["node_uid"]: item["depth"] for item in deeper["closure"]} == {
            "uid-mid": 1, "uid-deep": 2, "uid-root": 3,
        }

        cyc = build_prerequisite_closure(
            current_uid="uid-a",
            nodes=[_node("a", "uid-a", "A"), _node("b", "uid-b", "B")],
            edges=[_edge("a", "b"), _edge("b", "a")],
        )
        assert [item["node_uid"] for item in cyc["closure"]] == ["uid-b"]

    def test_legacy_edge_without_layer_uses_evidence_and_review(self):
        edge = _edge("fifo", "bfs")
        edge.pop("layer")
        result = build_prerequisite_closure(
            current_uid="uid-bfs",
            nodes=[_node("bfs", "uid-bfs", "广度优先搜索"), _node("fifo", "uid-fifo", "先进先出", "Principle")],
            edges=[edge],
        )
        assert [item["node_uid"] for item in result["closure"]] == ["uid-fifo"]
        assert result["closure"][0]["layer"] == "fact"

    def test_soft_chain_and_hard_preferred_over_soft_same_depth(self):
        nodes = [
            _node("bfs", "uid-bfs", "广度优先搜索"),
            _node("queue", "uid-queue", "队列", "DataStructure"),
            _node("fifo", "uid-fifo", "先进先出", "Principle"),
            _node("traversal", "uid-traversal", "图的遍历", "Concept"),
        ]
        edges = [
            _edge("traversal", "bfs", evidence_text="先学图的遍历。"),
            _edge("bfs", "queue", relationship_name="使用", evidence_text="BFS 使用队列。"),
            _edge("queue", "fifo", relationship_name="基于", evidence_text="队列基于先进先出。"),
            _edge("bfs", "fifo", relationship_name="使用", evidence_text="BFS 直接使用先进先出。"),
        ]
        result = build_prerequisite_closure(
            current_uid="uid-bfs", nodes=nodes, edges=edges, max_depth=2,
        )
        gaps = _by_uid(result)
        assert gaps["uid-traversal"]["path_soft"] is False
        assert gaps["uid-queue"]["path_soft"] is True
        assert gaps["uid-queue"]["relation_kind"] == "soft"
        assert gaps["uid-fifo"]["depth"] == 1
        assert gaps["uid-fifo"]["path_soft"] is True
        # 同深度同路径类型时排序稳定：硬先修排软先修前
        names = [item["node_uid"] for item in result["closure"]]
        assert names.index("uid-traversal") < names.index("uid-queue")

    def test_identity_statuses(self):
        assert _closure(current_uid="uid-missing")["status"] == "identity_unresolved"
        assert _closure(current_uid="uid-same")["status"] == "ambiguous"
        by_name = _closure(current_uid=None, current_name="队列")
        assert by_name["status"] == "ambiguous"
        assert _closure(current_uid=None, current_name="不存在")["status"] == "identity_unresolved"
        # UID 明确但不存在时不回退同名
        missing_uid = _closure(current_uid="uid-missing", current_name="广度优先搜索")
        assert missing_uid["status"] == "identity_unresolved"

    def test_select_upstream_closure_excludes_excluded_types(self):
        nodes = [
            _node("bfs", "uid-bfs", "广度优先搜索"),
            {"id": "alias", "uid": "uid-alias", "name": "别名", "type": "alias"},
        ]
        edges = [_edge("alias", "bfs", evidence_text="别名不是独立知识点。")]
        assert select_upstream_closure(nodes, edges, "bfs") == []

    def test_get_prerequisite_closure_reads_graph(self):
        graph = {"nodes": NODES, "edges": EDGES}
        with patch("app.kg_pipeline.prerequisite_gap.get_full_graph", return_value=graph) as read:
            result = get_prerequisite_closure("fixture_graph", node_uid="uid-bfs", max_depth=2)
        read.assert_called_once_with("fixture_graph")
        assert result["status"] == "ok"
        assert result["graph"] == {"name": "fixture_graph"}
        assert {item["node_uid"] for item in result["closure"]} >= {"uid-fifo"}


@pytest.mark.asyncio
async def test_ai_prerequisite_gap_route_contract():
    from app.main import app
    from app.config import settings

    payload = {"graph_name": "fixture_graph", "node_uid": "uid-bfs", "max_depth": 2}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/kg/prerequisite-gap", json=payload)).status_code == 403
        headers = {"X-Service-Token": settings.SERVICE_TOKEN}
        assert (await client.post("/kg/prerequisite-gap", json=payload, headers=headers)).status_code == 403
        headers["X-Student-ID"] = "101"
        with patch("app.api.kg.require_graph_access", AsyncMock(return_value="fixture_graph")), \
             patch("app.kg_pipeline.prerequisite_gap.get_full_graph",
                   return_value={"nodes": NODES, "edges": EDGES}):
            response = await client.post("/kg/prerequisite-gap", json=payload, headers=headers)
            assert response.status_code == 200
            body = response.json()
            assert body["schema_version"] == "prerequisite-closure.v1"
            assert body["status"] == "ok"
            assert body["current"]["node_uid"] == "uid-bfs"
            assert body["closure"]
            bad = await client.post(
                "/kg/prerequisite-gap",
                json={**payload, "graph_name": "bad';"},
                headers=headers,
            )
            assert bad.status_code == 422
        with patch("app.api.kg.require_graph_access", AsyncMock(return_value="fixture_graph")), \
             patch("app.kg_pipeline.prerequisite_gap.get_full_graph", side_effect=GraphQueryError("down")):
            assert (await client.post("/kg/prerequisite-gap", json=payload, headers=headers)).status_code == 503

