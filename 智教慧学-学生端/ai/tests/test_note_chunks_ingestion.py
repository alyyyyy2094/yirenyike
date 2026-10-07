"""追加合并切片补灌（ingest_note_chunks）回归

覆盖：
- 实体标注按"图节点名出现在切片文本"恢复（与 backfill 脚本同口径）；
- 同图同来源已有切片时幂等短路（不重复入检索域）；
- 空切片载荷直接返回 0；
- 入库器抛错向上传播（由 confirm 接口安静降级，不回滚合并）。

使用替身 ingestor，不连接真实 pgvector / BGE。
"""
import pytest

from app.kg_pipeline.pipeline import KGPipeline


class FakeIngestor:
    def __init__(self, has_source_result: bool = False, fail: bool = False):
        self.has_source_result = has_source_result
        self.fail = fail
        self.calls: list[dict] = []
        self.has_source_calls: list[tuple] = []

    async def has_source(self, kg_graph_id: int, source: str) -> bool:
        self.has_source_calls.append((kg_graph_id, source))
        return self.has_source_result

    async def ingest(self, chunks, entities_per_chunk, kg_graph_id=None, course_id=None, source=""):
        if self.fail:
            raise RuntimeError("bge down")
        self.calls.append({
            "chunk_texts": [c.text for c in chunks],
            "entities_per_chunk": entities_per_chunk,
            "kg_graph_id": kg_graph_id,
            "source": source,
        })
        return sum(len(v) for v in entities_per_chunk.values()) or len(chunks)


def _make_pipeline(ingestor: FakeIngestor) -> KGPipeline:
    # storage 注入占位对象（本链路不触库）；graph_name 显式给出避免解析默认图
    class FakeStorage:
        _graph_name = "kg_test"

    return KGPipeline(storage=FakeStorage(), ingestor=ingestor, enable_cross_chapter=False)


CHUNKS_PAYLOAD = [
    {"text": "栈是一种受限的线性表，后进先出。", "chunk_index": 0, "heading_path": ["第3章 栈和队列"]},
    {"text": "循环队列用取模运算实现队尾回绕。", "chunk_index": 1, "heading_path": ["第3章 栈和队列", "3.3 队列"]},
]

NODE_NAMES = ["栈", "队列", "链表"]


def test_entities_annotated_by_name_in_text():
    """节点名出现在切片文本中即标注，未出现的节点不进该切片的实体表"""
    import asyncio

    ingestor = FakeIngestor()
    pipeline = _make_pipeline(ingestor)

    inserted = asyncio.run(pipeline.ingest_note_chunks(
        CHUNKS_PAYLOAD, node_names=NODE_NAMES, kg_graph_id=12, source="笔记.md",
    ))

    assert inserted > 0
    assert not ingestor.has_source_calls or ingestor.has_source_calls == [(12, "笔记.md")]
    call = ingestor.calls[0]
    assert call["kg_graph_id"] == 12
    assert call["source"] == "笔记.md"
    # 切片 0 命中"栈"，切片 1 命中"队列"；未出现的"链表"不进任何实体表
    assert call["entities_per_chunk"].get(0) == ["栈"]
    assert call["entities_per_chunk"].get(1) == ["队列"]
    assert all("链表" not in hits for hits in call["entities_per_chunk"].values())


def test_idempotent_skip_when_source_exists():
    """同图同来源已有切片时短路返回 0，不再次调用入库器"""
    ingestor = FakeIngestor(has_source_result=True)
    pipeline = _make_pipeline(ingestor)

    import asyncio

    inserted = asyncio.run(pipeline.ingest_note_chunks(
        CHUNKS_PAYLOAD, node_names=NODE_NAMES, kg_graph_id=12, source="笔记.md",
    ))

    assert inserted == 0
    assert ingestor.calls == []


def test_empty_payload_returns_zero():
    import asyncio

    ingestor = FakeIngestor()
    pipeline = _make_pipeline(ingestor)

    inserted = asyncio.run(pipeline.ingest_note_chunks(
        [], node_names=NODE_NAMES, kg_graph_id=12, source="笔记.md",
    ))

    assert inserted == 0
    assert ingestor.calls == []


def test_ingestor_failure_propagates():
    """入库器异常向上抛出——confirm 接口负责捕获并安静降级（合并不回滚）"""
    import asyncio

    ingestor = FakeIngestor(fail=True)
    pipeline = _make_pipeline(ingestor)

    with pytest.raises(RuntimeError):
        asyncio.run(pipeline.ingest_note_chunks(
            CHUNKS_PAYLOAD, node_names=NODE_NAMES, kg_graph_id=12, source="笔记.md",
        ))
