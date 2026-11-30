"""试点事实卡数据与解析回归。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.queries import parse_fact_cards

DATA = Path(r"G:\数媒\智教慧学-学生端\docs\audits\kg-baseline-2026-11-29\fact-cards-pilot-2026-11-30.json")


def test_pilot_fact_cards_schema():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    assert len(data["cards"]) == 5
    names = {card["node"] for card in data["cards"]}
    assert names == {"Dijkstra算法", "KMP算法", "循环队列", "快速排序", "广度优先搜索"}
    for card in data["cards"]:
        assert card["summary"]
        assert card["conditions"] and card["steps"] and card["common_errors"]
        assert card["complexity"]["time"] and card["complexity"]["space"]
        assert card["evidence"] and card["evidence"][0]["chunk_id"]
        assert len(card["evidence"][0]["quote"]) >= 10


def test_parse_fact_cards_json_and_invalid():
    cards = [{"node": "A", "summary": "x"}]
    assert parse_fact_cards(json.dumps(cards)) == cards
    assert parse_fact_cards("") == []
    assert parse_fact_cards("not json") == []
