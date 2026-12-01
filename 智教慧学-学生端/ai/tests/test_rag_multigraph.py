"""RAG 图信号融合多图治本（STATUS 问题 4）——切片用自己图的度数信号回归

覆盖：按切片 kg_graph_id 分组查图、各图因子独立生效、图缺席/无图身份的
退化路径（该切片退纯余弦）、id→图名解析与逐图组装（全部 mock，不连真库、
不触碰驱动连接层）。
"""
import asyncio
import math

import pytest

from app.config import settings
from app.engines.rag.pipeline import ChunkResult, RagPipeline


def _chunk(chunk_id: int, cosine: float, entities: list[str], kg_graph_id: int | None) -> ChunkResult:
    return ChunkResult(
        chunk_id=chunk_id,
        text=f"片段{chunk_id}",
        metadata={},
        entities=entities,
        cosine_score=cosine,
        kg_graph_id=kg_graph_id,
    )


def test_fusion_queries_each_chunk_own_graph(monkeypatch):
    """两图切片各自用自己图的度数：同实体名在两图度数不同 → 融合分不同"""
    received: dict[int, list[str]] = {}

    async def fake_age(self, entities_by_graph):
        received.update(entities_by_graph)
        # 两图同一量纲基线（max=10），实体度数不同：图10 核心10、图11 新图1
        infos = {}
        for gid, ents in entities_by_graph.items():
            degree = 10 if gid == 10 else 1
            infos[gid] = {"entity_degrees": {e: degree for e in ents}, "max_degree": 10}
        return infos

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [
        _chunk(1, 0.5, ["链表"], 10),   # 老图核心实体 → 因子 1
        _chunk(2, 0.5, ["链表"], 11),   # 新图低度实体 → 因子 < 1
    ]
    fused = asyncio.run(pipeline._graph_fusion(candidates))

    # 分组正确：两图各自的实体集分开传
    assert set(received) == {10, 11}
    assert received[10] == ["链表"] and received[11] == ["链表"]
    by_id = {c.chunk_id: c for c in fused}
    assert by_id[1].fused_score == pytest.approx(0.5 * 1.3)  # log(11)/log(11)=1
    # 新图因子 = log(1+1)/log(10+1)
    assert by_id[2].fused_score == pytest.approx(0.5 * (1 + 0.3 * (math.log(2) / math.log(11))))
    assert fused[0].chunk_id == 1  # 同余弦时老图核心切片靠前


def test_fusion_graph_absent_degrades_that_chunk_only(monkeypatch):
    """图11 解析失败（fake 只回图10）：图11 切片退纯余弦，图10 切片正常融合"""
    async def fake_age(self, entities_by_graph):
        return {10: {"entity_degrees": {"链表": 10}, "max_degree": 10}}

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [
        _chunk(1, 0.5, ["链表"], 10),
        _chunk(2, 0.5, ["链表"], 11),   # absent 图 → 图因子 0
    ]
    fused = asyncio.run(pipeline._graph_fusion(candidates))

    by_id = {c.chunk_id: c for c in fused}
    assert by_id[1].fused_score == pytest.approx(0.5 * 1.3)
    assert by_id[2].fused_score == pytest.approx(0.5)   # 纯余弦
    assert fused[0].chunk_id == 1


def test_fusion_hub_penalty_reduces_degree_advantage(monkeypatch):
    """枢纽惩罚：同余弦时高度实体仍略靠前，但分差小于纯增益。"""
    async def fake_age(self, entities_by_graph):
        return {10: {"entity_degrees": {"旧图核心": 10, "新图低度": 1}, "max_degree": 10}}

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.0)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.1)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [
        _chunk(1, 0.5, ["旧图核心"], 10),
        _chunk(2, 0.5, ["新图低度"], 10),
    ]
    fused = asyncio.run(pipeline._graph_fusion(candidates))

    by_id = {c.chunk_id: c for c in fused}
    assert by_id[1].fused_score == pytest.approx(0.5 * 0.9)
    assert by_id[2].fused_score == pytest.approx(0.5 * (1 - 0.1 * (math.log(2) / math.log(11))))
    assert by_id[1].fused_score < by_id[2].fused_score


def test_fusion_chunks_without_graph_id_skip_age(monkeypatch):
    """无图身份的切片不触发图查询，个人因子仍生效（冷启动纪律）"""
    called = []

    async def fake_age(self, entities_by_graph):
        called.append(entities_by_graph)
        return {}

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)
    monkeypatch.setattr(settings, "RAG_PERSONAL_ALPHA", 0.3)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [_chunk(1, 0.5, ["链表"], None)]
    profile = {"基准图": {"链表": {"mastery": 0.0, "answered_count": 2, "uid": ""}}}
    fused = asyncio.run(pipeline._graph_fusion(candidates, reader_profile=profile))

    assert called == []            # 全体切片无图身份 → 不查图
    assert fused[0].fused_score == pytest.approx(0.5 * 1.3)  # 薄弱前移仍生效


def test_fusion_age_failure_degrades_all_to_cosine(monkeypatch):
    """_query_age_graph 抛异常：全部切片退纯余弦排序（退化纪律不变）"""
    async def fake_age(self, entities_by_graph):
        raise RuntimeError("AGE down")

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [_chunk(1, 0.9, ["链表"], 10), _chunk(2, 0.7, ["哈希"], 10)]
    fused = asyncio.run(pipeline._graph_fusion(candidates))

    assert [c.chunk_id for c in fused] == [1, 2]
    assert fused[0].fused_score == pytest.approx(0.9)


def test_resolve_graph_names_maps_ids():
    """id→图名批量解析：返回 {id: 图名} 映射"""
    pipeline = RagPipeline(pg_dsn="postgresql://invalid")

    rows = [(10, "graph_old"), (11, "graph_new")]
    cursor = type("StubCursor", (), {"execute": lambda self, *a: None, "fetchall": lambda self: rows})()

    assert pipeline._resolve_graph_names(cursor, [10, 11]) == {10: "graph_old", 11: "graph_new"}


def test_collect_graph_infos_skips_unresolved_graph():
    """逐图组装：解析到的图调度数查询，解析不到的图 absent"""
    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    queried = []

    def fake_degrees(self, cur, graph_name, entities):
        queried.append((graph_name, list(entities)))
        top = 10 if graph_name == "graph_old" else 1
        return {"entity_degrees": {e: top for e in entities}, "max_degree": top}

    type(pipeline)._query_entity_degrees = fake_degrees
    try:
        result = pipeline._collect_graph_infos(
            object(),  # 度数查询已 mock，游标不触达
            {10: "graph_old", 11: "graph_new"},
            {10: ["链表"], 11: ["哈希"], 99: ["孤儿"]},
        )
    finally:
        del type(pipeline)._query_entity_degrees

    assert result[10] == {"entity_degrees": {"链表": 10}, "max_degree": 10}
    assert result[11] == {"entity_degrees": {"哈希": 1}, "max_degree": 1}
    assert 99 not in result       # 图不存在 → absent → 该组切片退纯余弦
    assert queried == [("graph_old", ["链表"]), ("graph_new", ["哈希"])]
