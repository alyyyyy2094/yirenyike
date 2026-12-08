"""离线复算试点的算法判定、选题对照及热启动开销。"""
from __future__ import annotations

from collections import deque
from itertools import combinations, product
import json
from math import ceil
from random import Random
from time import perf_counter

from app.services.teaching_runtime.p4 import pilot


def check_bfs() -> dict:
    graphs = checkpoints = 0
    for size in (4, 5):
        nodes = "ABCDE"[:size]
        edges = list(combinations(nodes, 2))
        for count in range(size - 1, len(edges) + 1):
            for chosen in combinations(edges, count):
                neighbors = {node: [] for node in nodes}
                for left, right in chosen:
                    neighbors[left].append(right)
                    neighbors[right].append(left)
                queue = deque([nodes[0]])
                reached = {nodes[0]}
                while queue:
                    vertex = queue.popleft()
                    for node in neighbors[vertex]:
                        if node not in reached:
                            reached.add(node)
                            queue.append(node)
                if len(reached) != size:
                    continue
                for reverse in (False, True):
                    order = {node: sorted(items, reverse=reverse) for node, items in neighbors.items()}
                    graph = pilot.Graph(edges=list(chosen), start=nodes[0], neighbor_order=order)
                    pending, found = [nodes[0]], {nodes[0]}
                    while pending:
                        vertex, *pending = pending
                        appended = [node for node in order[vertex] if node not in found]
                        found.update(appended)
                        pending.extend(appended)
                        for field, value in (("queue", pending), ("added", appended)):
                            question = pilot.Question(problem=graph, field=field, vertex=vertex)
                            assert pilot.expected(question) == tuple(value), question
                            checkpoints += 1
                    graphs += 1
    return {"graph_and_order_cases": graphs, "verified_checkpoints": checkpoints}


def check_quick_partition() -> dict:
    arrays = checkpoints = 0
    for length in range(2, 7):
        for sequence in product((-1, 0, 1), repeat=length):
            for index, pivot in enumerate(sequence):
                problem = pilot.Partition(values=list(sequence), pivot_index=index)
                # 换枢轴后枚举首个小于它的位置，并按划分不变量核对终态。
                initial = list(sequence)
                initial[0], initial[index] = initial[index], initial[0]
                right = next((pos for pos in range(length - 1, 0, -1) if initial[pos] < pivot), 0)
                for field, value in (("high_stop", right), ("high_value", initial[right] if right else "无"),
                                     ("left_fill", initial[right] if right else pivot)):
                    question = pilot.Question(problem=problem, field=field)
                    assert pilot.expected(question) == (str(value),), question
                    checkpoints += 1
                partition = pilot.Question(problem=problem, field="partition")
                final = tuple(map(int, pilot.expected(partition)))
                position = int(pilot.expected(pilot.Question(problem=problem, field="pivot_index"))[0])
                assert sorted(final) == sorted(sequence) and final[position] == pivot, partition
                assert all(item <= pivot for item in final[:position]), partition
                assert all(item >= pivot for item in final[position + 1:]), partition
                if not right:
                    assert position == 0, partition
                checkpoints += 2
                arrays += 1
    return {"array_and_pivot_cases": arrays, "verified_checkpoints": checkpoints}


def check_choice(method: pilot.Method, focuses: tuple[str, ...]) -> dict:
    random = Random(20261127)
    shapes = sorted({item.shape for item in pilot.catalog(method)})
    stats = {"catalog_shapes": len(shapes), "scenarios": 0, "available": 0, "changed": 0,
             "better_distinction": 0, "shorter_equal_distinction": 0, "simulated_steps_saved": 0}
    timings = []
    for focus in focuses:
        pilot.choose_question(method, focus, "probe", set(), "shadow")
        for index in range(200):
            seen = set(random.sample(shapes, index % len(shapes)))
            fixed, _ = pilot.choose_question(method, focus, "probe", seen, "fixed")
            started = perf_counter()
            shadow, opportunity = pilot.choose_question(method, focus, "probe", seen, "shadow")
            timings.append((perf_counter() - started) * 1000)
            active, _ = pilot.choose_question(method, focus, "probe", seen, "active")
            stats["scenarios"] += 1
            assert fixed == shadow and opportunity == (active != fixed)
            if fixed is None:
                continue
            stats["available"] += 1
            assert active.problem.shape not in seen and fixed.problem.shape not in seen
            if not opportunity:
                continue
            stats["changed"] += 1
            rows = {row[0].model_dump_json(): row[2:] for row in pilot.candidates(method, focus, "probe", seen)}
            fixed_score, fixed_steps = rows[fixed.model_dump_json()]
            active_score, active_steps = rows[active.model_dump_json()]
            if active_score > fixed_score:
                stats["better_distinction"] += 1
            else:
                assert active_score == fixed_score and active_steps < fixed_steps
                stats["shorter_equal_distinction"] += 1
                stats["simulated_steps_saved"] += fixed_steps - active_steps
    stats["warm_selection_p95_ms"] = round(sorted(timings)[ceil(len(timings) * .95) - 1], 3)
    return stats


def main() -> None:
    report = {
        "bfs": {**check_bfs(), **check_choice("bfs", ("fifo", "discovery", "orientation"))},
        "quick_partition": {**check_quick_partition(), **check_choice("quick_partition", ("scan", "hole", "pivot"))},
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
