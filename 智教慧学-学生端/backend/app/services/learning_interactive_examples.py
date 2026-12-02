"""复用确定性演算，从同一算例派生和对照版本。"""
import hashlib
import json
import re
from functools import lru_cache
from itertools import zip_longest

from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_exercise_features import queue_boundaries, queue_misconception_state
from app.services.learning_tool_service import ExampleInput, simulate_example


def public_parameters(arguments: dict) -> dict:
    omitted = {"mode", "prediction", "challenge", "comparison"}
    return {key: value for key, value in arguments.items() if key not in omitted and value is not None}


def spoken_change(message: str, base: dict) -> dict:
    """只有明确的改动和对照请求才进入版本比较。"""
    if not re.search(r"对比|对照|比较|变化|会怎样|会怎么样", message):
        return {}
    algorithm = base.get("algorithm")
    if algorithm in {"circular_queue", "queue"} and (
            match := re.search(r"容量\s*(?:从\s*\d+\s*)?(?:改成|改为|换成|换为)\s*(\d+)", message)):
        return {"capacity": int(match[1])}
    if algorithm in {"bfs", "dfs", "shortest_path", "prim", "topological", "critical_path"} and (
            match := re.search(r"(?:把)?起点\s*(?:改成|改为|换成|换为)\s*([A-Z\u3400-\u9fff])", message, re.I)):
        return {"start": match[1].upper()}
    if algorithm == "bfs":
        edges = [tuple(edge) for edge in base.get("edges", [])]
        if match := re.search(r"(添加|增加|删掉|删除|去掉)(?:一条)?(?:边)?\s*([A-Z\u3400-\u9fff])\s*(?:->|→|到|与|[-－])\s*([A-Z\u3400-\u9fff])", message, re.I):
            edge = (match[2].upper(), match[3].upper())
            removed = [edge, edge[::-1]]
            if match[1] in ("添加", "增加") and not any(pair in edges for pair in removed):
                return {"edges": edges + [edge]}
            return {"edges": [pair for pair in edges if pair not in removed]} if match[1] not in ("添加", "增加") else {}
        if match := re.search(r"([A-Z\u3400-\u9fff])\s*(?:的)?邻接顺序\s*(?:改为|改成|换为)\s*([A-Z\s,，、]+)", message, re.I):
            order = [part.upper() for part in re.split(r"[\s,，、]+", match[2].strip()) if part]
            return {"neighbor_order": {**(base.get("neighbor_order") or {}), match[1].upper(): order}}
    return {}


def spoken_practice(message: str) -> str:
    if not re.search(r"同一(?:个)?(?:算例|例子)|(?:这|刚才那)(?:个算例|张图|条队列|道例题)", message):
        return ""
    for form, pattern in (("operation", r"提交一步|下一步操作|下一次出队"), ("state", r"填状态|填空"),
                          ("fault", r"找错|纠错"), ("order", r"排序|按顺序排")):
        if re.search(pattern, message):
            return form
    return ""


def visual_changes(base: dict, edited: dict) -> dict:
    before = ExampleInput.model_validate(public_parameters(base))
    after = ExampleInput.model_validate(public_parameters(edited))
    if before.algorithm != after.algorithm:
        raise ValueError("请保留原算例的算法。")
    legacy = before.model_dump()
    current = after.model_dump(exclude_unset=True)
    if before.algorithm == "bfs":
        current.pop("directed", None)
    return {key: value for key, value in current.items() if legacy[key] != value}


def comparison(base: dict, changes: dict) -> dict:
    if not changes or len(changes) > 2 or set(changes) & {"algorithm", "mode", "prediction", "challenge", "comparison"}:
        raise ValueError("请选择一个要改的条件。")
    before = ExampleInput.model_validate(base)
    allowed = {key for key in base if key != "algorithm"}
    if before.algorithm == "bfs":
        allowed.add("neighbor_order")
    if not set(changes) <= allowed:
        raise ValueError("改动字段与原算例不匹配。")
    after = ExampleInput.model_validate({**base, **changes})
    if before == after:
        raise ValueError("条件与原算例相同。")
    before_case, after_case = simulate_example(before), simulate_example(after)
    first = next((index for index, (old, new) in enumerate(
        zip_longest(before_case.get("steps", []), after_case.get("steps", [])), 1)
        if _frame(old) != _frame(new)), 0)
    parameters = public_parameters(after.model_dump(exclude_unset=True))
    return {"before": before_case, "after": after_case, "parameters": parameters,
            "changes": {key: {"before": base.get(key), "after": value} for key, value in changes.items()},
            "before_parameters": public_parameters(before.model_dump(exclude_unset=True)),
            "practice_forms": available_forms(parameters),
            "first": first}


def _frame(frame):
    if not isinstance(frame, dict):
        return frame
    state = {key: value for key, value in frame.items() if key not in ("text", "description", "label", "step", "number")}
    if isinstance(state.get("slots"), list):
        occupied = list(state["slots"])
        while occupied and occupied[-1] is None:
            occupied.pop()
        state["slots"] = occupied
    return state or frame


_STATE_FIELDS = {
    "bfs": ("queue", "队列顺序"),
    "dfs": ("order", "访问顺序"),
    "circular_queue": ("rear", "rear 下标"),
    "queue": ("queue", "队列内容"),
    "stack": ("top", "栈顶"),
    "quick_partition": ("array", "数组"),
    "binary_search": ("mid", "mid 下标"),
    "tree_inorder": ("order", "访问序列"),
    "heap_sort": ("values", "数组"),
    "merge_sort_full": ("values", "数组"),
    "radix_sort_full": ("values", "数组"),
    "hash_trace": ("slots", "哈希表"),
    "avl_rotate": ("values", "中序序列"),
    "doubly_linked": ("order", "链表顺序"),
    "shell_sort": ("values", "数组"),
    "binary_insert": ("values", "数组"),
    "btree_insert": ("leaf_keys", "叶子层关键字"),
    "bplus_insert": ("leaf_keys", "叶子层关键字"),
    "bracket_match": ("stack", "栈"),
    "expression_eval": ("stack", "操作数栈"),
    "number_base_out": ("remainder", "余数"),
    "number_base_in": ("contribution", "位权贡献"),
    "union_find": ("parents", "父指针数组"),
}

_QUEUE_SKILLS = {
    "full_rejection": "queue.full",
    "empty_rejection": "queue.empty",
    "wraparound": "queue.circular_wrap",
    "insert_slot": "queue.circular_wrap",
}
_PRACTICE_FORMS = ("operation", "state", "fault", "order")
_SORT_ALGORITHMS = {"heap_sort", "merge_sort_full", "radix_sort_full"}
_HASH_ALGORITHMS = {"hash_trace"}
_AVL_ALGORITHMS = {"avl_rotate"}
_DOUBLY_ALGORITHMS = {"doubly_linked"}
_INSERT_SORT_ALGORITHMS = {"shell_sort", "binary_insert"}
_BTREE_ALGORITHMS = {"btree_insert", "bplus_insert"}
_TREE_VARIANTS = {"preorder", "inorder", "postorder", "levelorder"}
_ITERATIVE_ALGORITHMS = {"tree_iterative"}
_BASIC_ALGORITHMS = {"bracket_match", "expression_eval", "number_base_out", "number_base_in"}
_ADVANCED_ALGORITHMS = {
    "sparse_triple", "sparse_cross", "multiway_merge", "two_way_merge",
    "replacement_selection", "loser_tree",
}
_FINAL_ALGORITHMS = {"huffman_decode", "forest_traversal", "bfs_shortest"}


_BOUNDARY_PRIORITY = ("full_rejection", "empty_rejection", "wraparound")


def _primary_boundary(boundaries: dict[str, int], default: int) -> int:
    """优先用失败操作，其次回绕；没有边界时退回指定默认步骤。"""
    return next((boundaries[form] for form in _BOUNDARY_PRIORITY if form in boundaries), default)


def _queue_skill(boundaries: dict[str, int], index: int) -> str:
    return next((_QUEUE_SKILLS[form] for form, step in boundaries.items()
                 if step == index and form in _QUEUE_SKILLS), "")


def _format_tokens(values: list[str]) -> str:
    return " ".join(values) if values else "空"


def _distance(value) -> str:
    return "∞" if value is None else str(value)


def _queue_candidate(form: str, expected: list[str], wrong: list[str]) -> str:
    if form == "full_rejection":
        return "queue.updates_when_full"
    if form == "empty_rejection":
        return "queue.updates_when_empty"
    if form == "wraparound":
        if expected[1] != wrong[1]:
            return "queue.rear_plus_one"
        if expected[0] != wrong[0]:
            return "queue.front_not_wrapped"
        if expected[2] != wrong[2]:
            return "queue.count_ignored"
    return ""


def _bfs_alternative(arguments: ExampleInput, steps: list[dict]):
    _, delayed = bfs_trace(arguments.edges or (), arguments.start or "",
                           neighbor_order=arguments.neighbor_order, late_marking=True)
    return next(((index, current, alternate) for index, (current, alternate)
                 in enumerate(zip(steps, delayed), 1) if current["queue"] != alternate["queue"]), None)


def exercise(base: dict, form: str) -> dict:
    arguments = ExampleInput.model_validate(base)
    case = simulate_example(arguments)
    steps = case.get("steps") or []
    description = case.get("description") or ""
    if form == "state" and arguments.algorithm == "bfs":
        if alternative := _bfs_alternative(arguments, steps):
            index, current, alternate = alternative
            return {
                "prompt": f"{description}\n处理完第 {index - 1} 个出队节点，填写此时的队列（队首在左）。",
                "expected": _tokens(current["queue"]), "alternative": _tokens(alternate["queue"]),
                "field": "队列顺序", "form": form, "skill_id": "bfs.discovery",
                "candidate_id": "bfs.mark_on_dequeue",
            }
    if form == "state" and arguments.algorithm == "circular_queue" and steps and arguments.operations:
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(steps) - 1)
        form_at = next((name for name, step in boundaries.items() if step == index), "")
        alternative = queue_misconception_state(arguments.capacity, steps, index, form_at)
        result = {
            "prompt": f"{description}\n用 count 判断队空与队满。填写第 {index + 1} 步后的 front、rear、count。",
            "expected": [str(steps[index][name]) for name in ("front", "rear", "count")],
            "field": "队列状态", "form": form,
        }
        if skill := _queue_skill(boundaries, index):
            result["skill_id"] = skill
        if alternative and all(name in alternative for name in ("front", "rear", "count")):
            wrong = [str(alternative[name]) for name in ("front", "rear", "count")]
            result["alternative"] = wrong
            if candidate := _queue_candidate(form_at, result["expected"], wrong):
                result["candidate_id"] = candidate
        return result
    if form == "operation" and arguments.algorithm == "bfs":
        nodes = sorted({vertex for edge in (arguments.edges or ()) for vertex in edge})
        for index, frame in enumerate(steps, 1):
            if active := frame.get("active"):
                return {
                    "prompt": f"{description}\n执行第 {index} 步时，应从队首取出哪个节点？",
                    "expected": [str(active)], "field": "出队节点", "form": form,
                    "choices": [{"id": f"node-{number}", "label": vertex}
                                for number, vertex in enumerate(nodes, 1)] if len(nodes) > 1 else [],
                }
    if (form == "operation" and arguments.algorithm == "circular_queue" and arguments.operations
            and len(steps) == len(arguments.operations)):
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(arguments.operations) - 1)
        expected = "出队" if arguments.operations[index] is None else "入队"
        return {
            "prompt": f"{description}\n执行第 {index + 1} 步时，这次操作是入队还是出队？",
            "expected": [expected], "field": "操作类型", "form": form,
            "choices": [{"id": "enqueue", "label": "入队"}, {"id": "dequeue", "label": "出队"}],
        }
    if form == "fault" and arguments.algorithm == "bfs":
        if alternative := _bfs_alternative(arguments, steps):
            index, current, alternate = alternative
            expected, wrong = _tokens(current["queue"]), _tokens(alternate["queue"])
            return {
                "prompt": f"{description}\n有人在第 {index} 步记录的队列为「{_format_tokens(wrong)}」。纠正该记录。",
                "expected": expected, "alternative": wrong,
                "field": "队列顺序", "form": form, "skill_id": "bfs.discovery",
                "candidate_id": "bfs.mark_on_dequeue",
            }
    if form == "fault" and arguments.algorithm == "circular_queue" and steps and arguments.operations:
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = _primary_boundary(boundaries, len(steps) - 1)
        form_at = next((name for name, step in boundaries.items() if step == index), "")
        alternative = queue_misconception_state(arguments.capacity, steps, index, form_at)
        if alternative and all(name in alternative for name in ("front", "rear", "count")):
            expected = [str(steps[index][name]) for name in ("front", "rear", "count")]
            wrong = [str(alternative[name]) for name in ("front", "rear", "count")]
            result = {
                "prompt": (f"{description}\n有人在第 {index + 1} 步记录的状态为 "
                           f"front={wrong[0]}、rear={wrong[1]}、count={wrong[2]}。纠正该记录。"),
                "expected": expected, "alternative": wrong,
                "field": "队列状态", "form": form,
            }
            if skill := _queue_skill(boundaries, index):
                result["skill_id"] = skill
            if candidate := _queue_candidate(form_at, expected, wrong):
                result["candidate_id"] = candidate
            return result
    if form == "order":
        if arguments.algorithm == "tree_traversal" and arguments.tree_variant in _TREE_VARIANTS:
            raise ValueError("这个算例只核对指定遍历序列，不做步骤排序。")
        candidates = [(index, frame["text"]) for index, frame in enumerate(steps, 1) if frame.get("text")]
        selected = list(dict.fromkeys(label for _, label in candidates))[:4]
        if len(selected) < 3:
            raise ValueError("这个算例没有三条可排序的步骤。")
        rotation = selected[1:] + selected[:1]
        prompt = "按实际执行顺序填写编号（用空格分隔）。\n" + "\n".join(
            f"{index}. {label}" for index, label in enumerate(rotation, 1)
        )
        return {"prompt": f"{description}\n{prompt}", "expected": [str(rotation.index(label) + 1) for label in selected],
                "field": "执行顺序", "form": form}
    if arguments.algorithm == "shortest_path" and steps:
        settled = [(index, frame) for index, frame in enumerate(steps, 1) if frame.get("selected")]
        floyd = case.get("method") == "floyd" or arguments.path_method == "floyd"
        if floyd and arguments.floyd_view == "matrix":
            matrix_steps = [(index, frame) for index, frame in enumerate(steps, 1) if frame.get("matrix")]
            if matrix_steps:
                position = max(0, (len(matrix_steps) - 1) // 2)
                index, frame = matrix_steps[position]
                previous = matrix_steps[position - 1][1]["matrix"] if position else None
                cell = None
                for source, row in frame["matrix"].items():
                    for target, value in row.items():
                        if source == target:
                            continue
                        if previous is None or previous.get(source, {}).get(target) != value:
                            cell = (source, target, value)
                            break
                    if cell:
                        break
                if cell is None:
                    source, row = next(iter(frame["matrix"].items()))
                    target, value = next((key, val) for key, val in row.items() if key != source)
                    cell = (source, target, value)
                source, target, value = cell
                expected = [str(value) if value is not None else "∞"]
                if form == "state":
                    return {
                        "prompt": (f"{description}\n第 {index} 轮后，从 {source} 到 {target} "
                                   "的最短距离是多少？不可达填 ∞。"),
                        "expected": expected, "field": "矩阵单元", "form": form,
                    }
                if form == "fault":
                    wrong = [str(int(value) + 1)] if value is not None else ["0"]
                    return {
                        "prompt": (f"{description}\n有人记录第 {index} 轮后从 {source} 到 {target} "
                                   f"的距离为 {wrong[0]}。请纠正，不可达填 ∞。"),
                        "expected": expected, "alternative": wrong, "field": "矩阵单元", "form": form,
                    }
        if form == "operation" and settled:
            index, frame = settled[0]
            nodes = [str(vertex) for vertex in frame["distances"]]
            prompt = (f"{description}\n第 {index} 轮允许经过哪个顶点？"
                      if floyd else f"{description}\n第 {index} 步确定了哪个顶点的最短距离？")
            return {
                "prompt": prompt,
                "expected": [str(frame["selected"])], "field": "确定顶点" if not floyd else "中间顶点",
                "form": form,
                "choices": [{"id": f"node-{number}", "label": vertex}
                            for number, vertex in enumerate(nodes, 1)],
            }
        if form in ("state", "fault") and settled:
            index, frame = settled[-1]
            distances = frame["distances"]
            unit = "轮" if floyd else "步"
            expected = [f"{vertex}={_distance(distances[vertex])}" for vertex in distances]
            if form == "state":
                prompt = (f"{description}\n第 {index} {unit}后，按顶点顺序填写距离表，"
                          "格式如 A=0,B=2；无法到达写 ∞。")
                return {"prompt": prompt, "expected": expected, "field": "距离表", "form": form}
            wrong = list(expected)
            for position, value in enumerate(wrong):
                if not value.endswith("=∞"):
                    head, _, _ = value.partition("=")
                    wrong[position] = f"{head}={int(value.partition('=')[2]) + 1}"
                    break
            else:
                wrong[0] = wrong[0].replace("=∞", "=0")
            prompt = (f"{description}\n有人在第 {index} {unit}记录的距离表为 {'、'.join(wrong)}。"
                      "按顶点顺序纠正，格式如 A=0,B=2；无法到达写 ∞。")
            return {"prompt": prompt, "expected": expected, "alternative": wrong,
                    "field": "距离表", "form": form}
    if arguments.algorithm in _FINAL_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            if arguments.algorithm == "huffman_decode":
                field, expected = "当前编码", [str(frame["code"])]
                prompt = f"第 {index} 步匹配到的编码是什么？"
            elif arguments.algorithm == "forest_traversal":
                field, expected = "先序节点", [str(frame["node"])]
                prompt = f"先序遍历第 {index} 个访问哪个节点？"
            else:
                field, expected = "出队节点", [str(frame["active"])]
                prompt = f"第 {index} 步从队首取出哪个节点？"
            return {"prompt": f"{description}\n{prompt}", "expected": expected,
                    "field": field, "form": form}
        if form in ("state", "fault"):
            if arguments.algorithm == "huffman_decode":
                expected = [str(case.get("decoded"))]
                field = "解码结果"
            elif arguments.algorithm == "forest_traversal":
                expected = _tokens(case.get("preorder"))
                field = "先序序列"
            else:
                target = arguments.target_vertex or ""
                expected = [str((case.get("distances") or {}).get(target))]
                field = "最短距离"
            if form == "state":
                return {
                    "prompt": f"{description}\n操作结束后填写{field}。",
                    "expected": expected, "field": field, "form": form,
                }
            wrong = list(expected)
            if wrong and wrong[0] and wrong[0].lstrip("-").isdigit():
                wrong[0] = str(int(wrong[0]) + 1)
            elif wrong and len(wrong[0]) > 1:
                wrong[0] = wrong[0][:-1] + ("0" if wrong[0][-1] != "0" else "1")
            elif wrong:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
                "expected": expected, "alternative": wrong, "field": field, "form": form,
            }
    if arguments.algorithm == "union_find" and steps:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            if str(frame["operation"]).startswith("find"):
                node = frame["node"]
                return {
                    "prompt": f"{description}\nfind({node}) 的根结点是谁？",
                    "expected": [str(frame["root"])], "field": "根结点", "form": form,
                    "choices": [{"id": f"node-{item}", "label": str(item)}
                                for item in range(len(frame["parents"]))],
                }
            left, right = frame["left"], frame["right"]
            left_root, right_root = frame["left_root"], frame["right_root"]
            if left_root == right_root:
                expected = [f"同根 {left_root}"]
            else:
                small, large = sorted((left_root, right_root))
                expected = [f"{large}->{small}"]
            return {
                "prompt": f"{description}\nunion({left},{right}) 后哪个根挂到哪个根？同根填「同根 x」。",
                "expected": expected, "field": "合并方向", "form": form,
            }
        if form in ("state", "fault"):
            expected = _tokens(steps[-1]["parents"])
            field = "父指针数组"
            if form == "state":
                return {
                    "prompt": f"{description}\n操作结束后，按结点顺序填写父指针数组。",
                    "expected": expected, "field": field, "form": form,
                }
            wrong = list(expected)
            tail = int(wrong[-1]) if wrong[-1].isdigit() else 0
            wrong[-1] = str(0 if tail != 0 else 1)
            return {
                "prompt": f"{description}\n有人记录的父指针数组为 {' '.join(wrong)}。请纠正。",
                "expected": expected, "alternative": wrong, "field": field, "form": form,
            }
    if arguments.algorithm == "generalized_list" and steps:
        final = steps[-1]
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            return {
                "prompt": f"{description}\n第 {index} 项是原子还是子表？",
                "expected": [str(frame["kind"])], "field": "项类型", "form": form,
                "choices": [{"id": "atom", "label": "原子"}, {"id": "list", "label": "子表"}],
            }
        if form in ("state", "fault"):
            expected = [f"长度={final['length']}", f"深度={final['list_depth']}"]
            field = "长度和深度"
            if form == "state":
                return {
                    "prompt": f"{description}\n填写顶层长度和最大深度，格式如 长度=2,深度=1。",
                    "expected": expected, "field": field, "form": form,
                }
            wrong = [f"长度={final['length'] + 1}", expected[1]]
            if int(final["list_depth"]) > 1:
                wrong = [expected[0], f"深度={int(final['list_depth']) - 1}"]
            return {
                "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
                "expected": expected, "alternative": wrong, "field": field, "form": form,
            }
    if arguments.algorithm in _ADVANCED_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            if arguments.algorithm == "sparse_triple":
                field, expected = "三元组", [str(frame["entry"])]
                prompt = f"第 {index} 个非零元素的三元组是什么？"
            elif arguments.algorithm == "sparse_cross":
                field, expected = "挂接动作", [str(frame["action"])]
                prompt = f"第 {index} 个非零元素挂到哪一行/列链表？"
            elif arguments.algorithm in {"multiway_merge", "two_way_merge"}:
                field, expected = "来源路", [str(frame["source"])]
                prompt = f"第 {index} 步从第几路取元素？"
            elif arguments.algorithm == "replacement_selection":
                field, expected = "输出值", [str(frame.get("output"))]
                prompt = f"第 {index} 步输出哪个值？"
            else:
                field, expected = "比较次数", [str(frame.get("comparisons"))]
                prompt = f"第 {index} 步进行了多少次比较？"
            return {"prompt": f"{description}\n{prompt}", "expected": expected,
                    "field": field, "form": form}
        if form in ("state", "fault"):
            frame = steps[-1]
            if arguments.algorithm == "sparse_triple":
                expected, field = [str(frame["entry"])], "三元组"
            elif arguments.algorithm == "sparse_cross":
                expected, field = _tokens(frame["row_links"]), "行链表"
            elif arguments.algorithm in {"multiway_merge", "two_way_merge"}:
                expected, field = _tokens(frame["output"]), "归并输出"
            elif arguments.algorithm == "replacement_selection":
                expected, field = _tokens(frame["current_text"]), "当前归并段"
            else:
                expected, field = _tokens(frame["winner_text"]), "当前冠军"
            if form == "state":
                return {
                    "prompt": f"{description}\n操作结束后填写{field}。",
                    "expected": expected, "field": field, "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
                "expected": expected, "alternative": wrong, "field": field, "form": form,
            }
    if arguments.algorithm in _BASIC_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            if arguments.algorithm == "bracket_match":
                field, expected = "栈动作", [frame["action"]]
                prompt = f"第 {index} 个字符 {frame['char']} 应做什么？"
            elif arguments.algorithm == "expression_eval":
                field, expected = "当前 token", [frame["token"]]
                prompt = f"第 {index} 个 token 是什么？"
            elif arguments.algorithm == "number_base_out":
                field, expected = "本步余数", [str(frame["remainder"])]
                prompt = f"第 {index} 步的余数是多少？"
            else:
                field, expected = "本步贡献", [str(frame["contribution"])]
                prompt = f"第 {index} 位的位权贡献是多少？"
            return {"prompt": f"{description}\n{prompt}", "expected": expected,
                    "field": field, "form": form}
        if form in ("state", "fault"):
            if arguments.algorithm == "bracket_match":
                expected = _tokens(steps[-1]["stack"])
                field = "栈"
            elif arguments.algorithm == "expression_eval":
                expected = _tokens(steps[-1]["stack"])
                field = "操作数栈"
            elif arguments.algorithm == "number_base_out":
                expected = ["".join(format(value, "X") for value in reversed(steps[-1]["remainders"])) or "0"]
                field = "进制结果"
            else:
                expected = [str(steps[-1]["total"])]
                field = "十进制值"
            if form == "state":
                return {
                    "prompt": f"{description}\n操作完成后填写{field}。",
                    "expected": expected, "field": field, "form": form,
                }
            wrong = list(expected)
            if wrong and len(wrong[0]) > 1:
                wrong[0] = wrong[0][:-1] + ("0" if wrong[0][-1] != "0" else "1")
            elif wrong:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": f"{description}\n有人记录的{field}为 {'、'.join(wrong)}。请纠正。",
                "expected": expected, "alternative": wrong, "field": field, "form": form,
            }
    if arguments.algorithm in _ITERATIVE_ALGORITHMS and steps:
        if arguments.tree_variant == "threaded_inorder":
            sequence = [str(frame["node"]) for frame in steps]
            if form == "operation":
                index = max(1, (len(steps) + 1) // 2)
                frame = steps[index - 1]
                expected = [str(frame["successor"])] if frame["successor"] is not None else ["无"]
                return {
                    "prompt": f"{description}\n{frame['node']} 的中序后继是谁？没有后继请填「无」。",
                    "expected": expected, "field": "中序后继", "form": form,
                }
            if form in ("state", "fault"):
                expected = _tokens(sequence)
                if form == "state":
                    return {
                        "prompt": f"{description}\n按中序顺序填写全部节点。",
                        "expected": expected, "field": "中序序列", "form": form,
                    }
                wrong = list(expected)
                for left in range(len(wrong)):
                    for right in range(left + 1, len(wrong)):
                        if wrong[left] != wrong[right]:
                            wrong[left], wrong[right] = wrong[right], wrong[left]
                            break
                    else:
                        continue
                    break
                else:
                    wrong[0] = "0" if wrong[0] != "0" else "1"
                return {
                    "prompt": (f"{description}\n有人记录的中序序列为 {'、'.join(wrong)}。"
                               "请按中序顺序纠正。"),
                    "expected": expected, "alternative": wrong, "field": "中序序列", "form": form,
                }
        else:
            if form == "operation":
                index = max(1, (len(steps) + 1) // 2)
                frame = steps[index - 1]
                return {
                    "prompt": f"{description}\n第 {index} 步访问哪个节点？",
                    "expected": [str(frame["node"])], "field": "访问节点", "form": form,
                    "choices": [{"id": f"node-{position}", "label": str(frame["node"])}
                                for position, frame in enumerate(steps, 1)],
                }
            if form in ("state", "fault"):
                index = max(1, (len(steps) + 1) // 2)
                frame = steps[index - 1]
                expected = _tokens(frame["visited"])
                if form == "state":
                    return {
                        "prompt": f"{description}\n第 {index} 步后，按访问顺序填写已访问节点。",
                        "expected": expected, "field": "已访问序列", "form": form,
                    }
                wrong = list(expected)
                for left in range(len(wrong)):
                    for right in range(left + 1, len(wrong)):
                        if wrong[left] != wrong[right]:
                            wrong[left], wrong[right] = wrong[right], wrong[left]
                            break
                    else:
                        continue
                    break
                else:
                    wrong[0] = "0" if wrong[0] != "0" else "1"
                return {
                    "prompt": (f"{description}\n有人记录第 {index} 步后的已访问序列为 "
                               f"{'、'.join(wrong)}。请纠正。"),
                    "expected": expected, "alternative": wrong, "field": "已访问序列", "form": form,
                }
    if arguments.algorithm == "tree_traversal" and arguments.tree_variant in _TREE_VARIANTS:
        sequence = list(case.get(arguments.tree_variant) or ())
        if form == "order":
            raise ValueError("这个算例只核对指定遍历序列，不做步骤排序。")
        if form == "operation":
            index = max(1, (len(sequence) + 1) // 2)
            return {
                "prompt": f"{description}\n{arguments.tree_variant} 遍历的第 {index} 个节点是什么？",
                "expected": [str(sequence[index - 1])], "field": "遍历节点", "form": form,
                "choices": [{"id": f"node-{position}", "label": node}
                            for position, node in enumerate(sequence, 1)],
            }
        if form in ("state", "fault"):
            expected = _tokens(sequence)
            if form == "state":
                return {
                    "prompt": f"{description}\n按{arguments.tree_variant}遍历顺序填写完整序列。",
                    "expected": expected, "field": "遍历序列", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": (f"{description}\n有人记录的{arguments.tree_variant}遍历序列为 "
                           f"{'、'.join(wrong)}。请纠正。"),
                "expected": expected, "alternative": wrong, "field": "遍历序列", "form": form,
            }
    if arguments.algorithm in _BTREE_ALGORITHMS and steps:
        if form == "operation":
            split_steps = [(index, frame) for index, frame in enumerate(steps, 1) if frame["splits"]]
            if split_steps:
                index, frame = split_steps[0]
            else:
                index = max(1, (len(steps) + 1) // 2)
                frame = steps[index - 1]
            expected = ["、".join(map(str, frame["splits"]))] if frame["splits"] else ["无"]
            return {
                "prompt": f"{description}\n第 {index} 次插入提升了哪个关键字？没有分裂请填「无」。",
                "expected": expected, "field": "分裂提升关键字", "form": form,
            }
        if form in ("state", "fault") and steps:
            frame = steps[-1]
            expected = _tokens(frame["leaf_keys"])
            if form == "state":
                return {
                    "prompt": f"{description}\n插入全部关键字后，按从左到右填写叶子层关键字。",
                    "expected": expected, "field": "叶子层关键字", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": (f"{description}\n有人记录的叶子层关键字为 {'、'.join(wrong)}。"
                           "请按从左到右纠正。"),
                "expected": expected, "alternative": wrong, "field": "叶子层关键字", "form": form,
            }
    if arguments.algorithm in _INSERT_SORT_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, (len(steps) + 1) // 2)
            frame = steps[index - 1]
            if arguments.algorithm == "shell_sort":
                field = "增量"
                expected = [str(frame["gap"])]
                prompt = f"第 {index} 步使用的增量是多少？"
                choices = [{"id": f"gap-{gap}", "label": str(gap)}
                           for gap in dict.fromkeys(item["gap"] for item in steps)]
            else:
                field = "插入位置"
                expected = [str(frame["position"])]
                prompt = f"第 {index} 个元素 {frame['key']} 应插入哪个下标？"
                choices = [{"id": f"position-{position}", "label": str(position)}
                           for position in range(len(frame["values"]))]
            return {"prompt": f"{description}\n{prompt}", "expected": expected,
                    "field": field, "form": form, "choices": choices}
        if form in ("state", "fault") and steps:
            index = len(steps) // 2 if form == "state" else len(steps)
            frame = steps[index - 1]
            expected = _tokens(frame["values"])
            if form == "state":
                return {
                    "prompt": f"{description}\n第 {index} 步后，按数组顺序填写当前数组。",
                    "expected": expected, "field": "数组", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": (f"{description}\n有人在第 {index} 步记录的数组为 "
                           f"{'、'.join(wrong)}。请纠正该记录。"),
                "expected": expected, "alternative": wrong, "field": "数组", "form": form,
            }
    if arguments.algorithm in _DOUBLY_ALGORITHMS and steps:
        if form == "operation":
            pointers = [frame["pointer"] for frame in steps if frame.get("pointer") != "完成"]
            index = max(1, len(pointers) // 2 + 1)
            frame = steps[index - 1]
            return {
                "prompt": f"{description}\n第 {index} 步应更新哪个指针？",
                "expected": [str(frame["pointer"])], "field": "指针更新", "form": form,
                "choices": [{"id": f"pointer-{position}", "label": pointer}
                            for position, pointer in enumerate(pointers, 1)],
            }
        if form in ("state", "fault") and steps:
            frame = steps[-1]
            expected = _tokens(frame["order"])
            if form == "state":
                return {
                    "prompt": f"{description}\n操作完成后，按从前到后的顺序填写链表。",
                    "expected": expected, "field": "链表顺序", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "X" if wrong[0] != "X" else "Y"
            return {
                "prompt": (f"{description}\n有人记录的链表顺序为 {'↔'.join(wrong)}。"
                           "请按从前到后纠正。"),
                "expected": expected, "alternative": wrong, "field": "链表顺序", "form": form,
            }
    if arguments.algorithm in _AVL_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, len(steps) // 2)
            frame = steps[index - 1]
            return {
                "prompt": f"{description}\n第 {index} 次插入触发了哪种旋转？",
                "expected": [str(frame.get("rotation_label") or "无")], "field": "旋转类型", "form": form,
                "choices": [{"id": "LL", "label": "LL"}, {"id": "RR", "label": "RR"},
                            {"id": "LR", "label": "LR"}, {"id": "RL", "label": "RL"},
                            {"id": "none", "label": "无"}],
            }
        if form in ("state", "fault") and steps:
            index = len(steps) // 2 if form == "state" else len(steps)
            frame = steps[index - 1]
            expected = _tokens(frame["values"])
            if form == "state":
                return {
                    "prompt": f"{description}\n第 {index} 次插入后的中序序列是什么？",
                    "expected": expected, "field": "中序序列", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": (f"{description}\n有人在第 {index} 次插入后记录的中序序列为 "
                           f"{'、'.join(wrong)}。请纠正。"),
                "expected": expected, "alternative": wrong, "field": "中序序列", "form": form,
            }
    if arguments.algorithm in _HASH_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, len(steps) // 2)
            frame = steps[index - 1]
            prompt = f"第 {index} 个关键字 {frame['key']} 写入哪个下标？"
            return {
                "prompt": f"{description}\n{prompt}", "expected": [str(frame["index"])],
                "field": "写入下标", "form": form,
                "choices": [{"id": f"slot-{position}", "label": str(position)}
                            for position in range(len(frame.get("slots") or ()))],
            }
        if form == "state":
            frame = steps[-1]
            if arguments.hash_method == "rehash":
                return {
                    "prompt": f"{description}\n扩容后的新表长度是多少？",
                    "expected": [str(frame["new_size"])], "field": "新表长度", "form": form,
                }
            return {
                "prompt": (f"{description}\n按槽位顺序填写当前哈希表，"
                           "空槽写「空」，同槽多个关键字用箭头连接。"),
                "expected": _tokens(frame["slots"]), "field": "哈希表", "form": form,
            }
        if form == "fault":
            frame = steps[-1]
            if arguments.hash_method == "rehash":
                wrong = str(int(frame["new_size"]) + 1)
                return {
                    "prompt": (f"{description}\n有人记录扩容后的新表长度为 {wrong}。请纠正。"),
                    "expected": [str(frame["new_size"])], "alternative": [wrong],
                    "field": "新表长度", "form": form,
                }
            expected = _tokens(frame["slots"])
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "空" if wrong[0] != "空" else "0"
            return {
                "prompt": (f"{description}\n有人记录的哈希表槽位为 {'、'.join(wrong)}。"
                           "请按槽位顺序纠正，空槽写「空」。"),
                "expected": expected, "alternative": wrong, "field": "哈希表", "form": form,
            }
    if arguments.algorithm in _SORT_ALGORITHMS and steps:
        if form == "operation":
            index = max(1, len(steps) // 2)
            frame = steps[index - 1]
            if arguments.algorithm == "heap_sort":
                field, expected = "阶段", [str(frame.get("phase_label") or "")]
                prompt = f"第 {index} 步处于哪个阶段？"
                choices = [{"id": "build", "label": "建堆"}, {"id": "pass", "label": "排序"}]
            elif arguments.algorithm == "merge_sort_full":
                field, expected = "归并趟次", [str(frame.get("pass_label") or "")]
                prompt = f"第 {index} 步是第几趟归并？"
                choices = [{"id": f"pass-{item['pass']}", "label": item["pass_label"]} for item in steps]
            else:
                field, expected = "基数位", [str(frame.get("digit_label") or "")]
                prompt = f"第 {index} 步按哪一位分配？"
                choices = [{"id": f"digit-{item['pass']}", "label": item["digit_label"]}
                           for item in steps if item.get("digit_label")]
            return {"prompt": f"{description}\n{prompt}", "expected": expected,
                    "field": field, "form": form, "choices": choices}
        if form in ("state", "fault") and steps:
            index = len(steps) // 2 if form == "state" else len(steps)
            frame = steps[index - 1]
            expected = _tokens(frame["values"])
            if form == "state":
                return {
                    "prompt": f"{description}\n第 {index} 步后，按数组顺序填写当前数组。",
                    "expected": expected, "field": "数组", "form": form,
                }
            wrong = list(expected)
            for left in range(len(wrong)):
                for right in range(left + 1, len(wrong)):
                    if wrong[left] != wrong[right]:
                        wrong[left], wrong[right] = wrong[right], wrong[left]
                        break
                else:
                    continue
                break
            else:
                wrong[0] = "0" if wrong[0] != "0" else "1"
            return {
                "prompt": (f"{description}\n有人在第 {index} 步记录的数组为 "
                           f"{'、'.join(wrong)}。请纠正该记录。"),
                "expected": expected, "alternative": wrong, "field": "数组", "form": form,
            }
    if form not in ("state", "operation", "fault"):
        raise ValueError("未知练法。")
    key, label = _STATE_FIELDS.get(case["algorithm"], ("", ""))
    operation_checks = [("operation", "本次操作"), ("current", "处理的节点"), ("vertex", "处理的节点"),
                        ("value", "当前元素"), ("active", "当前节点")]
    state_checks = [(key, label), ("array", "数组"), ("visited", "已访问节点"),
                    ("mid", "mid 下标"), ("count", "当前计数"), ("active_index", "当前下标")]
    operation_cells = [(index, name, _tokens(frame[field])) for index, frame in enumerate(steps, 1)
                       for field, name in operation_checks if field in frame and _tokens(frame[field])]
    state_cells = [(index, name, _tokens(frame[field])) for index, frame in enumerate(steps, 1)
                   for field, name in state_checks if field in frame and _tokens(frame[field])]
    cells = (operation_cells or state_cells) if form == "operation" else (state_cells or operation_cells)
    if not cells:
        raise ValueError("这个算例没有可独立核对的状态字段。")
    if form == "operation":
        index, name, expected = cells[0]
    elif form == "fault":
        index, name, expected = cells[-1]
    else:
        index, name, expected = cells[len(cells) // 2]
    prompt = f"执行完第 {index} 步，填写{name}。多个值用空格分隔，空状态填「空」。"
    if form == "fault":
        wrong = "空" if expected != ["空"] else ("1" if expected != ["1"] else "0")
        prompt = f"有人在第 {index} 步记录的{name}为「{wrong}」。纠正该记录。多个值用空格分隔。"
    choices = []
    if form == "operation" and case["algorithm"] == "bfs" and name == "当前节点":
        graph_nodes = sorted({vertex for edge in base.get("edges", ()) for vertex in edge})
        if len(expected) == 1 and len(graph_nodes) > 1:
            choices = [{"id": f"node-{number}", "label": vertex} for number, vertex in enumerate(graph_nodes, 1)]
            prompt = f"执行第 {index} 步时，应从队首取出哪个节点？"
    return {"prompt": f"{description}\n{prompt}", "expected": expected, "field": name, "form": form,
            "choices": choices}


@lru_cache(maxsize=256)
def _available_forms_cached(key: str) -> tuple[str, ...]:
    base = json.loads(key)
    forms = []
    for form in _PRACTICE_FORMS:
        try:
            exercise(base, form)
        except ValueError:
            continue
        forms.append(form)
    return tuple(forms)


def available_forms(base: dict) -> list[str]:
    """返回当前算例能生成可判分题面的练法；前端据此隐藏不可用按钮。"""
    key = json.dumps(public_parameters(base), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return list(_available_forms_cached(key))


def _tokens(value):
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, (tuple, list)) and all(isinstance(item, (str, int)) for item in value):
        return [str(item) for item in value] or ["空"]
    if value is None:
        return ["空"]
    return []


def licensed_example(reference_id: str) -> dict | None:
    from app.services.learning_external_exercises import inline_exercise_reference

    parameters = {
        "ods.graph-connectivity-12-4.v1": {
            "algorithm": "bfs", "start": "A", "edges": [["A", "B"], ["A", "C"], ["D", "E"]],
        },
        "ods.arrayqueue-2-3.v1": {
            "algorithm": "circular_queue", "capacity": 6, "operations": [1, 2, 3, 4, 5, 6, None, None, None, None, 7, 8],
        },
    }.get(reference_id)
    source = inline_exercise_reference(reference_id)
    if parameters and source:
        return {"parameters": parameters, "title": "教材题型改编算例", "sources": [source],
                "practice_forms": available_forms(parameters),
                "guide": "保留原题涉及的规则，为操作带练补充具体的数据和步骤。"}
    return None


def example_shape(parameters: dict) -> str:
    encoded = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "scenario:" + hashlib.sha256(encoded).hexdigest()[:32]


def answer_tokens(value: str) -> list[str]:
    import unicodedata

    return [term.casefold() for term in re.split(r"[,，、\s]+", unicodedata.normalize("NFKC", value).strip()) if term]
