"""验证 MCP 学习工具能被发现、正确演算，以及自测提交前不回传答案。"""
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock
from app.core.database import get_db

from app.core.deps import get_current_user
from app.main import app


def test_learning_mcp_workflow(monkeypatch):
    from unittest.mock import AsyncMock
    monkeypatch.setattr("app.services.learning_tool_registry.guard_independent", AsyncMock())

    url = "/api/learning/mcp"
    client = TestClient(app)
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"}

    def rpc(method, params=None, *, origin=None):
        return client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                           headers={**headers, **({"Origin": origin} if origin else {})})

    assert rpc("tools/list").status_code in (401, 403)
    app.dependency_overrides[get_current_user] = lambda: {"id": 1, "user_type": "student"}
    db = AsyncMock()
    db.scalar.return_value = None
    app.dependency_overrides[get_db] = lambda: db
    try:
        assert rpc("tools/list", origin="https://untrusted.example").status_code == 403
        result = rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0.1"}}).json()
        assert result["result"]["protocolVersion"] == "2025-11-25"
        assert client.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                           headers=headers).status_code == 202
        assert client.get(url).status_code == 405
        assert {item["name"] for item in rpc("tools/list").json()["result"]["tools"]} == {
            "find_reference", "find_exercise", "simulate_example",
            "read_learning_evidence", "read_learning_memory", "list_resumable_runs",
            "resolve_learning_target", "trace_prerequisite_gap",
        }
        for name in ("read_learning_evidence", "list_resumable_runs"):
            result = rpc("tools/call", {"name": name, "arguments": {
                "course_id": 1, "section_uid": "section-1", "student_id": 2,
            }}).json()
            assert result["result"]["isError"]

        def call(name, **arguments):
            return rpc("tools/call", {"name": name, "arguments": arguments}).json()["result"]

        def read(name, **arguments):
            return call(name, **arguments)["structuredContent"]

        refs = read("find_reference", query="我基础不好，为什么哈夫曼要先合并最小的两个权值？")
        assert [entry["url"].split("/")[-1] for entry in refs["sources"]] == ["HuffProof.html", "Huffman.html"]
        assert read("find_reference", query="怎么学ＢＦＳ？")["sources"][0]["url"].endswith("/GraphTraversal.html")
        assert read("find_reference", query="图里一层一层往外走，应该怎么排队？")["sources"][0]["url"].endswith("/GraphTraversal.html")
        uncertain = read("find_reference", query="图里怎么走？")
        assert uncertain["sources"] == [] and uncertain["clarification"].endswith("？")
        assert read("find_reference", query="TCP 拥塞控制") == {"sources": []}

        exercises = read("find_exercise", section_code="6.3", method="bfs")["exercises"]
        exercise = next(item for item in exercises if item["id"] == "opendsa.bfs-trace.v1")
        assert exercise["id"] == "opendsa.bfs-trace.v1"
        assert exercise["license"] == "MIT" and exercise["catalog_url"].endswith("/13485")
        assert "graph" not in exercise and "answer" not in exercise
        assert all(item["method"] != "dfs" for item in read("find_exercise", section_code="6.3", method="dfs")["exercises"])
        assert all(item["method"] != "bfs" for item in read("find_exercise", section_code="6.5", method="bfs")["exercises"])
        methods = [row["method"] for row in read("find_exercise", section_code="5.3")["exercises"]]
        assert methods[:3] == ["preorder", "inorder", "postorder"]
        assert read("find_exercise", section_code="3.3")["exercises"][0]["license"] == "MIT"
        assert call("find_exercise", section_code="6.3", student_id=1)["isError"]

        demo = read("simulate_example", algorithm="huffman", weights=[2, 2, 4])
        assert demo["steps"][1]["queue"] == ["C（4）", "AB（4）"]
        assert demo["steps"][-1]["codes"] == {"A": "10", "B": "11", "C": "0"}
        practice = {"algorithm": "huffman", "mode": "practice", "weights": [2, 3, 7, 9]}
        item = read("simulate_example", **practice)
        assert set(item) == {"algorithm", "description", "question"}
        wrong = read("simulate_example", **practice, prediction="0")
        assert wrong["feedback"] == {"correct": False, "expected": "100"}
        assert wrong["steps"][-1]["codes"]["A"] == wrong["feedback"]["expected"]
        assert read("simulate_example", **practice, prediction="１００")["feedback"]["correct"]

        cycle = [("A", "C"), ("A", "B"), ("C", "B"), ("C", "D"), ("E", "F")]
        db.scalar.return_value = "open-independent-attempt"
        assert rpc("tools/call", {"name": "simulate_example",
                                "arguments": {"algorithm": "bfs", "edges": cycle, "start": "A"}}).status_code == 409
        db.scalar.return_value = None
        demo = read("simulate_example", algorithm="bfs", edges=cycle, start="A")
        assert demo["steps"][1]["queue"] == ["B", "C"]
        assert [step.get("active") for step in demo["steps"] if "active" in step] == list("ABCD")
        assert "E、F 无法从 A 到达" in demo["steps"][-1]["text"]
        assert read("simulate_example", algorithm="bfs", edges=cycle, start="A", mode="practice",
                    prediction="a → b, c、d")["feedback"]["correct"]
        diamond = {"algorithm": "bfs", "start": "A", "edges": [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")]}
        normal = read("simulate_example", **diamond)["steps"]
        late = read("simulate_example", **diamond, comparison="late_marking")["steps"]
        assert all(step["queue"].count("D") <= 1 for step in normal)
        assert any(step["queue"] == ["D", "D"] for step in late)
        assert late[-1]["order"] == normal[-1]["order"] == list("ABCD")
        practice = {**diamond, "mode": "practice", "challenge": "next_vertex"}
        item = read("simulate_example", **practice)
        assert "A、B 已依次出队" in item["question"] and "steps" not in item and "feedback" not in item
        assert read("simulate_example", **practice, prediction="Ｄ")["feedback"] == {"correct": False, "expected": "C"}
        assert read("simulate_example", **practice, prediction="C")["feedback"]["correct"]
        queue = {**diamond, "mode": "practice", "challenge": "queue_state"}
        discovery = {**diamond, "mode": "practice", "challenge": "discovery"}
        assert "队首到队尾" in read("simulate_example", **queue)["question"]
        assert "再次入队吗" in read("simulate_example", **discovery)["question"]
        assert all("steps" not in read("simulate_example", **item) for item in (queue, discovery))
        assert read("simulate_example", **queue, prediction="C → D")["feedback"]["correct"]
        assert read("simulate_example", **discovery, prediction="否")["feedback"]["correct"]
        assert call("simulate_example", **practice, comparison="late_marking")["isError"]
        assert call("simulate_example", algorithm="huffman", weights=[1, "2", 3])["isError"]
        assert call("simulate_example", algorithm="bfs", edges=[("A", "A")], start="A")["isError"]
        ring = dict(algorithm="circular_queue", capacity=3, operations=[None, 1, 2, 3, 8, None, 4])
        steps = read("simulate_example", **ring)["steps"]
        assert steps[0]["count"] == 0 and steps[4]["count"] == 3
        assert steps[-1]["slots"] == [4, 2, 3]
        assert set(read("simulate_example", **ring, mode="practice")) == {"algorithm", "description", "question"}
        assert read("simulate_example", **ring, mode="practice", prediction="１，１，３")["feedback"]["correct"]
        assert call("simulate_example", **{**ring, "capacity": 0})["isError"]
        stack = read("simulate_example", algorithm="stack",
                     stack_operations=["push:A", "push:B", "push:C", "pop", "pop"])
        assert stack["steps"][-1]["popped"] == "B"
        assert stack["steps"][-1]["stack"] == ["A"]
        partition = read("simulate_example", algorithm="quick_partition",
                         values=[5, 3, 8, 4, 2], pivot_index=0)
        assert partition["steps"][-1]["array"] == [2, 3, 4, 5, 8]
        assert partition["steps"][-1]["pivot_position"] == 3
        assert read("simulate_example", algorithm="stack", stack_operations=["pop", "pop"])["steps"][-1]["stack"] == []
        assert call("simulate_example", algorithm="quick_partition", values=[1])["isError"]
        binary = read("simulate_example", algorithm="binary_search",
                      values=[1, 3, 5, 7, 9, 11], target=7)
        assert [(step["mid"], step["value"]) for step in binary["steps"]] == [(2, 5), (4, 9), (3, 7)]
        traversal = read("simulate_example", algorithm="tree_traversal", root="A",
                         children={"A": {"left": "B", "right": "C"},
                                   "B": {"left": "D", "right": None}})
        assert traversal["preorder"] == ["A", "B", "D", "C"]
        assert traversal["inorder"] == ["D", "B", "A", "C"]
        assert traversal["first_difference"] == {"index": 0, "preorder": "A", "inorder": "D"}
        shortest = read("simulate_example", algorithm="shortest_path", start="A",
                        weighted_edges=[["A", "B", 2], ["A", "C", 5], ["B", "C", 1],
                                        ["B", "D", 4], ["C", "D", 1]], target_vertex="D")
        assert shortest["distance"] == 4 and shortest["routes"]["D"] == ["A", "B", "C", "D"]
        huffman = read("simulate_example", algorithm="huffman", weights=[1, 2, 3, 4, 5])
        assert huffman["wpl"] == 33
        assert call("simulate_example", algorithm="binary_search", values=[3, 1], target=1)["isError"]
        assert call("simulate_example", algorithm="shortest_path", start="A",
                    weighted_edges=[["A", "B", 1]], target_vertex="C")["isError"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
