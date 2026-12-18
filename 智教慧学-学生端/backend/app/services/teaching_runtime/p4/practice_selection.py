"""按已提交的证据选择下一道可复算的练习。"""
from dataclasses import dataclass
from random import Random
import re

from app.services.learning_example_algorithms import bfs_trace, circular_queue_trace, quick_partition_trace
from app.services.learning_exercise_features import (
    bfs_duplicate_checkpoint, partition_case, queue_boundaries, queue_misconception_state,
)
from app.services.learning_online_search import practice_search_term
from app.services.learning_quick_partition_checks import boundary_instance
from app.services.learning_verification_rules import checkpoint_structure, generate_variants, _optionize
from app.services.teaching_runtime.p4 import course_checkpoints as course


QUICK = "quick_partition"
BFS = "bfs"
QUEUE = "circular_queue"

_ORDER = {
    QUICK: ("high_stop", "equal_scan", "left_fill", "pivot_index"),
    BFS: ("duplicate_enqueue", "next_vertex", "visit_order", "connectivity"),
    QUEUE: ("full_rejection", "wraparound", "empty_rejection", "insert_slot", "queue_trace"),
}
_LABELS = {
    "high_stop": "两侧都有元素时的右指针停位", "equal_scan": "遇到等值元素时的扫描停位",
    "left_fill": "第一次填左坑", "pivot_index": "枢轴归位",
    "duplicate_enqueue": "有共同邻点时的重复入队判断", "next_vertex": "下一次出队",
    "visit_order": "完整访问顺序", "connectivity": "BFS 的连通性判断",
    "full_rejection": "队满时的入队判断", "wraparound": "下标回绕",
    "empty_rejection": "队空时的出队判断", "insert_slot": "队尾的写入下标",
    "queue_trace": "成功操作后的状态更新",
}


@dataclass(frozen=True)
class NextPractice:
    method: str
    focus: str
    reason: str
    contrast: bool = False
    field: str = ""
    previous_shape: str = ""

    @property
    def query(self) -> str:
        label, _ = course.exercise_scope(self.method)
        return practice_search_term(self.focus, label)


_FOCUS_HINT_RULES: dict[str, tuple[tuple[tuple[str, ...], str], ...]] = {
    QUICK: (
        (("基本有序", "逆序", "首元素", "枢轴选择", "枢轴", "pivot"), "pivot_index"),
        (("low/high", "指针", "移动顺序", "覆盖", "填坑", "坑"), "high_stop"),
        (("重复", "等值", "相等", "stable", "稳定"), "equal_scan"),
        (("写回", "左坑", "left"), "left_fill"),
    ),
    BFS: (
        (("出队时", "标记", "visited", "重复入队", "duplicate"), "duplicate_enqueue"),
        (("连通", "分量", "非连通"), "connectivity"),
        (("邻接顺序", "顺序", "访问序列"), "visit_order"),
        (("队首", "出队", "下一个", "next_vertex"), "next_vertex"),
    ),
    QUEUE: (
        (("判满", "队满", "full", "满时"), "full_rejection"),
        (("回绕", "取模", "rear", "假溢出"), "wraparound"),
        (("判空", "队空", "empty", "空时"), "empty_rejection"),
        (("写入下标", "队尾", "插入位置", "insert"), "insert_slot"),
    ),
}


def focus_hints_from_pack(pack: dict | None, method: str) -> tuple[str, ...]:
    """从已核验小包的卡片常见错误与微知识点误区提取候选错因，不覆盖判分。

    仅作已有题型候选的排序偏好；没有匹配时调用方回退原有确定性选择。
    """
    if not isinstance(pack, dict) or pack.get("status") != "ok":
        return ()
    current = pack.get("current") if isinstance(pack.get("current"), dict) else {}
    snippets: list[str] = []
    card = current.get("card") if isinstance(current.get("card"), dict) else {}
    if str(card.get("tier") or "") == "full":
        for item in card.get("common_errors") or []:
            text = str(item or "").strip()
            if text:
                snippets.append(text)
    for topic in current.get("micro_topics") or []:
        if not isinstance(topic, dict) or str(topic.get("link_status") or "") != "ok":
            continue
        for misconception in topic.get("misconceptions") or []:
            if isinstance(misconception, dict) and str(misconception.get("claim") or "").strip():
                snippets.append(str(misconception["claim"]).strip())
    if not snippets:
        return ()
    joined = "；".join(snippets).lower()
    lowered = joined.casefold()
    rules = _FOCUS_HINT_RULES.get(method, ())
    hints: list[str] = []
    for keywords, focus in rules:
        if any(keyword.lower() in lowered or keyword.lower() in joined for keyword in keywords):
            if focus not in hints:
                hints.append(focus)
    return tuple(hints)


def next_practice(
    method: str, form: str, case: str, grade: dict, successful: set[str],
    *, focus_hints: tuple[str, ...] = (),
) -> NextPractice:
    correct = grade["correct"]
    assisted = grade.get("assisted", False)
    if method not in _ORDER:
        retry = assisted or not correct
        reason = "换一道新题，再独立核对刚才的规则。" if retry else "换一种问法检验同一知识点。"
        return NextPractice(method, form, reason, contrast=not retry)

    choices = _ORDER[method]
    difference = (grade.get("difference") or {}).get("label", "")
    if method == QUEUE and form == "queue_trace" and case in choices:
        form = case
        if match := re.fullmatch(r"第 \d+ 步 (front|rear|count)", difference):
            difference = match[1]
    field = ""
    if not correct and method == QUICK and difference == "左坑首次填入的值":
        # 已经知道停位这一项是否有差异，从首个错误处开始补练。
        focus = "left_fill"
    elif (not correct or assisted) and form in choices:
        focus = form
        if method == QUEUE and difference in ("front", "rear", "count"):
            field = difference
    elif method == QUICK and form in ("partition", "result", "method:quick_partition"):
        focus = "equal_scan" if correct and not assisted and case == "split" else "high_stop"
    else:
        # 轮到另一个观察项时，优先选择近期还没有独立完成的项；小包卡片
        # 常见错误/误区只缩窄候选顺序，没有匹配时回退原顺序。
        start = choices.index(form) + 1 if form in choices else 0
        ordered = choices[start:] + choices[:start]
        ordered = tuple(item for item in ordered if item != form)
        if focus_hints:
            preferred = tuple(item for item in ordered if item in focus_hints)
            if preferred:
                ordered = preferred + tuple(item for item in ordered if item not in focus_hints)
        focus = next((item for item in ordered if item not in successful), ordered[0])

    label = _LABELS[focus]
    if assisted and correct:
        reason = f"上一题用过提示。这题请独立核对{label}。"
    elif not correct:
        reason = f"先用一道短题核对{label}。"
    elif method == QUICK and case == "max_pivot":
        reason = f"上一题的枢轴是最大值。这题核对{label}。"
    else:
        reason = f"这题改查{label}。"
    return NextPractice(method, focus, reason, field=field)


def select(target: NextPractice, seen: set[str], reference_ids: set[str] | None = None) -> course.RuleQuestion | None:
    method, focus = target.method, target.focus
    if reference_ids is not None:
        if inline := course.inline_question(method, seen, form=focus, reference_ids=reference_ids):
            return inline
    if method == QUICK and focus in _ORDER[QUICK]:
        return _quick(target, seen)
    if method == BFS and focus == "duplicate_enqueue":
        return _bfs_duplicate(seen)
    if method == BFS and focus == "connectivity":
        return _bfs_connectivity(seen)
    if method == QUEUE and focus in ("full_rejection", "wraparound", "empty_rejection", "insert_slot"):
        return _queue(focus, target.field, seen)
    if method == BFS and focus in ("next_vertex", "visit_order", "queue_state"):
        return course.select_external_question(method, focus, "", seen)
    if method == QUEUE and focus == "queue_trace":
        if target.field and (question := _queue_success(target.field, seen)):
            return question
        question = course.select_external_question(method, focus, "", seen)
        if question is not None and question.field == focus:
            return question
        return _queue_success("count", seen)
    if not focus:
        return None
    return course.select_question(method, focus, "contrast" if target.contrast else "practice", seen, strict_form=True)


def has_inline_target(target: NextPractice, seen: set[str]) -> bool:
    return course.inline_question(target.method, seen, form=target.focus) is not None


def _rule_question(instance, *, topic: str, form: str, case: str, description: str, explanation: str,
                   expected: list, fields: list[str], hint: str, misconception_answers=(),
                   candidate_answers=None) -> course.RuleQuestion:
    return course.RuleQuestion(
        topic=topic, field=form, practice_case=case, rule_id=instance.rule_id, rule_version=instance.rule_version,
        shape=checkpoint_structure(instance.source) or f"rule:{instance.signature}",
        description=description, explanation=explanation, answer_fields=fields,
        key=",".join(map(str, expected)), hint=hint, misconception_answers=list(misconception_answers),
        candidate_answers=dict(candidate_answers or {}),
    )


def _quick(target: NextPractice, seen: set[str]) -> course.RuleQuestion | None:
    def transform(item):
        return boundary_instance(item) if target.focus == "equal_scan" else item

    def suitable(item):
        item = transform(item)
        values = item.source["instance"]["values"]
        if checkpoint_structure(item.source) in seen:
            return False
        if target.focus == "equal_scan":
            return True
        return partition_case(values) == "split" and values[-1] > values[0]

    rows = generate_variants("section.8.3", 1, f"next-practice:{target.focus}", method=QUICK,
                             excluded=seen, suitable=suitable, minimum=0)
    if not rows:
        return None
    item = transform(rows[0])
    values = item.source["instance"]["values"]
    trace = quick_partition_trace(values, detailed=True)
    description = (f"数组 {values}，以下标 0 的元素为枢轴，按教材挖坑法划分。"
                   "下标从 0 开始，先从右侧扫描。")
    stop = next(frame for frame in trace if frame["label"] == "右指针停位")
    fill = next(frame for frame in trace if frame["label"] == "写回左侧")
    if target.focus == "pivot_index":
        frames, fields, expected = [trace[-1]], ["枢轴归位下标"], [trace[-1]["pivot_position"]]
    elif target.focus == "left_fill":
        # 给定已经核对的停位，只要求决定写回。
        description += f"第一次扫描后，high 停在下标 {stop['high']}。"
        frames, fields, expected = [fill], ["左坑首次填入的值"], [fill["array"][0]]
    elif target.focus == "equal_scan":
        frames, fields, expected = [stop], ["high 首次停位下标"], [stop["high"]]
    else:
        frames, fields = [stop, fill], ["high 首次停位下标", "左坑首次填入的值"]
        expected = [stop["high"], fill["array"][0]]
    wrong_equal = [str(len(values) - 1)] if target.focus == "equal_scan" else []
    return _rule_question(item, topic=QUICK, form=target.focus, case=partition_case(values),
                          description=description, explanation=" ".join(frame["text"] for frame in frames),
                          expected=expected, fields=fields, hint=item.hint, misconception_answers=wrong_equal,
                          candidate_answers={item: "quick.equal_stops_wrong_side" for item in wrong_equal})


def _bfs_duplicate(seen: set[str]) -> course.RuleQuestion | None:
    def edges(item):
        return [(str(a), str(b)) for a, b in item.source["instance"]["edges"]]

    rows = generate_variants("section.6.3", 1, "next-practice:bfs-duplicate", method=BFS, excluded=seen,
                             suitable=lambda item: bfs_duplicate_checkpoint(edges(item), "1") is not None,
                             minimum=0)
    if not rows:
        return None
    item = rows[0]
    graph = edges(item)
    index = bfs_duplicate_checkpoint(graph, "1")
    _, normal = bfs_trace(graph, "1")
    _, late = bfs_trace(graph, "1", late_marking=True)
    after = normal[index]
    before = normal[index - 1]
    def display(queue):
        return " → ".join(queue) or "空队列"

    choices, key = _optionize(display(after["queue"]), [display(late[index]["queue"]),
                               display(after["queue"][::-1]), display(before["queue"])], Random(item.signature))
    description = (
        f"无向边 {'、'.join(f'{a}–{b}' for a, b in graph)}。从 1 开始 BFS，邻点按编号升序处理，入队即标记。"
        f"当前从队首到队尾是 {display(before['queue'])}。取出 {after['active']} 并处理其全部邻点后，队列是什么？"
    )
    late_options = [option for option, value in choices.items()
                    if value == display(late[index]["queue"])]
    return course.RuleQuestion(
        topic=BFS, field="duplicate_enqueue", practice_case="shared_neighbor",
        shape=checkpoint_structure(item.source), rule_id=item.rule_id, rule_version=item.rule_version,
        description=description, choices=choices, key=key,
        hint="从队首处理当前顶点。队里已有的顶点已标记，不能再次入队。",
        explanation=f"{after['text']} 此时队列是 {display(after['queue'])}。",
        misconception_answers=late_options,
        candidate_answers={option: "bfs.mark_on_dequeue" for option in late_options},
    )


def _bfs_connectivity(seen: set[str]) -> course.RuleQuestion | None:
    rows = generate_variants("section.6.3", 1, "next-practice:bfs-connectivity", method=BFS, excluded=seen, minimum=0)
    if not rows:
        return None
    item = rows[0]
    facts = item.source["instance"]
    size = facts["size"] + (int(item.signature[-1], 16) & 1)
    edges = [(str(a), str(b)) for a, b in facts["edges"]]
    order, _ = bfs_trace(edges, "1")
    connected = int(len(order) == size)
    description = (f"无向图共有 {size} 个顶点，编号 1 至 {size}。所有无向边为 "
                   f"{'、'.join(f'{a}–{b}' for a, b in edges)}。"
                   "从 1 开始做 BFS，能访问多少个顶点？图是否连通（连通填 1，不连通填 0）？")
    return _rule_question(item, topic=BFS, form="connectivity", case="reachable_count",
                          description=description, expected=[len(order), connected],
                          fields=["访问到的顶点数", "是否连通"],
                          explanation=f"从 1 到达的顶点是 {'、'.join(order)}，共 {len(order)} 个，图{'连通' if connected else '不连通'}。",
                          hint="先记录起点所在的连通分量，再与题面给出的总数比较。")


def _answer(values: dict, fields: list[str]) -> str:
    return ",".join(str(values[key]) for key in fields)


def _queue_alternatives(capacity: int, before: dict, after: dict, focus: str) -> list[tuple[dict, str]]:
    """为同一道队列题保留多个可观察错因；答案串在题面字段确定后再拼。"""
    if focus == "full_rejection":
        return [
            ({**before, "rear": (before["rear"] + 1) % capacity, "count": capacity + 1},
             "queue.updates_when_full"),
            ({**before, "rear": (before["rear"] + 1) % capacity, "count": capacity},
             "queue.full_rear_only"),
        ]
    if focus == "empty_rejection":
        return [
            ({**before, "front": (before["front"] + 1) % capacity, "count": -1},
             "queue.updates_when_empty"),
            ({**before, "front": (before["front"] + 1) % capacity, "count": 0},
             "queue.empty_front_only"),
        ]
    if focus == "wraparound":
        result = []
        if after["rear"] < before["rear"]:
            result.append(({**after, "rear": before["rear"] + 1}, "queue.rear_plus_one"))
        if after["front"] < before["front"]:
            result.append(({**after, "front": before["front"] + 1}, "queue.front_not_wrapped"))
        if after["count"] != before["count"]:
            result.append(({**after, "count": before["count"]}, "queue.count_ignored"))
        return result
    return []


def _queue_success(field: str, seen: set[str]) -> course.RuleQuestion | None:
    """一次成功操作后的单字段核对；用于区分 front/count/rear 未更新。"""
    field = field if field in {"front", "rear", "count"} else "count"

    def suitable(item) -> bool:
        facts = item.source["instance"]
        operations = [value for _, value in facts["operations"]]
        steps = circular_queue_trace(facts["capacity"], operations)
        prior = {"front": 0, "rear": 0, "count": 0}
        for step in steps:
            if (step["count"] != prior["count"] and step[field] != prior[field]
                    and (field != "rear" or step["rear"] < prior["rear"])):
                return True
            prior = step
        return False

    rows = generate_variants("queue.circular_counter", 1, f"next-practice:queue-state:{field}",
                             excluded=seen, suitable=suitable, minimum=0)
    if not rows:
        return None
    item = rows[0]
    facts = item.source["instance"]
    capacity = facts["capacity"]
    operations = [value for _, value in facts["operations"]]
    steps = circular_queue_trace(capacity, operations)
    prior = {"front": 0, "rear": 0, "count": 0}
    chosen = None
    for index, (operation, step) in enumerate(zip(operations, steps)):
        if (step["count"] != prior["count"] and step[field] != prior[field]
                and (field != "rear" or step["rear"] < prior["rear"])):
            chosen = (index, operation, step, prior)
            break
        prior = step
    if chosen is None:
        return None
    index, operation, after, before = chosen
    label = field
    description = (f"容量 {capacity} 的循环队列。操作前 front={before['front']}，rear={before['rear']}，"
                   f"count={before['count']}。第 {index + 1} 步执行"
                   f"{'出队' if operation is None else f'入队 {operation}'}，该操作成功。"
                   f"请填写操作后的 {label}。")
    candidate = {
        "front": "queue.front_not_updated",
        "rear": "queue.rear_not_wrapped",
        "count": "queue.count_not_updated",
    }[field]
    wrong = str(before[field])
    return _rule_question(item, topic=QUEUE, form="queue_trace", case="success_update",
                          description=description, expected=[after[field]], fields=[label],
                          explanation=f"{after.get('text', '')} 操作后 {label}={after[field]}。",
                          hint="先写出操作前的三个字段，再按成功操作更新。",
                          misconception_answers=[wrong], candidate_answers={wrong: candidate})


def _queue(focus: str, field: str, seen: set[str]) -> course.RuleQuestion | None:
    def trace(item):
        facts = item.source["instance"]
        capacity = facts["capacity"]
        operations = [value for _, value in facts["operations"]]
        steps = circular_queue_trace(capacity, operations)
        boundaries = queue_boundaries(capacity, operations, steps)
        for index, before in enumerate(steps[:-1], 1):
            if (operations[index] is not None and before["count"] < capacity
                    and before["front"] + before["count"] >= capacity):
                boundaries["insert_slot"] = index
                break
        return capacity, operations, steps, boundaries

    rows = generate_variants("queue.circular_counter", 1, f"next-practice:{focus}", excluded=seen,
                             suitable=lambda item: focus in trace(item)[-1], minimum=0)
    if not rows:
        return None
    item = rows[0]
    capacity, operations, steps, boundaries = trace(item)
    index = boundaries[focus]
    after = steps[index]
    before = steps[index - 1] if index else {"front": 0, "rear": 0, "count": 0}
    if focus == "insert_slot":
        description = (f"容量为 {capacity} 的循环队列中，队头在下标 {before['front']}，"
                       f"已有 {before['count']} 个元素。下标从 0 开始。下一次成功入队写入哪个下标？")
        alternative = queue_misconception_state(capacity, steps, index, focus)
        mistaken = [str(alternative["rear"])] if alternative else []
        candidates = {item: "queue.rear_plus_one" for item in mistaken}
        return _rule_question(item, topic=QUEUE, form=focus, case=focus, description=description,
                              expected=[before["rear"]], fields=["写入下标"], explanation=after["text"],
                              hint="从队头向后数当前占用的位置，下标超过数组末尾时回绕。",
                              misconception_answers=mistaken, candidate_answers=candidates)
    operation = "出队" if operations[index] is None else f"入队 {operations[index]}"
    fields = [field] if field else ["front", "rear", "count"]
    description = (
        f"固定容量的循环队列，容量 {capacity}。当前 front={before['front']}，rear={before['rear']}，"
        f"count={before['count']}。front 指向队头，rear 指向下一写入位置，下标从 0 开始。"
        f"队满或队空时相应的操作失败，状态保持原样。现在尝试{operation}，请填写操作后的状态。"
    )
    alternatives = _queue_alternatives(capacity, before, after, focus)
    expected_answer = _answer(after, fields)
    candidate_answers = {
        _answer(alternative, fields): candidate
        for alternative, candidate in alternatives
        if alternative and _answer(alternative, fields) != expected_answer
    }
    mistaken = list(candidate_answers)
    return _rule_question(item, topic=QUEUE, form=focus, case=focus, description=description,
                          explanation=f"{after['text']} front={after['front']}，rear={after['rear']}，count={after['count']}。",
                          expected=[after[key] for key in fields], fields=fields, hint=item.hint,
                          misconception_answers=mistaken, candidate_answers=candidate_answers)
