"""题目→知识点挂接器单元测试 — 替身注入 AGE 查询与 BGE，不连真实服务"""

import asyncio

from app.exam_pipeline.linker import (
    EXACT_CONFIDENCE,
    SUBSTRING_CONFIDENCE,
    NodeLinker,
)
from app.exam_pipeline.models import ParsedQuestion
from app.kg_pipeline.queries import GraphQueryError


def make_q(no: str, hint: str) -> ParsedQuestion:
    return ParsedQuestion(no=no, content=f"题{no}", knowledge_hint=hint)


class FakeLinker(NodeLinker):
    """以假实现替换 _link_one 依赖的 AGE 搜索与语义搜索（monkeypatch 模块函数）"""

    def __init__(self, search_results=None, semantic_hits=None, search_error=False, **kwargs):
        super().__init__(**kwargs)
        self._search_results = search_results or []
        self._semantic_hits = semantic_hits or []
        self._search_error = search_error

    def _fake_search_sync(self, query, graph_name=None):
        if self._search_error:
            raise GraphQueryError("AGE down")
        return self._search_results

    async def _review_links(self, results):
        # 本文件仅覆盖召回层；语境复核及故障保护由test_exam_link_context覆盖。
        return results

    async def _link_one(self, q: ParsedQuestion):
        import app.exam_pipeline.linker as linker_mod

        async def fake_semantic(query, graph_names=None, top_k=1, embedder=None):
            return self._semantic_hits

        orig_search = linker_mod.search_nodes
        orig_semantic = linker_mod.semantic_search_nodes
        linker_mod.search_nodes = self._fake_search_sync
        linker_mod.semantic_search_nodes = fake_semantic
        try:
            return await super()._link_one(q)
        finally:
            linker_mod.search_nodes = orig_search
            linker_mod.semantic_search_nodes = orig_semantic


NODE = {"id": "快速排序", "name": "快速排序", "uid": "uid-1", "graph_name": "g"}


def test_exact_match_wins():
    lk = FakeLinker(search_results=[NODE])
    result = asyncio.run(lk.link([make_q("1", "快速排序")]))
    assert result[0].kg_node_name == "快速排序"
    assert result[0].kg_node_uid == "uid-1"
    assert result[0].match_type == "exact"
    assert result[0].confidence == EXACT_CONFIDENCE


def test_substring_single_candidate():
    lk = FakeLinker(search_results=[NODE])
    # hint 归一化后不是全等，但唯一子串命中
    result = asyncio.run(lk.link([make_q("1", "快速排序算法")]))
    assert result[0].match_type == "substring"
    assert result[0].confidence == SUBSTRING_CONFIDENCE


def test_multiple_substring_candidates_go_semantic():
    amb = [
        {"id": "冒泡排序", "name": "冒泡排序", "uid": "u2", "graph_name": "g"},
        {"id": "选择排序", "name": "选择排序", "uid": "u3", "graph_name": "g"},
    ]
    sem = [{"id": "冒泡排序", "name": "冒泡排序", "uid": "u2", "graph_name": "g", "semantic_score": 0.72}]
    lk = FakeLinker(search_results=amb, semantic_hits=sem)
    result = asyncio.run(lk.link([make_q("1", "交换排序")]))
    assert result[0].match_type == "semantic"
    assert result[0].kg_node_name == "冒泡排序"
    assert result[0].confidence == 0.72


def test_low_confidence_semantic_left_unlinked():
    sem = [{"id": "图", "name": "图", "uid": "u9", "graph_name": "g", "semantic_score": 0.31}]
    lk = FakeLinker(search_results=[], semantic_hits=sem, min_confidence=0.5)
    result = asyncio.run(lk.link([make_q("1", "克鲁斯卡尔")]))
    assert result[0].kg_node_name is None
    assert result[0].confidence is None


def test_empty_hint_left_unlinked():
    lk = FakeLinker()
    result = asyncio.run(lk.link([make_q("1", "")]))
    assert result[0].kg_node_name is None
    assert result[0].match_type is None


def test_age_down_falls_back_to_semantic():
    sem = [{"id": "栈", "name": "栈", "uid": "u4", "graph_name": "g", "semantic_score": 0.66}]
    lk = FakeLinker(search_error=True, semantic_hits=sem)
    result = asyncio.run(lk.link([make_q("1", "顺序栈")]))
    assert result[0].kg_node_name == "栈"
    assert result[0].match_type == "semantic"


def test_single_question_failure_does_not_break_batch():
    lk = FakeLinker()
    result = asyncio.run(lk.link([make_q("1", "栈"), make_q("2", "队列")]))
    # AGE/语义全不可用：两题都保留、挂接置空，不抛异常
    assert len(result) == 2
    assert all(r.kg_node_name is None for r in result)
