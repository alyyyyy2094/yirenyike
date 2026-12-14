"""再生前后端共用的合成教学样本及方法台账。仅手动调用时写文件。"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.learning_examples.catalog import all_examples
from app.services.learning_methods.registry import METHOD_NAMES
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.teaching_runtime.lesson import project_lesson

TARGET = ROOT / "tests/fixtures/teaching_visuals/v1"


def case(message, text, **params):
    data = simulate_example(ExampleInput(**params)) if params else None
    artifacts = [{
        "artifact_id": "source-1", "status": "validated", "type": "simulate_example",
        "version": "1.0.0", "source_refs": [], "dependency_refs": [],
        "data": {**data, "parameters": params},
    }] if data else []
    result = project_lesson({"response_text": text, "artifacts": artifacts}, message)
    return {"message": message, "result": result}


def samples():
    return {
        "partition": case("对 [6,3,8,2,7,1] 做一趟挖坑法划分", "先取出枢轴 6。\n\n依次填坑，最终枢轴下标为 3。",
                          algorithm="quick_partition", values=[6, 3, 8, 2, 7, 1]),
        "duplicates": case("对 [4,2,4,1,5] 做一趟划分", "两个 4 的身份不同。",
                           algorithm="quick_partition", values=[4, 2, 4, 1, 5]),
        "traversal": case("对比 BFS 和 DFS，起点 K，边 KL、KN、LM。", "从 K 开始。\n\n注意第三次访问的差异。",
                          algorithm="bfs", start="K", edges=[["K", "L"], ["K", "N"], ["L", "M"]]),
        "knowledge": case("Dijkstra 和哪些知识有关？", "可以沿课程关系查看。\n\n关联不一定表示先修。"),
        "legacy": case("简述队列", "先进先出。"),
        "path": {"edges": [["A", "B", 4], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
                 "weights": [4, 10, 6], "expected": [6, 8, 8]},
    }


def catalog():
    examples = all_examples()
    registered = set(ExampleInput.model_json_schema()["properties"]["algorithm"]["enum"])
    rows = []
    for key in sorted(registered | set(METHOD_NAMES) | {x.algorithm for x in examples}
                      | {key for x in examples for key in x.methods}):
        items = [x for x in examples if key == x.algorithm or key in x.methods]
        rows.append({"id": key, "method": METHOD_NAMES.get(key), "executor": key in registered,
                     "inputs": sorted({x.input_kind for x in items}), "examples": [x.id for x in items],
                     "m1": {"bfs": "无向自然序", "dfs": "无向自然序",
                            "quick_partition": "pit"}.get(key)})
    return rows


if __name__ == "__main__":
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, data in [("samples", samples()), ("catalog", catalog())]:
        (TARGET / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, len(data))
