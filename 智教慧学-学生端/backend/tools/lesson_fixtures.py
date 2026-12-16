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


def case(message, reply, **params):
    data = simulate_example(ExampleInput(**params)) if params else None
    artifacts = [{
        "artifact_id": "source-1", "status": "validated", "type": "simulate_example",
        "version": "1.0.0", "source_refs": [], "dependency_refs": [],
        "data": {**data, "parameters": params},
    }] if data else []
    result = project_lesson({"response_text": reply, "artifacts": artifacts}, message)
    return {"message": message, "result": result}


def method_case(message, text, method):
    from app.services.learning_method_visuals import build_visualization

    data = build_visualization(method)
    artifacts = [{
        "artifact_id": "method-1", "status": "validated", "type": "demonstrate_method",
        "version": "1.0.0", "source_refs": [], "dependency_refs": [], "data": data,
    }]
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
        "path_visual": case(
            "用 Dijkstra 求 A 到 D 的最短路径", "从 A 出发。\n\n先确定距离更小的 C，再比较经过 B 的另一条路径。",
            algorithm="shortest_path", start="A", target_vertex="D", path_method="dijkstra",
            weighted_edges=[["A", "B", 6], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
        ),
        "quicksort": case(
            "对 [3,1,2,5,4,3] 做完整快速排序", "先取首元素为枢轴。\n\n枢轴归位后，左右区间分别递归。",
            algorithm="quick_sort", values=[3, 1, 2, 5, 4, 3],
        ),
        "path_changed": case(
            "把 A 到 B 的边权改成 10，再求 A 到 D 的最短路径",
            "改权后 A→B→D 为 12。\n\nA→C→D 更短，距离 8。",
            algorithm="shortest_path", start="A", target_vertex="D", path_method="dijkstra",
            weighted_edges=[["A", "B", 10], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
        ),
        "quicksort_changed": case(
            "对 [5,3,8,4,2] 做完整快速排序", "首元素 5 为枢轴。\n\n递归区间继续划分，直到全部就位。",
            algorithm="quick_sort", values=[5, 3, 8, 4, 2],
        ),
        "sequential": case(
            "演示顺序表插入删除", "先在第 2 位插入 25。\n\n再删除第 3 位元素 30。",
            algorithm="sequential_list", values=[20, 30, 40, 50],
            list_operations=["insert:2:25", "delete:3"],
        ),
        "sequential_changed": case(
            "在第 1 位插入 99 的顺序表", "在第 1 位插入 99。\n\n后续元素后移一格。",
            algorithm="sequential_list", values=[20, 30, 40, 50],
            list_operations=["insert:2:25", "delete:3", "insert:1:99"],
        ),
        "complexity": case(
            "比较 O(log n)、O(n)、O(n log n)、O(n²) 的增长", "比较四种增长阶。\n\nlog 以 2 为底，数值是量级估算。",
            algorithm="complexity_growth", values=[8, 16],
        ),
        "bubble": case(
            "对 [3, 1, 2] 做冒泡排序", "第一趟把最大的元素下沉到末尾。\n\n第二趟确认剩余部分已经有序。",
            algorithm="bubble_sort", values=[3, 1, 2],
        ),
        "method_space": method_case(
            "比较递归、BFS、DFS 的辅助空间", "先比较递归与 BFS。\n\n再看 DFS。", "traversal_space",
        ),
        "kruskal": case(
            "用 Kruskal 求最小生成树", "按权值从小到大检查边。\n\n会成环的边跳过。",
            algorithm="kruskal", weighted_edges=[["A", "B", 4], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3]],
        ),
        "bst": case(
            "按顺序插入二叉排序树并查找", "先插入根结点 50。\n\n再查找 35。",
            algorithm="bst", values=[50, 20, 35, 70], target=35,
        ),
        "search": case(
            "在有序数组 [1,3,5,7,9] 中折半查找 7",
            "第 1 步比较中点 5。\n\n第 2 步确认区间 [3,4]，继续比较 7。",
            algorithm="binary_search", values=[1, 3, 5, 7, 9], target=7,
        ),
        "stack": case(
            "演示栈的入栈和出栈", "先把 A 入栈。\n\n再把 B 入栈，最后出栈 B。",
            algorithm="stack", stack_operations=["push:A", "push:B", "pop"],
        ),
        "tree": case(
            "中序遍历这棵二叉树", "先访问左子树 B。\n\n再访问根 A，最后访问右子树 C。",
            algorithm="tree_inorder", root="A", children={"A": {"left": "B", "right": "C"}},
        ),
        "kmp": case(
            "演示 KMP 匹配主串 ababcabc 和模式串 abc",
            "从主串位置 0 与模式串位置 0 比较。\n\n失配时按 next 数组回退。",
            algorithm="kmp_next", text="ababcabc", pattern="abc",
        ),
        "search_changed": case(
            "在有序数组 [1,3,5,7,9] 中折半查找 3",
            "第 1 步比较中点 5。\n\n第 2 步比较 3，查找成功。",
            algorithm="binary_search", values=[1, 3, 5, 7, 9], target=3,
        ),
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
                            "quick_partition": "pit/swap/lomuto",
                            "quick_sort": "首元素枢轴",
                            "shortest_path": "dijkstra"}.get(key)})
    return rows


if __name__ == "__main__":
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, data in [("samples", samples()), ("catalog", catalog())]:
        (TARGET / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, len(data))
