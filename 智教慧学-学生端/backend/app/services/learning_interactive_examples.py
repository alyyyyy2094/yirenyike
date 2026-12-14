"""复用确定性演算，从同一算例派生和对照版本。"""
import hashlib
import json
import re
from functools import lru_cache
from itertools import zip_longest

from app.services.learning_exercise_handlers import HANDLERS
from app.services.learning_exercise_handlers.common import ExerciseContext
from app.services.learning_tool_service import ExampleInput, simulate_example


def public_parameters(arguments: dict) -> dict:
    omitted = {"mode", "prediction", "challenge", "comparison"}
    return {key: value for key, value in arguments.items() if key not in omitted and value is not None}


def spoken_change(message: str, base: dict, *, comparison_only: bool = True,
                  last_changes: dict | None = None) -> dict:
    """从学生原话提取已支持的算例改动；可沿用上一版唯一改动做“那改成 6 呢”。"""
    if comparison_only and not re.search(r"对比|对照|比较|变化|会怎样|会怎么样", message):
        return {}
    algorithm = base.get("algorithm")
    if algorithm == "shortest_path" and (weighted_edges := base.get("weighted_edges")):
        edge = re.search(
            r"([A-Z\u3400-\u9fff])\s*(?:->|→|到|与|-|—)\s*([A-Z\u3400-\u9fff])\s*"
            r"(?:的)?(?:边权|权重|距离)?\s*(?:改成|改为|换成|换为)\s*(\d+)",
            message, re.I,
        )
        if edge:
            updated = [list(item) for item in weighted_edges]
            target = {edge[1].upper(), edge[2].upper()}
            for item in updated:
                if {str(item[0]).upper(), str(item[1]).upper()} == target:
                    item[2] = int(edge[3])
                    return {"weighted_edges": updated}
            return {}
        if last_changes and re.search(r"改成|改为|换成|换为", message):
            if len(last_changes) != 1:
                return {}
            key, change = next(iter(last_changes.items()))
            number = re.search(r"\d+", message)
            letter = re.search(r"[A-Z]", message)
            if isinstance(change, dict):
                before, after = change.get("before"), change.get("after")
                if key == "weighted_edges" and isinstance(before, list) and isinstance(after, list) and number:
                    for index, (old, new) in enumerate(zip(before, after)):
                        if old == new:
                            continue
                        updated = [list(item) for item in after]
                        updated[index][2] = int(number[0])
                        return {"weighted_edges": updated}
                if isinstance(after, str) and (number or letter):
                    value = letter[0].upper() if letter and not number else (number or letter)[0]
                    return {key: value}
                if isinstance(after, int) and not isinstance(after, bool) and number:
                    return {key: int(number[0])}
    if algorithm in {"circular_queue", "queue"} and (
            match := re.search(r"容量\s*(?:从\s*\d+\s*)?(?:改成|改为|换成|换为)\s*(\d+)", message)):
        return {"capacity": int(match[1])}
    if algorithm in {"bfs", "dfs", "shortest_path", "prim", "topological", "critical_path"} and (
            match := re.search(r"(?:把)?起点\s*(?:改成|改为|换成|换为)\s*([A-Z\u3400-\u9fff])", message, re.I)):
        return {"start": match[1].upper()}
    if algorithm == "bfs":
        edges = [tuple(edge) for edge in base.get("edges", [])]
        if match := re.search(r"(添加|增加|删掉|删除|去掉|移除)(?:一条)?(?:边)?\s*([A-Z\u3400-\u9fff])\s*(?:->|→|到|与|[-－])\s*([A-Z\u3400-\u9fff])", message, re.I):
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


def comparison(base: dict, changes: dict, *, revision: int = 1, base_turn_id: str | None = None) -> dict:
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
    if before.algorithm == "shortest_path" and "weighted_edges" in changes:
        old_edges, new_edges = before.weighted_edges or [], after.weighted_edges or []
        if len(old_edges) != len(new_edges) or sum(
                tuple(old) != tuple(new) for old, new in zip(old_edges, new_edges)) != 1:
            raise ValueError("一次只能修改一条边；请说明具体改哪条边。")
    before_case, after_case = simulate_example(before), simulate_example(after)
    first = next((index for index, (old, new) in enumerate(
        zip_longest(before_case.get("steps", []), after_case.get("steps", [])), 1)
        if _frame(old) != _frame(new)), 0)
    parameters = public_parameters(after.model_dump(exclude_unset=True))
    return {"before": before_case, "after": after_case, "parameters": parameters,
            "changes": {key: {"before": base.get(key), "after": value} for key, value in changes.items()},
            "before_parameters": public_parameters(before.model_dump(exclude_unset=True)),
            "practice_forms": available_forms(parameters),
            "revision": max(1, int(revision or 1)),
            "base_turn_id": base_turn_id,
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


_PRACTICE_FORMS = ("operation", "state", "fault", "order")


def exercise(base: dict, form: str) -> dict:
    """构造固定上下文后按算法族分发给练法处理器。"""
    arguments = ExampleInput.model_validate(base)
    case = simulate_example(arguments)
    context = ExerciseContext(
        base=base,
        arguments=arguments,
        case=case,
        steps=case.get("steps") or [],
        description=case.get("description") or "",
        form=form,
    )
    for handler in HANDLERS:
        result = handler(context)
        if result is not None:
            return result
    raise ValueError("未知练法。")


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
