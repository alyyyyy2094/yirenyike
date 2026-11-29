"""复用确定性演算，从同一算例派生和对照版本。"""
import hashlib
import json
import re
from itertools import zip_longest

from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_exercise_features import queue_boundaries
from app.services.learning_tool_service import ExampleInput, simulate_example


def public_parameters(arguments: dict) -> dict:
    omitted = {"mode", "prediction", "challenge", "comparison"}
    return {key: value for key, value in arguments.items() if key not in omitted and value is not None}


def spoken_change(message: str, base: dict) -> dict:
    """只有明确的改动和对照请求才进入版本比较。"""
    if not re.search(r"对比|对照|比较|变化|会怎样|会怎么样", message):
        return {}
    if match := re.search(r"容量\s*(?:从\s*\d+\s*)?(?:改成|改为|换成|换为)\s*(\d+)", message):
        return {"capacity": int(match[1])}
    if match := re.search(r"(?:把)?起点\s*(?:改成|改为|换成|换为)\s*([A-Z\u3400-\u9fff])", message, re.I):
        return {"start": match[1].upper()}
    if base.get("algorithm") == "bfs":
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
    return {"before": before_case, "after": after_case, "parameters": public_parameters(after.model_dump(exclude_unset=True)),
            "changes": {key: {"before": base.get(key), "after": value} for key, value in changes.items()},
            "before_parameters": public_parameters(before.model_dump(exclude_unset=True)),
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
}


def exercise(base: dict, form: str) -> dict:
    arguments = ExampleInput.model_validate(base)
    case = simulate_example(arguments)
    steps = case.get("steps") or []
    description = case.get("description") or ""
    if form == "state" and arguments.algorithm == "bfs":
        _, delayed = bfs_trace(arguments.edges, arguments.start, neighbor_order=arguments.neighbor_order, late_marking=True)
        for index, (current, alternate) in enumerate(zip(steps, delayed), 1):
            if current["queue"] != alternate["queue"]:
                return {
                    "prompt": f"{description}\n处理完第 {index - 1} 个出队节点，填写此时的队列（队首在左）。",
                    "expected": _tokens(current["queue"]), "alternative": _tokens(alternate["queue"]),
                    "field": "队列顺序", "form": form, "skill_id": "bfs.discovery",
                }
    if form == "state" and arguments.algorithm == "circular_queue" and steps:
        boundaries = queue_boundaries(arguments.capacity, arguments.operations, steps)
        index = min(boundaries.values(), default=len(steps) - 1)
        return {
            "prompt": f"{description}\n用 count 判断队空与队满。填写第 {index + 1} 步后的 front、rear、count。",
            "expected": [str(steps[index][name]) for name in ("front", "rear", "count")],
            "field": "队列状态", "form": form,
        }
    if form == "order":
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
    if form not in ("state", "operation", "fault"):
        raise ValueError("未知练法。")
    key, label = _STATE_FIELDS.get(case["algorithm"], ("", ""))
    if form == "operation":
        checks = [("current", "处理的节点"), ("vertex", "处理的节点"), ("value", "当前元素"),
                  ("operation", "本次操作"), ("active", "当前节点"), (key, label)]
    else:
        checks = [(key, label), ("array", "数组"), ("visited", "已访问节点"),
                  ("mid", "mid 下标"), ("count", "当前计数"), ("active_index", "当前下标")]
    cells = [(index, name, _tokens(frame[field])) for index, frame in enumerate(steps, 1)
             for field, name in checks if field in frame and _tokens(frame[field])]
    if not cells:
        raise ValueError("这个算例没有可独立核对的状态字段。")
    index, name, expected = cells[0]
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
                "guide": "保留原题涉及的规则，为操作带练补充具体的数据和步骤。"}
    return None


def example_shape(parameters: dict) -> str:
    encoded = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "scenario:" + hashlib.sha256(encoded).hexdigest()[:32]


def answer_tokens(value: str) -> list[str]:
    import unicodedata

    return [term.casefold() for term in re.split(r"[,，、\s]+", unicodedata.normalize("NFKC", value).strip()) if term]
