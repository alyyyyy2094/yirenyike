"""共享样本、演算和真实回合出口测试，不连接学生库。"""
import asyncio
import json
from itertools import product
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.api import kg_gateway
from app.services.learning_algorithms.graph import shortest_path_trace
from app.services.teaching_runtime.lesson import project_lesson
from tools.lesson_fixtures import TARGET, case, catalog, samples


def test_shared_files_are_current():
    for name, data in [("samples", samples()), ("catalog", catalog())]:
        assert json.loads((TARGET / (name + ".json")).read_text(encoding="utf8")) == json.loads(json.dumps(data))


def test_partition_uses_input_identity_even_with_duplicate_keys():
    for values in product([0, 1, 2], repeat=4):
        for pivot in range(4):
            result = case("演示", "选择枢轴", algorithm="quick_partition", values=list(values), pivot_index=pivot)["result"]
            scene = result["render_hints"]["lesson"]["visuals"][0]
            for frame in scene["frames"]:
                assert sorted(pivot if n is None else n for n in frame["slots"]) == list(range(4))
            last = scene["frames"][-1]
            assert last["slots"][last["lo"]] == pivot
            assert all(values[e] <= values[pivot] for e in last["slots"][:last["lo"]])
            assert all(values[e] >= values[pivot] for e in last["slots"][last["lo"]+1:])


def test_verified_steps_and_downgrades():
    original = samples()["partition"]["result"]
    original.pop("render_hints")
    original["response_text"] = "🌳 数组 [6,3,8,2,7,1]。\n\n1. 取出 6\n2. 右侧填坑"
    projected = project_lesson(original, "快排")
    assert projected["render_hints"]["lesson"]["after"] == original["response_text"].index("1.")
    assert "render_hints" not in original
    assert project_lesson(original, "只用文字")["render_hints"]["text_only"]
    item = original["artifacts"][0]
    item["status"] = "draft"
    assert project_lesson(original, "快排") is original
    item["status"] = "validated"
    item["data"]["steps"][-1]["array"] = []
    assert project_lesson(original, "快排") is original
    item["data"]["parameters"] = {"algorithm": "quick_partition", "values": [1000]}
    assert project_lesson(original, "快排") is original


def test_same_graph_only_once_and_directed_graph_keeps_original():
    opts = dict(start="K", edges=[["K", "L"], ["K", "N"], ["L", "M"]])
    one = case("BFS", "访问", algorithm="bfs", **opts)["result"]
    two = case("DFS", "访问", algorithm="dfs", directed=False, **opts)["result"]
    two["artifacts"][0]["artifact_id"] = "other"
    combined = project_lesson({"text":"两种遍历", "artifacts": one["artifacts"] + two["artifacts"]}, "")
    views = combined["render_hints"]["lesson"]["visuals"]
    assert len(views) == 1 and views[0]["also"] == ["other"]
    assert views[0]["bfs"] == list("KLNM")
    assert views[0]["dfs"] == list("KLMN")
    assert "render_hints" not in case("DFS", "访问", algorithm="dfs", directed=True, **opts)["result"]


def test_reference_path_versions():
    sample = samples()["path"]
    for weight, distance in zip(sample["weights"], sample["expected"]):
        edges = [["A", "B", weight], *sample["edges"][1:]]
        assert shortest_path_trace(edges, "A", target="D")["distances"]["D"] == distance


def test_neighborhood_rejects_mismatch_and_isolates_mastery():
    asyncio.run(_neighborhood())


async def _neighborhood():
    request = SimpleNamespace(query_params={"graph_name":"fixture"})

    async def load(*args, **kwargs):
        return {"nodes":[{"name":"甲"},{"name":"乙"}]}

    async def hierarchy(uid, course, db):
        assert course == 10
        return {"unassigned_knowledge_points":[{"name":"甲", "degree":5 if uid==101 else 0,
                                               "answered_count":2, "confidence":"medium"}]}

    with patch.object(kg_gateway, "_proxy", side_effect=load), patch.object(
        kg_gateway, "_get_course_id_by_graph_name", return_value=10
    ), patch.object(kg_gateway.MasteryService, "get_mastery_hierarchy", new=AsyncMock(side_effect=hierarchy)) as get:
        with pytest.raises(HTTPException) as exc:
            await kg_gateway.get_graph_neighbors(request, 11, {"id":101}, None)
        assert exc.value.status_code == 404 and not get.called
        for uid, expected in [(101,1),(102,0)]:
            data = await kg_gateway.get_graph_neighbors(request, 10, {"id":uid}, None)
            assert [n["mastery"] for n in data["nodes"]] == [expected, None]
        get.side_effect = RuntimeError()
        data = await kg_gateway.get_graph_neighbors(request, 10, {"id":101}, None)
        assert data["mastery_status"] == "unavailable" and len(data["nodes"]) == 2


def test_wait_and_unfinished_event_do_not_expose_future_partition():
    from app.services.teaching_runtime.lesson import protect_wait, event_payload
    item = samples()["partition"]["result"]["artifacts"][0]
    payload = protect_wait({"artifacts":[item]})["artifacts"][0]
    assert payload["data"] == {"algorithm":"quick_partition", "initial":{"values":[6,3,8,2,7,1],"pivot":0}}
    assert event_payload("artifact_validated", item, "running") == payload
    assert event_payload("artifact_validated", item, "waiting") == payload
    assert event_payload("artifact_validated", item, "finished")["data"]["steps"]
