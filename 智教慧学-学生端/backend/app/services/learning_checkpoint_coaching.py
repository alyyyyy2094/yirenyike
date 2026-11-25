"""复算本人回执中已提交的算法检查值。"""
from dataclasses import dataclass
from random import Random

from app.services.learning_example_algorithms import circular_queue_trace, linear_probe_trace, quick_partition_trace
from app.services.learning_section_rules import _kmp_next


_RULES = {
    "queue.circular_counter.v1": "circular_queue",
    "section.4.1.v1": "kmp_next",
    "section.7.4.v1": "hash_probe",
}
CAPABILITY_METHODS = {
    "queue.circular_counter": "circular_queue",
    "section.4.1": "kmp_next",
    "section.7.4": "hash_probe",
}
CHECKED_ACTIONS = {
    "circular_queue": {"count": "推演循环队列的元素个数", "front": "推演循环队列的队头元素",
                       "contents": "推演循环队列的元素顺序"},
    "kmp_next": {"next": "按教材口径推导 KMP 的 next 数组"},
    "hash_probe": {"index": "推演线性探测的存储下标", "collisions": "计算线性探测的冲突次数"},
}
FOCUSED_PROOFS = {
    "front": ("front_slot", "推演循环队列的 front 下标"),
    "rear": ("rear_slot", "推演循环队列的 rear 下标"),
    "count": ("count", "推演循环队列的元素个数"),
    "wrap": ("index", "推演线性探测回绕后的存储下标"),
    "probe": ("index", "推演线性探测的存储下标"),
    "collisions": ("collisions", "计算线性探测的冲突次数"),
}


def checkpoint_shape(method, instance):
    if method == "hash_probe":
        return instance["size"], tuple(instance["keys"])
    return instance["capacity"], tuple(tuple(pair) for pair in instance["operations"])
_QUEUE_HINTS = {
    "front": "核对这次操作是否成功出队。只有成功出队才移动 front，到表尾后取模回绕。",
    "rear": "核对这次操作是否成功入队。只有成功入队才移动 rear，到表尾后取模回绕。",
    "count": "先判断操作有没有成功。成功入队才加 1，成功出队才减 1，跳过的操作不改 count。",
}
_QUICK_PARTITION_RULE = "section.8.3.quick_partition.v1"
_QUICK_INSTRUCTIONS = (
    "做一趟教材挖坑法划分。下标从 0 开始，保存首元素为枢轴，high 先从右往左扫描。"
    "若两指针直接相遇，首次写回的值就是枢轴。"
)
_QUICK_CHECKPOINTS = {
    "high_stop": ("第一次 high 停下的下标", "从右向左找第一个小于枢轴的数。若一直没找到，high 停在 low 的位置。"),
    "left_fill": ("下标 0 首次写回的值", "先确定 high 停在哪里，再看该位置的原值。两指针直接相遇时放回保存的枢轴。"),
    "pivot_index": ("枢轴最终归位的下标", "交替填左右两侧的空位，直到 low 和 high 相遇，再把保存的枢轴放回相遇位置。"),
}


@dataclass(frozen=True)
class CheckpointIssue:
    label: str
    skill: str
    observation: str
    hint: str
    selected: str
    position: int | None = None
    expected: int | None = None


def checkpoint_method(content):
    source = (content or {}).get("source") or {}
    if source.get("kind") == "verified_variant" and source.get("rule_version") == "v1":
        if source.get("rule_id") == _QUICK_PARTITION_RULE and content.get("quick_partition_practice"):
            return "quick_partition"
        return _RULES.get(source.get("rule_id"))
    return None


def _choice(content, key):
    return content["question_options"][key]


def _queue_issue(content, answer, instance):
    exercise = content.get("external_exercise") or {}
    operations = [value for _, value in instance["operations"]]
    trace = circular_queue_trace(instance["capacity"], operations)
    if exercise.get("form") != "circular_trace":
        selected = _choice(content, answer)
        last = trace[-1]
        values = [last["slots"][(last["front"] + i) % instance["capacity"]] for i in range(last["count"])]
        reference = {"count": str(last["count"]), "front": str(values[0]) if values else "空",
                     "contents": " ".join(map(str, values)) or "空"}
        if _choice(content, content["question_answer"]) != reference[instance["ask"]]:
            raise ValueError("冻结队列答案与复算不一致")
        skill = "count" if instance["ask"] == "count" else "front"
        return CheckpointIssue("循环队列最终状态", skill,
                               f"你选的最终结果是「{selected}」。这次只提交了最终结果，无法定位具体哪个操作。",
                               _QUEUE_HINTS[skill], selected)
    if exercise["capacity"] != instance["capacity"] or exercise["operations"] != operations:
        raise ValueError("冻结操作与规则实例不一致")
    checks = [(number, field, trace[number - 1][field]) for number in exercise["checkpoints"]
              for field in _QUEUE_HINTS]
    values = [int(value) for value in answer.split(",")]
    expected = ",".join(str(value) for _, _, value in checks)
    labels = [f"第 {number} 步 {field}" for number, field, _ in checks]
    if (expected != content["question_answer"] or labels != content["answer_fields"]
            or len(values) != len(checks)):
        raise ValueError("冻结检查值不一致")
    for (number, field, expected), chosen in zip(checks, values):
        if chosen != expected:
            label = f"第 {number} 步 {field}"
            return CheckpointIssue(label, field, f"首个有偏差的已提交检查值是{label}，你填了 {chosen}。",
                                   _QUEUE_HINTS[field], str(chosen), number, expected)
    return None


def _kmp_issue(content, answer, instance):
    selected = _choice(content, answer)
    expected = _kmp_next(instance["pattern"])
    if list(map(int, _choice(content, content["question_answer"]).split())) != expected:
        raise ValueError("冻结 next 参考值不一致")
    try:
        chosen = [int(value) for value in selected.split()]
    except ValueError:
        chosen = []
    hint = "先只看这个下标之前的字符，找最长相等的真前缀与真后缀，再转成教材的 next 值。"
    if len(chosen) != len(expected):
        return CheckpointIssue("KMP next 数组", "border", "你选的结果无法逐项核对。", hint, selected)
    offset = chosen == [0, *(value - 1 for value in expected[1:])]
    for index, (seen, value) in enumerate(zip(chosen, expected), 1):
        if seen != value:
            label = f"next[{index}]"
            if index == 1:
                hint = "先核对教材约定的起算下标和首项，再从第二项开始推递推关系。"
            elif offset:
                hint = "你选的数组与各前后缀长度一致。对照教材，看看长度怎样换算成下次比较的位置。"
            return CheckpointIssue(label, "offset" if offset or index == 1 else "border",
                                   f"所选数组首次在 {label} 出现偏差，这一项填的是 {seen}。",
                                   hint, str(seen), index, value)
    return None


def hash_checkpoint_fields(size, keys):
    paths = linear_probe_trace(size, keys)
    return [f"插入 {key} 的下标" for key in keys], [path[-1] for path in paths], paths


def _hash_issue(content, answer, instance):
    size, keys = instance["size"], instance["keys"]
    labels, expected, paths = hash_checkpoint_fields(size, keys)
    hint = "从 H(key) 开始，遇到已占位就探查下一格，直到找到空位。"
    if content.get("answer_fields") != labels:
        selected = _choice(content, answer)
        count = instance["ask"] == "collisions"
        reference = sum(len(path) - 1 for path in paths) if count else expected[keys.index(instance["target"])]
        if _choice(content, content["question_answer"]) != str(reference):
            raise ValueError("冻结哈希答案与复算不一致")
        if count:
            hint = "只有试探到已经占用的格子才记一次冲突，找到空位的那一次不计。"
        return CheckpointIssue("线性探测冲突次数" if count else "线性探测最终下标",
                               "collisions" if count else "probe",
                               f"你选的结果是 {selected}。这次只提交了最终结果，无法定位哪次插入错了。", hint, selected)
    values = [int(value) for value in answer.split(",")]
    if ",".join(map(str, expected)) != content["question_answer"] or len(values) != len(expected):
        raise ValueError("冻结下标与线性探测复算不一致")
    for index, (seen, value) in enumerate(zip(values, expected)):
        if seen != value:
            path = paths[index]
            wraps = any(right < left for left, right in zip(path, path[1:]))
            if wraps:
                hint = "这个关键字的探测会越过表尾。试着用「(当前下标 + 1) mod 表长」继续。"
            return CheckpointIssue(labels[index], "wrap" if wraps else "probe",
                                   f"第 {index + 1} 次插入关键字 {keys[index]} 首次出现偏差。你填了下标 {seen}。",
                                   hint, str(seen), index + 1, value)
    return None


def _quick_values(trace):
    return (trace[0].get("high", 0), trace[0]["array"][0], trace[-1]["pivot_position"])


def _quick_stem(values):
    return f"数组 [{', '.join(map(str, values))}]。{_QUICK_INSTRUCTIONS}"


def adapt_quick_partition_practice(content: dict) -> None:
    instance = content["source"]["instance"]
    values = instance["values"]
    trace = quick_partition_trace(values)
    if trace[-1]["array"] != instance["result"]:
        raise ValueError("快排检查点与正式规则的最终序列不一致")
    content.update(
        question_description=_quick_stem(values),
        question_type="Fill_blanks", question_options={}, field_input="integer",
        answer_fields=[label for label, _ in _QUICK_CHECKPOINTS.values()],
        question_answer=",".join(map(str, _quick_values(trace))),
        question_explanation="\n\n".join(step["text"] for step in trace),
        hint="先保存首元素和左右下标。按 high、low 的顺序推演，最后在两指针相遇处放回枢轴。",
        quick_partition_practice={"values": list(values), "instructions": _QUICK_INSTRUCTIONS},
    )


def _quick_partition_issue(content, answer, instance):
    trace = quick_partition_trace(instance["values"])
    expected_values = _quick_values(trace)
    values = [int(value) for value in answer.split(",")]
    if (instance["values"] != content["quick_partition_practice"]["values"]
            or trace[-1]["array"] != instance["result"] or len(values) != len(expected_values)
            or [label for label, _ in _QUICK_CHECKPOINTS.values()] != content["answer_fields"]
            or ",".join(map(str, expected_values)) != content["question_answer"]):
        raise ValueError("冻结快排题面或答案与复算不一致")
    for position, (skill, chosen, expected) in enumerate(zip(_QUICK_CHECKPOINTS, values, expected_values), 1):
        if chosen != expected:
            label, hint = _QUICK_CHECKPOINTS[skill]
            return CheckpointIssue(label, skill, f"首个有偏差的检查值是「{label}」，你填了 {chosen}。",
                                   hint, str(chosen), position, expected)
    return None


def focused_check(method, instance, skill):
    """在同一正式规则实例上选定可验证原检查点的题面和参考值。"""
    if method == "circular_queue" and skill in _QUEUE_HINTS:
        operations = [value for _, value in instance["operations"]]
        capacity = instance["capacity"]
        trace = circular_queue_trace(capacity, operations)
        last = trace[-1]
        moves = "、".join("出队" if value is None else f"入队 {value}" for value in operations)
        stem = (f"容量 {capacity}，从空队列开始。队满跳过入队，队空跳过出队。front 指向队头，rear 指向下一写入位置。"
                f"依次执行 {moves}。填写执行完后的 {skill}。")
        return stem, skill, last[skill], _QUEUE_HINTS[skill]
    if method == "hash_probe" and skill in ("wrap", "probe", "collisions"):
        size, keys = instance["size"], instance["keys"]
        paths = linear_probe_trace(size, keys)
        stem = f"哈希表长度 {size}，从空表开始，H(key)=key mod {size}，依次线性探测插入 {', '.join(map(str, keys))}。"
        if skill == "collisions":
            hint = "每探测到一个已占用位置，就记一次冲突。"
            return stem + "填写冲突总次数。", "冲突次数", sum(len(path) - 1 for path in paths), hint
        for key, path in zip(keys, paths):
            if len(path) > 1 and (skill == "probe" or 0 in path[1:]):
                hint = "遇到占用时按「(当前下标 + 1) mod 表长」继续。"
                return stem + f"填写关键字 {key} 最终写入的下标。", f"插入 {key} 的下标", path[-1], hint
    return None


def checkpoint_issue(content, answer):
    method = checkpoint_method(content)
    if not method:
        return None
    functions = {
        "circular_queue": _queue_issue, "kmp_next": _kmp_issue, "hash_probe": _hash_issue,
        "quick_partition": _quick_partition_issue,
    }
    try:
        instance = content["source"]["instance"]
        if skill := content.get("checkpoint_skill"):
            _, label, expected, hint = focused_check(method, instance, skill)
            chosen = int(answer)
            if str(expected) == content["question_answer"] and chosen != expected:
                return CheckpointIssue(label, skill, f"你填的「{label}」是 {chosen}，与题面复算不一致。",
                                       hint, str(chosen), expected=expected)
            return None
        return functions[method](content, answer, instance)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        # 题面、答案或规则实例缺失时，旧回执仍可读，具体错因不参与判定。
        return None


def _checkpoint_question(method, skill, rng):
    if method == "circular_queue":
        # 正式规则容量为 5～9；自测使用容量 3，并安排回绕或跳过操作。
        values = rng.sample(range(1, 10), 4)
        a, b, c, d = values
        operations = ([a, b, None, None, None, c, d, a, b] if skill == "count"
                      else [a, b, c, None, None, d, a, None] if skill == "front"
                      else [a, b, c, None, d, None, a, None, b])
        steps = circular_queue_trace(3, operations)
        moves = "、".join("出队" if value is None else f"入队 {value}" for value in operations)
        return (f"容量 3，从空队列开始，队空或队满时跳过对应操作。"
                f"依次{moves}。最后的 {skill} 是多少？", steps[-1][skill], range(4 if skill == "count" else 3))
    if method == "kmp_next":
        # 正式 next 题的模式串为 3～6 个字符；预览使用更长的不同结构。
        a, b, c = rng.sample("ABCDE", 3)
        pattern = f"{a}{b}{a}{b}{c}{a}{b}"
        index = rng.choice((4, 5)) if skill == "offset" else rng.choice((5, 6, 7))
        return (f"模式串 {pattern}，按教材口径从 1 开始且 next[1]=0。next[{index}] 是多少？",
                _kmp_next(pattern)[index - 1], range(7))
    if method == "quick_partition":
        # 正式题有 6～8 个元素；自测用更短的数组，只核对刚才出错的一项。
        values = rng.sample(range(10, 90), 5)
        index = tuple(_QUICK_CHECKPOINTS).index(skill)
        expected = _quick_values(quick_partition_trace(values))[index]
        choices = values if skill == "left_fill" else range(len(values))
        return f"{_quick_stem(values)} 请选择「{_QUICK_CHECKPOINTS[skill][0]}」。", expected, choices
    size = 5
    first = rng.randint(1, 7) * size + (3 if skill == "probe" else 4)
    keys = [first, first + size, first + 2 * size]
    paths = linear_probe_trace(size, keys)
    stem = f"表长 {size}，H(key)=key mod {size}，从空表依次线性探测插入 {', '.join(map(str, keys))}。"
    if skill == "collisions":
        return stem + "共发生几次冲突？", sum(len(path) - 1 for path in paths), range(7)
    index = 1 if skill == "wrap" else rng.choice((1, 2))
    return stem + f"关键字 {keys[index]} 最终插入哪个下标？", paths[index][-1], range(size)


def checkpoint_preview(method, issue, seed):
    rng = Random(f"checkpoint-coaching.v1:{seed}")
    question, answer, range_of_options = _checkpoint_question(method, issue.skill, rng)
    alternatives = [value for value in range_of_options if value != answer]
    choices = [answer, *rng.sample(alternatives, min(3, len(alternatives)))]
    rng.shuffle(choices)
    options = [{"value": key, "text": str(value)} for key, value in zip("ABCD", choices)]
    hint = ("先写下所求下标之前的字符串，检查最长相等的真前后缀，再按教材口径换算。"
            if method == "kmp_next" else issue.hint)
    return {"question": question, "options": options}, hint, "ABCD"[choices.index(answer)]
