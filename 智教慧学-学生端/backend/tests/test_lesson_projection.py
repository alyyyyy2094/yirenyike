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
from app.services.learning_algorithms.sort import quick_partition_trace, quick_sort_trace
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.teaching_runtime.lesson import entity_exists, frame_exists, project_lesson
from tools.lesson_fixtures import TARGET, case, catalog, samples


def test_shortest_path_accepts_plan_endpoint_phrasing():
    from app.services.teaching_runtime.p4.preflight import shortest_path_check_from_message

    check = shortest_path_check_from_message(
        "建有向图 A→B=4、B→D=2、A→C=5、C→D=3，求 A 到 D 的最短路径。",
    )
    assert check is not None
    assert check.start == "A" and check.target == "D" and check.directed
    assert check.weighted_edges == [("A", "B", 4), ("B", "D", 2), ("A", "C", 5), ("C", "D", 3)]


def test_frame_checkpoint_parses_natural_array_and_computes_left_value():
    from app.services.teaching_runtime.p4 import pilot

    problem = pilot.parse_prompt(
        "quick_partition",
        "用挖坑法，首元素为枢轴，对 6、3、8、2、7、1 做一趟快排划分，并让我猜一次",
    )
    assert problem.values == [6, 3, 8, 2, 7, 1] and problem.pivot_index == 0
    question = pilot.Question(problem=problem, field="left_value")
    assert pilot.expected(question) == ("8",)
    options = pilot.checkpoint_options(question)
    assert len(options) == 4 and "8" in {item["id"] for item in options}
    assert pilot.parse_answer(question, "8") == ("8",)
    assert pilot.parse_answer(question, "无") == ("无",)
    assert pilot.Question(problem=pilot.Partition(values=[1, 2]), field="left_value")
    assert pilot.expected(pilot.Question(problem=pilot.Partition(values=[1, 2]), field="left_value")) == ("无",)


def test_steps_lesson_projects_w2_structure_families():
    from app.services.teaching_runtime.lesson import event_visual, frame_exists, project_lesson

    def artifact(algorithm: str, parameters: dict, steps: list[dict]) -> dict:
        return {
            "artifact_id": f"a-{algorithm}", "type": "simulate_example", "status": "validated",
            "data": {"algorithm": algorithm, "parameters": parameters, "steps": steps},
        }

    cases = [
        ("binary_search", {"algorithm": "binary_search", "values": [1, 2, 3, 4, 5], "target": 4}),
        ("stack", {"algorithm": "stack", "stack_operations": ["push:A", "push:B", "pop"]}),
        ("queue", {"algorithm": "queue", "operations": [1, 2, None]}),
        ("circular_queue", {"algorithm": "circular_queue", "capacity": 3, "operations": [1, 2, None]}),
        ("linked_list", {"algorithm": "linked_list", "list_values": ["A", "B"]}),
        ("tree_inorder", {"algorithm": "tree_inorder", "root": "A",
                          "children": {"A": {"left": "B", "right": "C"}}}),
        ("heap_sort", {"algorithm": "heap_sort", "values": [3, 1, 2]}),
        ("avl_rotate", {"algorithm": "avl_rotate", "values": [30, 10, 20]}),
        ("sequential_list", {"algorithm": "sequential_list", "values": [20, 30, 40, 50],
                             "list_operations": ["insert:2:25", "delete:3"]}),
        ("complexity_growth", {"algorithm": "complexity_growth", "values": [8, 16, 32]}),
    ]
    for algorithm, parameters in cases:
        art = artifact(algorithm, parameters, [
            {"label": "比较", "text": "先看这一步"}, {"label": "继续", "text": "再看下一步"},
        ])
        shot = event_visual(art)
        assert shot is not None and shot["kind"] == "steps" and shot["algorithm"] == algorithm
        assert shot["frames"][0]["id"] == "s0"
        assert frame_exists(art, "s0")
        result = project_lesson({
            "response_text": "先看这一步。\n\n再看下一步。",
            "artifacts": [art],
        }, f"演示 {algorithm}")
        visual = result["render_hints"]["lesson"]["visuals"][0]
        assert visual["kind"] == "steps" and visual["algorithm"] == algorithm


def test_sequential_list_trace_moves_elements():
    from app.services.learning_algorithms.sequential import sequential_list_trace

    frames = sequential_list_trace([20, 30, 40, 50], ["insert:2:25", "delete:3", "get:1"])
    assert frames[1]["array"] == [20, 25, 30, 40, 50]
    assert frames[1]["moved"] == [1, 2, 3, 4]
    assert frames[2]["array"] == [20, 25, 40, 50]
    assert frames[3]["array"] == [20, 25, 40, 50]


def test_sequential_list_comparison_accepts_new_operations():
    from app.services.learning_interactive_examples import comparison

    base = {"algorithm": "sequential_list", "values": [20, 30, 40, 50],
            "list_operations": ["insert:2:25"]}
    result = comparison(base, {"list_operations": ["delete:1"]}, revision=2, base_turn_id="t1")
    assert result["after"]["algorithm"] == "sequential_list"
    assert result["changes"]["list_operations"]["after"] == ["delete:1"]
    assert result["first"] >= 1


def test_complexity_growth_reports_exact_counts_by_size():
    from app.services.learning_tool_service import ExampleInput, simulate_example

    data = simulate_example(ExampleInput.model_validate({
        "algorithm": "complexity_growth", "values": [8, 16], "mode": "demonstrate",
    }))
    first = data["steps"][0]
    assert first["n"] == 8
    rows = {row["name"]: row["count"] for row in first["counts"]}
    assert rows == {"log₂ n": 3.0, "n": 8, "n log₂ n": 24.0, "n²": 64}


def test_method_demo_complexity_projects_steps():
    from app.services.teaching_runtime.lesson import event_visual, project_lesson

    art = {
        "artifact_id": "a-comp", "type": "demonstrate_method", "status": "validated",
        "data": {"method": "traversal_space", "summary": "比较辅助空间。", "steps": [
            {"mode": "递归遍历", "space": "O(h)", "note": "递归栈最大深度等于树高"},
            {"mode": "BFS 遍历", "space": "O(n)", "note": "队列最坏保存一层顶点"},
        ]},
    }
    shot = event_visual(art)
    assert shot is not None and shot["kind"] == "steps" and shot["algorithm"] == "traversal_space"
    out = project_lesson({"response_text": "先比较递归与 BFS。\n\n再看 DFS。", "artifacts": [art]}, "复杂度对照")
    visual = out["render_hints"]["lesson"]["visuals"][0]
    assert visual["kind"] == "steps" and visual["algorithm"] == "traversal_space"


def test_kruskal_and_bst_traces_and_projection():
    from app.services.learning_algorithms.graph import kruskal_trace
    from app.services.learning_algorithms.tree import bst_trace
    from app.services.learning_interactive_examples import public_parameters
    from app.services.learning_tool_service import ExampleInput, simulate_example
    from app.services.teaching_runtime.lesson import event_visual

    edges = [["A", "B", 4], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]]
    kruskal = kruskal_trace(edges)
    assert kruskal["total"] == 9 and kruskal["connected"] is True
    assert kruskal["selected"] == [["B", "D", 2], ["C", "D", 3], ["A", "B", 4]]
    assert kruskal["steps"][-1]["rejected_edges"] == [["A", "C", 5]]

    bst = bst_trace([50, 20, 35, 70], target=35)
    assert bst["steps"][0]["text"].startswith("插入 50")
    assert any("命中 35" in step["text"] for step in bst["steps"])
    assert bst["diagram"]["root"] == "root" and len(bst["diagram"]["nodes"]) == 4

    for algorithm, args in (
        ("kruskal", {"algorithm": "kruskal", "weighted_edges": edges}),
        ("bst", {"algorithm": "bst", "values": [50, 20, 35, 70], "target": 35}),
    ):
        full = {**args, "mode": "demonstrate"}
        data = simulate_example(ExampleInput.model_validate(full))
        artifact = {
            "artifact_id": "a", "type": "simulate_example", "status": "validated",
            "data": {**data, "parameters": public_parameters(full)},
        }
        visual = event_visual(artifact)
        assert visual is not None and visual["kind"] == "steps", algorithm


def test_bubble_and_insertion_sort_steps():
    from app.services.learning_algorithms.sort import bubble_sort_steps, insertion_sort_steps

    bubble = bubble_sort_steps([3, 1, 2])
    assert bubble[-1]["values"] == [1, 2, 3]
    assert bubble[1]["moved"] == [2]
    insertion = insertion_sort_steps([3, 1, 2])
    assert insertion[-1]["values"] == [1, 2, 3]


def test_all_demo_examples_project_to_lesson_views():
    from app.services.learning_examples.catalog import all_examples
    from app.services.learning_interactive_examples import public_parameters
    from app.services.learning_tool_service import ExampleInput, simulate_example
    from app.services.teaching_runtime.lesson import event_visual

    kinds: dict[str, str] = {}
    for example in all_examples():
        if example.arguments.get("mode") != "demonstrate" or example.algorithm in kinds:
            continue
        data = simulate_example(ExampleInput.model_validate(dict(example.arguments)))
        artifact = {
            "artifact_id": f"cover-{example.algorithm}", "status": "validated",
            "type": "simulate_example",
            "data": {**data, "parameters": public_parameters(example.arguments)},
        }
        visual = event_visual(artifact)
        assert visual is not None, example.algorithm
        kinds[example.algorithm] = visual["kind"]
    assert kinds["quick_partition"] == "partition"
    assert kinds["bfs"] == "traversal" and kinds["dfs"] == "traversal"
    assert kinds["shortest_path"] == "path"
    for algorithm in ("heap_sort", "selection_sort", "shell_sort", "merge_sort_full", "radix_sort_full",
                      "prim", "topological", "critical_path", "kmp_next", "hash_trace", "huffman"):
        assert kinds[algorithm] == "steps", algorithm


def test_lesson_anchors_bind_text_blocks_to_visuals():
    from app.services.teaching_runtime.lesson import lesson_anchors

    lesson = {
        "version": 2,
        "blocks": [
            {"id": "p0", "kind": "text", "start": 0, "end": 5},
            {"id": "v1", "kind": "visual", "visual": 0},
            {"id": "p1", "kind": "text", "start": 5, "end": 10},
        ],
        "links": [{"block_id": "p0", "visual_id": "v1", "frame_id": "s0", "entities": ["e0"]}],
    }
    visuals = [{"artifact_id": "a1", "kind": "steps", "frames": [{"id": "s0"}]}]
    assert lesson_anchors(lesson, visuals) == [{
        "start": 0, "end": 5, "artifact_id": "a1", "frame_id": "s0", "entities": ["e0"],
    }]
    single = lesson_anchors(
        {"version": 1, "after": 4, "length": 8},
        [{"artifact_id": "a2", "kind": "steps", "frames": [{"id": "s0"}]}],
    )
    assert single == [{
        "start": 0, "end": 4, "artifact_id": "a2", "frame_id": "s0", "entities": [],
    }]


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


def test_partition_identity_for_all_schemes_and_duplicates():
    for scheme in ("pit", "swap", "lomuto"):
        trace = quick_partition_trace([4, 2, 4, 1, 5], pivot_index=0, scheme=scheme,
                                      detailed=True, track_ids=True)
        frames = [row for row in trace if "ids" in row and "low" in row]
        assert frames
        for row in frames:
            ids = [item for item in row["ids"] if item is not None]
            assert len(ids) == len(set(ids))
            assert all(row["array"][i] == [4, 2, 4, 1, 5][value]
                       for i, value in enumerate(row["ids"]) if value is not None)
        last = frames[-1]
        position = last["pivot_position"]
        assert last["ids"][position] == 0
        assert all([4, 2, 4, 1, 5][item] <= 4
                   for item in last["ids"][:position] if item is not None)
        assert all([4, 2, 4, 1, 5][item] >= 4
                   for item in last["ids"][position + 1:] if item is not None)


def test_quick_sort_trace_sorts_with_recursion_ranges():
    frames = quick_sort_trace([3, 1, 2, 5, 4, 3])
    assert frames[0]["label"] == "开始"
    assert frames[-1]["done"] == list(range(6))
    assert frames[-1]["array"] == [1, 2, 3, 3, 4, 5]
    for row in frames:
        ids = [item for item in row["slots"] if item is not None]
        assert len(ids) == len(set(ids))
        assert row["lo"] <= row["hi"]


def test_shortest_path_reports_ties_without_claiming_uniqueness():
    edges = [["A", "B", 6], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]]
    result = shortest_path_trace(edges, "A", target="D")
    assert result["distance"] == 8
    routes = {tuple(item["route"]) for item in result["ties"]["D"]}
    assert routes == {("A", "C", "D"), ("A", "B", "D")}
    assert result["ties"]["D"][0]["distance"] == 8


def test_spoken_weight_change_continues_the_last_edge_revision():
    from app.services.learning_interactive_examples import spoken_change

    base = {"algorithm": "shortest_path", "start": "A", "target_vertex": "D",
            "weighted_edges": [["A", "B", 10], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]]}
    last = {"weighted_edges": {
        "before": [["A", "B", 4], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
        "after": [["A", "B", 10], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
    }}
    assert spoken_change("那改成 6 呢", base, comparison_only=False, last_changes=last) == {
        "weighted_edges": [["A", "B", 6], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
    }
    assert spoken_change("把 A 到 B 的权重改成 8", base, comparison_only=False) == {
        "weighted_edges": [["A", "B", 8], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
    }
    from app.services.learning_interactive_examples import comparison
    with pytest.raises(ValueError, match="一次只能修改一条边"):
        comparison(base, {"weighted_edges": [
            ["A", "B", 8], ["B", "D", 9], ["A", "C", 5], ["C", "D", 3],
        ]})


def _artifact(algorithm: str, **params):
    data = simulate_example(ExampleInput(algorithm=algorithm, **params))
    return {"artifact_id": "source-1", "status": "validated", "type": "simulate_example",
            "version": "1.0.0", "source_refs": [], "dependency_refs": [],
            "data": {**data, "parameters": {"algorithm": algorithm, **params}}}


def test_path_lesson_visual_and_frame_validation():
    artifact = _artifact("shortest_path", start="A", target_vertex="D", path_method="dijkstra",
                         weighted_edges=[["A", "B", 6], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]])
    result = project_lesson({"response_text": "从 A 出发计算最短路径。", "artifacts": [artifact]}, "")
    scene = result["render_hints"]["lesson"]["visuals"][0]
    assert scene["kind"] == "path" and scene["target"] == "D" and scene["distance"] == 8
    assert scene["ties"]["D"]
    assert scene["frames"][0]["id"] == "p0"
    assert frame_exists(artifact, "p0") and not frame_exists(artifact, "missing")
    assert entity_exists(artifact, ["A"]) and entity_exists(artifact, ["D"])
    assert not entity_exists(artifact, ["missing"])


def test_multi_paragraph_anchors_emit_contiguous_blocks():
    one = _artifact("quick_partition", values=[6, 3, 8, 2, 7, 1], pivot_index=0)
    two = _artifact("bfs", start="K", edges=[["K", "L"], ["K", "N"], ["L", "M"]])
    text = "先取出枢轴 6。\n\n把 1 填入左边，8 填入右边。\n\n然后从 K 访问 L。"
    result = project_lesson({"response_text": text, "artifacts": [one, two]}, "")
    lesson = result["render_hints"]["lesson"]
    assert lesson["version"] == 2 and lesson["blocks"]
    assert "".join(text[block["start"]:block["end"]]
                   for block in lesson["blocks"] if block["kind"] == "text") == text
    visual_blocks = [block for block in lesson["blocks"] if block["kind"] == "visual"]
    assert len(visual_blocks) == 2
    assert lesson["links"]


def test_visual_focus_node_skips_search_and_keeps_verified_reference():
    result = project_lesson(
        {"response_text": "这个节点与相邻知识点有关。", "artifacts": []},
        "解释这个节点",
        {"node_id": "n-1", "graph_name": "course-graph", "node_name": "Dijkstra"},
    )
    visual = result["render_hints"]["lesson"]["visuals"][0]
    assert visual["kind"] == "knowledge"
    assert (visual["node_id"], visual["graph_name"], visual["node_name"]) == (
        "n-1", "course-graph", "Dijkstra",
    )


def test_unsafe_markdown_fence_does_not_get_an_anchor():
    artifact = _artifact("quick_partition", values=[6, 3, 8, 2, 7, 1], pivot_index=0)
    text = "先看伪代码：\n```\nwhile low < high:\n```\n\n再取出枢轴 6。"
    result = project_lesson({"response_text": text, "artifacts": [artifact]}, "")
    lesson = result["render_hints"]["lesson"]
    assert lesson["version"] == 1
    assert lesson["after"] == len(text)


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


def test_steps_projection_attaches_reviewed_code_and_line():
    artifact = _artifact("binary_search", values=[1, 3, 5, 7, 9], target=7)
    result = project_lesson(
        {"response_text": "第 1 步比较中点 5。\n\n第 2 步继续比较 7。", "artifacts": [artifact]},
        "折半查找",
    )
    scene = result["render_hints"]["lesson"]["visuals"][0]
    assert scene["kind"] == "steps" and scene["code"]["template"] == "binary_search"
    assert any(isinstance(frame.get("line"), int) for frame in scene["frames"])


def test_frame_checkpoint_selects_requested_decision_node():
    from app.services.teaching_runtime import frame_checkpoint

    assert frame_checkpoint.field_for("快排划分后最终数组是什么，让我猜一次") == "partition"
    assert frame_checkpoint.field_for("枢轴最后归位下标，让我猜") == "pivot_index"
    assert frame_checkpoint.field_for("让我猜一次") == "left_value"

    args = {"values": [6, 3, 8, 2, 7, 1], "pivot_index": 0, "partition_scheme": "pit"}
    checkpoint, data = frame_checkpoint.build_checkpoint(args, field="pivot_index")
    assert checkpoint["field"] == "pivot_index" and checkpoint["expected"] == ["3"]
    assert "枢轴归位" in checkpoint["prompt"]
    graded = frame_checkpoint.grade_checkpoint(checkpoint, "3")
    assert graded is not None and graded["correct"] is True and graded["data"]["steps"]

    partition, _ = frame_checkpoint.build_checkpoint(args, field="partition")
    assert partition["expected"] == ["1", "3", "2", "6", "7", "8"]
    assert frame_checkpoint.grade_checkpoint(partition, "1,3,2,6,7,8")["correct"] is True


def test_projection_rejects_long_text_too_many_views_and_oversized_steps():
    from app.services.teaching_runtime.lesson import event_visual, project_lesson

    artifact = _artifact("quick_partition", values=[6, 3, 8, 2, 7, 1], pivot_index=0)
    long = "长" * 8001
    assert "render_hints" not in project_lesson({"response_text": long, "artifacts": [artifact]}, "")
    many = [{**artifact, "artifact_id": f"p{i}"} for i in range(5)]
    assert "render_hints" not in project_lesson({"response_text": "一段回答。", "artifacts": many}, "")

    steps = {
        "artifact_id": "big", "status": "validated", "type": "simulate_example",
        "data": {"algorithm": "bubble_sort", "parameters": {"algorithm": "bubble_sort", "values": [3, 1, 2]},
                 "steps": [{"text": f"第 {index} 步", "values": [3, 1, 2]} for index in range(121)]},
    }
    assert event_visual(steps) is None
    assert "render_hints" not in project_lesson({"response_text": "一段回答。", "artifacts": [steps]}, "")


def test_shared_visuals_stay_within_frame_and_payload_budget():
    for sample in samples().values():
        lesson = (sample.get("result") or {}).get("render_hints", {}).get("lesson")
        if not lesson:
            continue
        for visual in lesson.get("visuals") or []:
            assert len(visual.get("frames") or []) <= 120
            assert len(json.dumps(visual, ensure_ascii=False).encode("utf-8")) <= 96 * 1024


def test_steps_comparison_keeps_public_parameters():
    from app.services.learning_interactive_examples import comparison, public_parameters
    from app.services.teaching_runtime.lesson import event_visual

    base = {"algorithm": "binary_search", "values": [1, 3, 5, 7, 9], "target": 7}
    compared = comparison(base, {"target": 3}, revision=2, base_turn_id="t1")
    artifact = {
        "artifact_id": "cmp", "type": "example_comparison", "status": "validated",
        "data": {**compared, "parameters": public_parameters({**base, "target": 3})},
    }
    visual = event_visual(artifact)
    assert visual is not None and visual["kind"] == "steps"
    assert visual["parameters"]["values"] == [1, 3, 5, 7, 9]
    assert visual["parameters"]["target"] == 3
