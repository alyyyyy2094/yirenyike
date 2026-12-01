"""RAG 检索薄弱加权（个性化方向三 3.2）——个人相关度因子与融合排序回归

覆盖：因子纯函数（薄弱前移/已掌握阻尼/冷启动恒1/α=0关闭/最薄弱优先）、
画像展平（跨图同名取最小、未作答忽略）、融合分叠加与排序影响、
退化路径（无实体/无画像）行为不变。
"""
import asyncio

import pytest

from app.config import settings
from app.engines.rag.pipeline import (
    ChunkResult,
    RagPipeline,
    _build_mastery_lookup,
    compute_personal_factor,
)


def _chunk(chunk_id: int, cosine: float, entities: list[str], kg_graph_id: int | None = 1) -> ChunkResult:
    return ChunkResult(
        chunk_id=chunk_id,
        text=f"片段{chunk_id}",
        metadata={},
        entities=entities,
        cosine_score=cosine,
        kg_graph_id=kg_graph_id,
    )


# ── compute_personal_factor 纯函数 ────────────────────────────────

def test_factor_no_profile_is_neutral():
    # 无画像 / 空画像：因子恒 1（冷启动纪律）
    assert compute_personal_factor(["链表"], None, 0.3) == 1.0
    assert compute_personal_factor(["链表"], {}, 0.3) == 1.0
    assert compute_personal_factor([], {"链表": 0.0}, 0.3) == 1.0


def test_factor_alpha_zero_disables():
    # α=0：配置关闭，行为与未加权完全一致
    assert compute_personal_factor(["链表"], {"链表": 0.0}, 0.0) == 1.0
    assert compute_personal_factor(["链表"], {"链表": 0.0}, -0.1) == 1.0


def test_factor_weak_boosts_front():
    # 薄弱前移：m=0 → 1+α；m=0.5 → 1+α/2
    assert compute_personal_factor(["链表"], {"链表": 0.0}, 0.3) == pytest.approx(1.3)
    assert compute_personal_factor(["链表"], {"链表": 0.5}, 0.3) == pytest.approx(1.15)
    assert compute_personal_factor(["链表"], {"链表": 0.8}, 0.3) == pytest.approx(1.06)


def test_factor_mastered_damped():
    # 已掌握（>0.8）恒乘 0.7 阻尼后移
    assert compute_personal_factor(["链表"], {"链表": 0.9}, 0.3) == 0.7
    assert compute_personal_factor(["链表"], {"链表": 1.0}, 0.3) == 0.7


def test_factor_weakest_entity_wins():
    # 多实体命中按最薄弱者计（薄弱前移）
    lookup = {"B树": 0.9, "B+树": 0.1}
    assert compute_personal_factor(["B树", "B+树"], lookup, 0.3) == pytest.approx(1.27)


def test_factor_unmatched_entities_neutral():
    # 实体均无掌握度记录：因子恒 1，不虚构薄弱
    assert compute_personal_factor(["红黑树"], {"链表": 0.0}, 0.3) == 1.0


# ── _build_mastery_lookup 画像展平 ────────────────────────────────

def test_lookup_flattens_and_keeps_weakest_across_graphs():
    profile = {
        "图A": {"链表": {"mastery": 0.6, "answered_count": 3, "uid": "u1"}},
        "图B": {"链表": {"mastery": 0.2, "answered_count": 1, "uid": "u2"}},
    }
    assert _build_mastery_lookup(profile) == {"链表": 0.2}


def test_lookup_skips_unanswered_and_invalid():
    profile = {
        "图A": {
            "链表": {"mastery": 0.5, "answered_count": 0, "uid": ""},  # 未作答不算
            "栈": {"mastery": "高", "answered_count": 2, "uid": ""},  # 非法值忽略
            "队列": {"mastery": 0.4, "answered_count": 1, "uid": ""},
        },
        "坏数据": "不是字典",
    }
    assert _build_mastery_lookup(profile) == {"队列": 0.4}
    assert _build_mastery_lookup(None) == {}


# ── 融合分叠加与排序 ──────────────────────────────────────────────

def test_fusion_applies_personal_factor_and_reorders(monkeypatch):
    async def fake_age(self, entities_by_graph):
        return {gid: {"entity_degrees": {e: 10 for e in ents}, "max_degree": 10}
                for gid, ents in entities_by_graph.items()}

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)
    monkeypatch.setattr(settings, "RAG_PERSONAL_ALPHA", 0.3)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [
        _chunk(1, 0.5, ["链表"]),   # 已掌握（0.9）→ 阻尼 0.7
        _chunk(2, 0.5, ["哈希"]),   # 薄弱（0.0）→ 前移 1.3
    ]
    profile = {"基准图": {
        "链表": {"mastery": 0.9, "answered_count": 4, "uid": ""},
        "哈希": {"mastery": 0.0, "answered_count": 2, "uid": ""},
    }}

    fused = asyncio.run(pipeline._graph_fusion(candidates, reader_profile=profile))

    # 度因子 = log(11)/log(11) = 1 → 基础融合分 = 0.5 × 1.3 = 0.65
    by_id = {c.chunk_id: c for c in fused}
    assert by_id[1].fused_score == pytest.approx(0.65 * 0.7)   # 已掌握阻尼
    assert by_id[2].fused_score == pytest.approx(0.65 * 1.3)   # 薄弱前移
    assert fused[0].chunk_id == 2  # 薄弱相关切片排到第一


def test_fusion_without_profile_unchanged(monkeypatch):
    async def fake_age(self, entities_by_graph):
        return {gid: {"entity_degrees": {e: 10 for e in ents}, "max_degree": 10}
                for gid, ents in entities_by_graph.items()}

    monkeypatch.setattr(RagPipeline, "_query_age_graph", fake_age)
    monkeypatch.setattr(settings, "RAG_FUSION_ALPHA", 0.3)
    monkeypatch.setattr(settings, "RAG_HUB_PENALTY_ALPHA", 0.0)
    monkeypatch.setattr(settings, "RAG_PERSONAL_ALPHA", 0.3)

    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [_chunk(1, 0.6, ["链表"]), _chunk(2, 0.5, ["哈希"])]

    fused = asyncio.run(pipeline._graph_fusion(candidates, reader_profile=None))

    # 无画像：个人因子恒 1，融合分与仅图信号时完全一致，余弦序保持
    assert fused[0].chunk_id == 1
    assert fused[0].fused_score == pytest.approx(0.6 * 1.3)
    assert fused[1].fused_score == pytest.approx(0.5 * 1.3)


def test_fusion_no_entities_degrades_to_cosine(monkeypatch):
    # 无实体退化路径不叠加个人因子（保持现状行为）
    monkeypatch.setattr(settings, "RAG_PERSONAL_ALPHA", 0.3)
    pipeline = RagPipeline(pg_dsn="postgresql://invalid")
    candidates = [_chunk(1, 0.9, []), _chunk(2, 0.7, [])]

    fused = asyncio.run(pipeline._graph_fusion(
        candidates, reader_profile={"基准图": {"链表": {"mastery": 0.0, "answered_count": 1, "uid": ""}}},
    ))

    assert [c.chunk_id for c in fused] == [1, 2]
    # 无实体退化：图因子/个人因子恒不增益，融合分等于纯余弦（排序不变）
    assert fused[0].fused_score == pytest.approx(0.9)
    assert fused[1].fused_score == pytest.approx(0.7)
