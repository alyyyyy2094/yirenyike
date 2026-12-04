"""事实卡数据与解析回归。"""

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.queries import parse_fact_cards

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA = REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-core-2026-11-30.json"
P0_DATA = REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-p0-2026-12-01.json"
P1_DATA = REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-p1-2026-12-01.json"

CORE_NODES = {
    "Dijkstra算法", "KMP算法", "循环队列", "快速排序", "广度优先搜索",
    "深度优先搜索", "Prim算法", "Kruskal算法", "拓扑排序", "哈希表",
    "二叉排序树", "AVL树", "归并排序", "堆排序", "折半查找",
}
P0_NODES = {"顺序表", "单链表", "栈", "队列", "二叉树遍历"}
P1_NODES = {"哈夫曼树", "线索二叉树", "邻接表", "希尔排序", "基数排序", "关键路径", "并查集"}


def test_core_fact_cards_schema():
    cards = []
    for path in (DATA, P0_DATA, P1_DATA):
        data = json.loads(path.read_text(encoding="utf-8"))
        cards.extend(data["cards"])
    assert len(cards) == 27
    names = {card["node"] for card in cards}
    assert names == CORE_NODES | P0_NODES | P1_NODES
    for card in cards:
        assert card["summary"]
        assert card["conditions"] and card["steps"] and card["common_errors"]
        assert card["complexity"]["time"] and card["complexity"]["space"]
        assert card["review_status"] == "unreviewed"
        assert card["evidence"], card["node"]
        for evidence in card["evidence"]:
            assert isinstance(evidence["chunk_id"], int)
            assert len(evidence["quote"]) >= 10


def test_parse_fact_cards_json_and_invalid():
    cards = [{"node": "A", "summary": "x"}]
    assert parse_fact_cards(json.dumps(cards)) == cards
    assert parse_fact_cards("") == []
    assert parse_fact_cards("not json") == []


@pytest.mark.asyncio
async def test_fact_card_route_requires_service_token_and_returns_projection():
    from app.config import settings
    from app.main import app

    payload = {
        "found": True, "concept": "快速排序",
        "cards": [{"summary": "分治划分"}],
        "evidence": [{"chunk_id": 201, "quote": "教材原文", "span": [0, 4]}],
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get(
            "/kg/graph/fact-card", params={"concept": "快速排序"}
        )).status_code == 403
        headers = {"X-Service-Token": settings.SERVICE_TOKEN, "X-Student-ID": "101"}
        with patch("app.api.kg.require_graph_access", AsyncMock(return_value="fixture_graph")), \
             patch("app.api.kg.get_fact_card", return_value=payload) as read:
            response = await client.get(
                "/kg/graph/fact-card",
                params={"concept": "快速排序", "graph_name": "fixture_graph"},
                headers=headers,
            )
            assert response.status_code == 200
            assert response.json()["evidence"][0]["chunk_id"] == 201
            read.assert_called_once_with("快速排序", "fixture_graph")
