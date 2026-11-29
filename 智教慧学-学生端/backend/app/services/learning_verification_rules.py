"""全章节通用任务的三个可复算验证规则族（Phase 3）。

答案由程序模拟/计算，兼容单选和确定性填空。
每个实例带结构签名，供 learning_resources 的 variant_id 与曝光去重使用。
不调用模型，不为单个样例手写固定题包。
"""
from __future__ import annotations

import hashlib
import heapq
import json
import random
from collections.abc import Callable
from dataclasses import dataclass

from app.services.learning_example_algorithms import circular_queue_trace

@dataclass(frozen=True)
class VerificationInstance:
    rule_id: str
    rule_version: str
    capability_id: str
    signature: str
    description: str
    options: dict[str, str]
    answer: str
    explanation: str
    hint: str
    difficulty: int
    source: dict
    answer_fields: tuple[str, ...] = ()
    diagram: dict | None = None


def _sig(value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _distinct_values(correct, candidates, count: int = 3) -> list[str]:
    """本模块独立去重，避免和 learning_section_rules 形成导入环。"""
    result: list[str] = []
    correct_text = str(correct)
    for value in candidates:
        text = str(value)
        if text != correct_text and text not in result:
            result.append(text)
        if len(result) >= count:
            break
    fill = [str(index) for index in range(0, 60)]
    while len(result) < count:
        for value in fill:
            if value != correct_text and value not in result:
                result.append(value)
                break
    return result


def _optionize(correct, distractors, rng: random.Random) -> tuple[dict[str, str], str]:
    values: list[str] = []
    for value in [correct, *distractors]:
        text = str(value)
        if text not in values:
            values.append(text)
    fill = [str(i) for i in range(0, 40)]
    while len(values) < 4:
        for candidate in fill:
            if candidate not in values:
                values.append(candidate)
                break
    values = values[:4]
    rng.shuffle(values)
    options = {letter: value for letter, value in zip("ABCD", values)}
    answer = next(letter for letter, value in options.items() if value == str(correct))
    return options, answer


# ---------- 循环队列计数器 ----------

def _queue_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(seed)
    capacity = rng.randint(5, 9)
    operations = []
    for _ in range(rng.randint(8, 12)):
        if rng.random() < 0.55:
            operations.append(("enqueue", rng.randint(1, 9)))
        else:
            operations.append(("dequeue", None))

    steps = circular_queue_trace(capacity, [value for _, value in operations])
    last = steps[-1]
    queue, front, rear, count = (last[key] for key in ("slots", "front", "rear", "count"))

    ask = rng.choice(["count", "front", "contents"])
    enqueued_values = [value for action, value in operations if action == "enqueue"]
    if ask == "count":
        correct = count
        question = "执行完后，队列中元素个数（count）是多少？"
        attempted_balance = sum(1 if action == "enqueue" else -1 for action, _ in operations)
        distractors = [value for value in (attempted_balance, count - 1, count + 1, capacity)
                       if 0 <= value <= capacity]
        explanation = f"count 初值为 0，每次成功入队加 1、成功出队减 1，最终 count={count}。"
    elif ask == "front":
        correct = queue[front] if count else "空"
        question = "执行完后，队头元素是什么？"
        distractors = [value for value in (queue[(front + 1) % capacity], queue[(front - 1) % capacity])
                       if value is not None]
        distractors.extend(["空", *enqueued_values])
        explanation = f"front 指向下标 {front}，当前队头为 {correct}；count={count}。"
    else:
        values = [queue[(front + i) % capacity] for i in range(count)] if count else []
        correct = " ".join(str(v) for v in values) if values else "空"
        question = "执行完后，从队头到队尾的元素序列是什么？"
        if values:
            distractors = [
                " ".join(str(v) for v in reversed(values)),
                " ".join(str(v) for v in values[1:] + values[:1]),
                " ".join(str(v) for v in values[-1:] + values[:-1]),
                "空",
                "队头 队尾",
            ]
        else:
            distractors = enqueued_values
        explanation = f"从 front 起按环形下标读取 count={count} 个元素，序列为 {correct}。"

    ops_text = "；".join(
        f"{index + 1}) 入队 {value}" if action == "enqueue" else f"{index + 1}) 出队"
        for index, (action, value) in enumerate(operations)
    )
    description = (
        f"循环队列容量 M={capacity}，初始 front=rear=count=0。front 指向队头，rear 指向下一入队位置，"
        f"下标对 M 取模。队满时跳过入队，队空时跳过出队。依次执行：{ops_text}。{question}"
    )
    options, answer = _optionize(correct, distractors, rng)
    signature = _sig({"capacity": capacity, "operations": operations, "ask": ask, "answer": correct})
    return VerificationInstance(
        rule_id="queue.circular_counter.v1",
        rule_version="v1",
        capability_id="queue.circular_counter",
        signature=signature,
        description=description,
        options=options,
        answer=answer,
        explanation=explanation,
        hint="按操作顺序逐步模拟 count 和 front/rear，注意入队先判满、出队先判空。",
        difficulty=difficulty,
        source={
            "kind": "verified_variant",
            "rule_id": "queue.circular_counter.v1",
            "rule_version": "v1",
            "instance": {
                "capacity": capacity,
                "operations": operations,
                "ask": ask,
                "front": front,
                "rear": rear,
                "count": count,
            },
        },
    )


# ---------- 哈夫曼 WPL ----------

def _huffman_merge(weights: list[int]) -> tuple[int, tuple[tuple[int, int], ...]]:
    heap = [(weight, index) for index, weight in enumerate(weights)]
    heapq.heapify(heap)
    sequence = len(weights)
    merges: list[tuple[int, int]] = []
    wpl = 0
    while len(heap) > 1:
        left, _ = heapq.heappop(heap)
        right, _ = heapq.heappop(heap)
        merges.append((left, right))
        wpl += left + right
        heapq.heappush(heap, (left + right, sequence))
        sequence += 1
    return wpl, tuple(merges)


def _huffman_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(seed)
    weights = [rng.randint(1, 20) for _ in range(rng.randint(4, 8))]
    wpl, merges = _huffman_merge(weights)
    ask = "wpl" if rng.randrange(2) == 0 else "first_merge"
    merge_text = "、".join(f"{a}+{b}={a + b}" for a, b in merges)
    if ask == "first_merge":
        left, right = merges[0]
        correct = f"{left}+{right}={left + right}"
        others = [f"{a}+{b}={a + b}" for a, b in merges[1:]]
        distractors = _distinct_values(correct, others + [
            f"{weights[0]}+{weights[-1]}={weights[0] + weights[-1]}",
            f"{left}+{right}={left + right + 1}",
        ], 3)
        description = (
            f"给定权值 {{{', '.join(str(w) for w in weights)}}}，构造哈夫曼树"
            f"（每次合并权值最小的两棵树）。第一次合并的两棵树及其新权值是？"
        )
        explanation = f"第一轮取最小的 {left} 和 {right} 合并，得到新结点 {left + right}；后续合并还有 {merge_text}。"
    else:
        correct = wpl
        distractors = [
            2 * len(weights) - 1,
            sum(weights),
            2 * sum(weights),
            wpl - 1,
            wpl + 1,
            wpl + weights[0],
        ]
        description = (
            f"给定权值 {{{', '.join(str(w) for w in weights)}}}，构造哈夫曼树"
            f"（每次合并权值最小的两棵树）。其带权路径长度 WPL 为？"
        )
        explanation = f"合并过程：{merge_text}；WPL 等于每次合并新结点权值之和 = {wpl}。"
    options, answer = _optionize(correct, distractors, rng)
    signature = _sig({"weights": sorted(weights), "merges": merges, "wpl": wpl, "ask": ask})
    return VerificationInstance(
        rule_id="tree.huffman_wpl.v1",
        rule_version="v1",
        capability_id="tree.huffman_wpl",
        signature=signature,
        description=description,
        options=options,
        answer=answer,
        explanation=explanation,
        hint="WPL 等于所有合并产生的新结点权值之和；权值小的先合并。",
        difficulty=difficulty,
        source={
            "kind": "verified_variant",
            "rule_id": "tree.huffman_wpl.v1",
            "rule_version": "v1",
            "instance": {"weights": weights, "merges": merges, "wpl": wpl, "ask": ask},
        },
    )


# ---------- 折半查找失败退出边界 ----------

def _binary_exit(array: list[int], target: int) -> tuple[int, int, list[tuple[int, int, int, int]], bool]:
    low, high = 0, len(array) - 1
    steps = []
    while low <= high:
        mid = (low + high) // 2
        steps.append((low, high, mid, array[mid]))
        if array[mid] == target:
            return low, high, steps, True
        if array[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return low, high, steps, False


def _binary_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(seed)
    size = rng.randint(5, 9)
    array = sorted(rng.sample(range(1, 40), size))
    missing = [value for value in range(array[0] - 1, array[-1] + 2) if value not in array]
    target = rng.choice(missing)
    low, high, steps, found = _binary_exit(array, target)
    if found:
        raise ValueError("折半查找失败边界规则不能生成命中目标")
    ask = "exit" if rng.randrange(2) == 0 else "comparisons"
    step_text = "；".join(f"low={lo}, high={hi}, mid={mid}, a[mid]={value}" for lo, hi, mid, value in steps)
    if ask == "comparisons":
        correct = len(steps)
        distractors = _distinct_values(correct, [correct - 1, correct + 1, len(array), len(array) - 1], 3)
        description = (
            f"有序表 [{', '.join(str(v) for v in array)}]，用闭区间折半查找 target={target}。"
            "查找失败退出前，共比较了多少次？"
        )
        explanation = f"过程：{step_text}；共比较 {correct} 次后区间为空。"
    else:
        correct = f"low={low}, high={high}"
        distractors = [
            f"low={low - 1}, high={high + 1}",
            f"low={low + 1}, high={high - 1}",
            f"low={high}, high={low}",
            f"low={low}, high={high + 1}",
            "low=high",
        ]
        description = (
            f"有序表 [{', '.join(str(v) for v in array)}]，用闭区间折半查找 target={target}。"
            f"查找失败退出时 low/high 分别是？"
        )
        explanation = f"闭区间循环 low<=high；过程：{step_text}；退出时 low={low}、high={high}。"
    options, answer = _optionize(correct, distractors, rng)
    signature = _sig({"array": array, "target": target, "low": low, "high": high, "ask": ask})
    return VerificationInstance(
        rule_id="search.binary_exit.v1",
        rule_version="v1",
        capability_id="search.binary_exit",
        signature=signature,
        description=description,
        options=options,
        answer=answer,
        explanation=explanation,
        hint="每次比较后移动 low 或 high；循环条件是 low<=high，退出时 low 比 high 大 1。",
        difficulty=difficulty,
        source={
            "kind": "verified_variant",
            "rule_id": "search.binary_exit.v1",
            "rule_version": "v1",
            "instance": {"array": array, "target": target, "low": low, "high": high,
                         "steps": steps, "ask": ask},
        },
    )


_RULES = {
    "queue.circular_counter": ("queue.circular_counter.v1", "v1", _queue_instance),
    "tree.huffman_wpl": ("tree.huffman_wpl.v1", "v1", _huffman_instance),
    "search.binary_exit": ("search.binary_exit.v1", "v1", _binary_instance),
}


def _all_rules() -> dict[str, tuple[str, str, callable]]:
    """延迟合并小节规则，避免模块导入环。"""
    from app.services.learning_section_rules import SECTION_RULES
    from app.services.learning_focus_rules import FOCUS_RULES
    return {**_RULES, **SECTION_RULES, **FOCUS_RULES}


def has_verification_rule(capability_id: str | None) -> bool:
    return bool(capability_id) and capability_id in _all_rules()


def rule_meta(capability_id: str) -> tuple[str, str]:
    rule_id, version, _ = _all_rules()[capability_id]
    return rule_id, version


def method_rule_id(capability_id: str, method: str) -> str | None:
    from app.services.learning_goal_focus import METHOD_CAPABILITIES
    from app.services.learning_section_rules import METHOD_RULES
    if METHOD_CAPABILITIES.get(method) != capability_id:
        return None
    return METHOD_RULES[method][0] if method in METHOD_RULES else rule_meta(capability_id)[0]


def generate_variants(capability_id: str, count: int, seed_prefix: str,
                      method: str | None = None, *,
                      excluded: set[str] | None = None, minimum: int | None = None,
                      suitable: Callable[[VerificationInstance], bool] | None = None) -> list[VerificationInstance]:
    """生成至少 count 个结构签名不同的实例；同一 seed_prefix 可复现。"""
    rules = _all_rules()
    if capability_id not in rules:
        raise ValueError(f"没有验证规则：{capability_id}")
    _, _, generator = rules[capability_id]
    if method:
        from app.services.learning_section_rules import METHOD_RULES
        if not method_rule_id(capability_id, method):
            raise ValueError("方法与审核能力不一致")
        if method in METHOD_RULES:
            generator = METHOD_RULES[method][1]
    result: list[VerificationInstance] = []
    seen = {value.removeprefix("rule:") for value in (excluded or ())}
    seen_shapes = {value for value in seen if value.startswith(("runtime-bfs:", "pilot-quick:", "circular-ops:"))}
    distinct_structures = capability_id == "queue.circular_counter" or method == "bfs"
    for index in range(max(count * (64 if suitable else 24 if excluded else 12 if method else 5), 10)):
        instance = generator(f"{seed_prefix}:{index}", 2 if index % 3 else 3)
        if method and instance.source.get("instance", {}).get("method") != method:
            continue
        if instance.signature in seen:
            continue
        shape = checkpoint_structure(instance.source) if seen_shapes or distinct_structures else None
        if shape and shape in seen_shapes:
            continue
        if suitable and not suitable(instance):
            continue
        seen.add(instance.signature)
        if shape and distinct_structures:
            seen_shapes.add(shape)
        result.append(instance)
        if len(result) >= count:
            break
    if len(result) < (count if minimum is None else minimum):
        raise ValueError("可生成的验证变式不足")
    return result


def checkpoint_structure(source: dict | None, *, include_quick: bool = True) -> str | None:
    """同一根图或同一队列操作形状换问法后仍计为已见。"""
    instance = (source or {}).get("instance") or {}
    if (source or {}).get("rule_id") == "queue.circular_counter.v1" and instance.get("operations"):
        operations = "".join("+" if action == "enqueue" else "-" for action, _ in instance["operations"])
        return f"circular-ops:{instance['capacity']}:{operations}"
    method = instance.get("method")
    if method != "bfs" and not (include_quick and method == "quick_partition"):
        return None
    from app.services.teaching_runtime.p4.pilot import source_shape

    return source_shape(instance, method)


def exposed_checkpoint_structure(source: dict | None, seen: set[str]) -> bool:
    return bool(seen) and checkpoint_structure(source) in seen


def instance_content(instance: VerificationInstance) -> dict:
    content = {
        "question_description": instance.description,
        "question_options": instance.options,
        "question_answer": instance.answer,
        "question_type": "single_choice",
        "question_explanation": instance.explanation,
        "hint": instance.hint,
        "variant_id": f"rule:{instance.signature}",
        "source": instance.source,
    }
    if instance.answer_fields:
        content.update(question_type="Fill_blanks", question_options={},
                       answer_fields=list(instance.answer_fields))
    if instance.diagram:
        content["diagram"] = instance.diagram
    return content
