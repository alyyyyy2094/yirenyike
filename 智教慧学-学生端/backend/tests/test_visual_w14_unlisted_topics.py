"""仅替换规格数据与题面，用手算终态检验既有五类模板能否复用。"""
from copy import deepcopy

import pytest

from tools import visual_w14_extension as ext


def action(name, **args):
    return {"action": name, "args": args}


GRAPH = {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": ["A"]}
CASES = [
    ("circular_queue", "ring_full", "容量四的环形队列从 7、8 开始，依次入队 9、10，检查满队尾指针。",
     {"capacity": 4}, {"items": [7, 8], "initial_items": [7, 8], "slots": [7, 8, None, None]},
     [action("push_rear", value=9), action("push_rear", value=10)],
     {"items": [7, 8, 9, 10], "head": 0, "tail": 0, "count": 4, "wrap_count": 1}),
    ("shared_stack", "stack_meet", "容量三的共享栈两端已有 A 和 B，右栈压入 X 后左栈弹出。",
     {"capacity": 3}, {"slots": ["A", None, "B"], "initial_slots": ["A", None, "B"], "top_b": 2},
     [action("push_b", value="X"), action("pop_a")],
     {"slots": [None, "X", "B"], "stack_a": [], "stack_b": ["B", "X"], "count": 2}),
    ("sorting_stability", "selection_four", "选择排序处理带标签的 3、3、1、4，追踪相等记录的位置。",
     {}, {"keys": [3, 3, 1, 4], "initial_keys": [3, 3, 1, 4], "size": 4,
          "labels": list("abcd"), "initial_labels": list("abcd")},
     [action("advance") for _ in range(6)],
     {"keys": [1, 3, 3, 4], "labels": list("cbad"), "compare_count": 6, "done": True}),
    ("hash_table_tombstone", "probe_wrap", "容量三的空表按模线性探测，插入 2 和 5 后查找 5。",
     {"capacity": 3}, {"capacity": 3, "states": ["empty"] * 3, "initial_states": ["empty"] * 3,
                      **{k: [None] * 3 for k in ("keys", "values", "initial_keys", "initial_values")}},
     [action("insert", key=2, value="x"), action("insert", key=5, value="y"), action("find", key=5)],
     {"keys": [5, None, 2], "probes": [2, 0], "last_result": "y", "probe_count": 5}),
    ("graph_bfs", "directed_join", "从 A 广度优先遍历有向图，A 指向 B、C，二者都指向 D，D 指回 A。",
     {"directed": True}, {"directed": True, "adjacency": GRAPH, "initial_adjacency": GRAPH},
     [action("advance") for _ in range(4)],
     {"visited": list("ABCD"), "frontier": [], "step_count": 4, "done": True}),
]


@pytest.mark.parametrize("base,name,prompt,semantics,initial,actions,expected", CASES,
                         ids=[row[1] for row in CASES])
def test_unlisted_topic(base, name, prompt, semantics, initial, actions, expected):
    frozen, extra, _ = ext._load_topics()
    assert name not in frozen and name not in extra
    topic = deepcopy(extra[base])
    spec = topic["spec"]
    spec["semantics"].update(semantics)
    spec["initial_state"].update(deepcopy(initial))
    spec["topic"] = topic["topic"] = name
    spec["source"]["references"] = [prompt]
    spec["acceptance"][0].update(id=name, check=prompt, observables=list(expected))
    topic.update(id=name, prompt=prompt, data_seed=name, acceptance_ids=[name],
                 independent_method="按题面手算终态", error_prohibitions=["不得更改题设初态与操作次序"],
                 preflight_actions=actions, metamorphic_cases=[],
                 semantic_cases=[dict(name=name, actions=actions, expected=expected, violations=[])])
    ext.topics._validate_topic_shape(topic)
    summary = ext._topic_summary(topic, "synthetic", 950000)
    assert summary["ok"] and summary["passed"] == summary["total"] == 7, summary
    wrong = deepcopy(topic)
    # 只调换前两项，保留列表长度、元素集合和字段类型。
    values = wrong["semantic_cases"][0]["expected"][next(iter(expected))]
    values[0], values[1] = values[1], values[0]
    assert not ext._validate_topic_semantics(wrong, ext._contract_for(wrong))
