"""真实 AGE 追加合并事务/并发回归（AM-01）

默认跳过；设置 ``KG_AGE_TEST_DSN`` 指向可写 AGE 测试库后运行：

    KG_AGE_TEST_DSN="host=127.0.0.1 port=5432 dbname=chuma user=chuma password=chuma" \
        python -m pytest tests/test_kg_append_age_integration.py -q

只创建随机图 ``kg_am01_<uuid>``，结束时 drop_graph；不触碰业务表。
"""
from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import networkx as nx
import pytest

from app.kg_pipeline import storage_append
from app.kg_pipeline.age_client import execute_cypher
from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeConnectionError, AgeStorage

AGE_TEST_DSN = os.environ.get("KG_AGE_TEST_DSN", "")

pytestmark = pytest.mark.skipif(
    not AGE_TEST_DSN,
    reason="设置 KG_AGE_TEST_DSN 后运行真实 AGE 集成测试",
)


@pytest.fixture()
def storage():
    name = f"kg_am01_{uuid.uuid4().hex[:12]}"
    store = AgeStorage(dsn=AGE_TEST_DSN, graph_name=name)
    store.initialize_graph()
    try:
        yield store
    finally:
        store.drop_graph()


def _seed(store: AgeStorage) -> None:
    graph = nx.DiGraph()
    graph.add_node("base-ch", name="第1章 基准", type="Chapter", description="基准章")
    graph.add_node("base-k", name="基准知识点", type="Concept", description="基准描述")
    graph.add_edge("base-ch", "base-k", relationship_name="包含", description="")
    store.write_graph(graph)


def _count(store: AgeStorage, query: str, params: dict) -> int:
    conn = store._get_conn()
    try:
        with conn.cursor() as cur:
            execute_cypher(cur, store._graph_name, query, "cnt agtype", params)
            return int(_strip_agtype(cur.fetchone()[0]))
    finally:
        conn.close()


def test_last_edge_failure_leaves_no_partial_graph(storage):
    _seed(storage)
    before_nodes = _count(storage, "MATCH (n:Entity) RETURN count(n)", {})
    before_edges = _count(storage, "MATCH ()-[r:RELATION]->() RETURN count(r)", {})

    graph = nx.DiGraph()
    graph.add_node("fail-a", name="回滚节点A", type="Concept", description="")
    graph.add_node("fail-b", name="回滚节点B", type="Concept", description="")
    graph.add_edge("fail-a", "fail-b", relationship_name="使用", description="")
    graph.add_edge("fail-b", "fail-a", relationship_name="使用", description="")

    creates = {"count": 0}

    def flaky(cur, graph_name, body, columns, params=None):
        if "CREATE (a)-[r:RELATION" in body:
            creates["count"] += 1
            if creates["count"] == 2:
                raise RuntimeError("last edge failure")
        return execute_cypher(cur, graph_name, body, columns, params)

    with mock.patch.object(storage_append, "execute_cypher", side_effect=flaky):
        with pytest.raises(AgeConnectionError, match="append write failed"):
            storage_append.write_append(storage, graph)

    assert creates["count"] == 2, "失败必须发生在最后一条边"
    assert _count(storage, "MATCH (n:Entity) RETURN count(n)", {}) == before_nodes
    assert _count(storage, "MATCH ()-[r:RELATION]->() RETURN count(r)", {}) == before_edges
    node_names = {info["name"] for info in storage_append.snapshot_existing(storage)["node_info"].values()}
    assert "回滚节点A" not in node_names and "回滚节点B" not in node_names


def test_concurrent_merges_serialize_and_do_not_duplicate_edges(storage):
    _seed(storage)
    graph = nx.DiGraph()
    graph.add_node("conc-a", name="并发新节点", type="Concept", description="")
    graph.add_edge("conc-a", "base-k", relationship_name="使用", description="")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(storage_append.write_append, storage, graph)
            for _ in range(2)
        ]
        results = [future.result() for future in futures]

    # 两个确认合并都基于最新快照：只有先拿到锁的写入创建节点/边
    assert sorted(result["edges_created"] for result in results) == [0, 1]
    assert _count(storage, "MATCH (n:Entity {id: $id}) RETURN count(n)", {"id": "conc-a"}) == 1
    assert _count(
        storage,
        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) RETURN count(r)",
        {"src": "conc-a", "dst": "base-k"},
    ) == 1
