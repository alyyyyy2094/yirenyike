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
# 树遍历、Floyd/Prim 和排序的检查点统一按规则族识别，不复制题包。
_SEQUENCE_RULES = {
    "section.5.3.v1": "tree_order",
    "section.5.3.preorder.v1": "tree_order",
    "section.5.3.inorder.v1": "tree_order",
    "section.5.3.postorder.v1": "tree_order",
    "section.5.3.levelorder.v1": "tree_order",
    "section.8.2.v1": "sequence",
    "section.8.2.shell_sort.v1": "sequence",
    "section.8.3.v1": "sequence",
    "section.8.4.v1": "sequence",
    "section.8.4.heap_sort.v1": "sequence",
    "section.8.5.v1": "sequence",
    "section.8.5.merge_sort.v1": "sequence",
    "section.8.6.v1": "sequence",
    "section.8.6.radix_sort.v1": "sequence",
}
_FLOYD_RULES = {"section.6.5.floyd.v1", "section.6.5.floyd_each.v1"}
_PRIM_RULES = {"section.6.4.prim.v1"}
_DOUBLY_RULES = {
    "section.2.4.v1",
    "section.2.4.doubly_insert.v1",
    "section.2.4.doubly_delete.v1",
    "section.2.4.doubly_links.v1",
}
_LINKED_RULES = {"section.2.3.v1"}
_STACK_RULES = {"section.3.1.v1"}
_THREADED_RULES = {"section.5.3.threaded_inorder.v1"}
_STABILITY_RULES = {"section.8.1.v1"}
_SORT_RULES = {
    "section.8.2.v1",
    "section.8.2.shell_sort.v1",
    "section.8.3.v1",
    "section.8.4.v1",
    "section.8.4.heap_sort.v1",
    "section.8.5.v1",
    "section.8.5.merge_sort.v1",
    "section.8.6.v1",
    "section.8.6.radix_sort.v1",
}
_TREE_LABELS = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}
_TREE_DETAIL = {
    "pre": "先访问当前节点，再进入左子树，最后右子树。",
    "in": "递归中序要先走完当前节点的左子树，返回后才访问当前节点，接着走右子树。",
    "post": "先走完左子树和右子树，最后访问当前节点。",
    "level": "按层从左到右访问。",
}
CAPABILITY_METHODS = {
    "queue.circular_counter": "circular_queue",
    "section.4.1": "kmp_next",
    "section.7.4": "hash_probe",
}


def checkpoint_rule_ids() -> frozenset[str]:
    """返回已有检查点复算的规则 ID；供覆盖矩阵和审计脚本只读消费。"""
    return frozenset().union(
        _RULES, _SEQUENCE_RULES, _FLOYD_RULES, _PRIM_RULES, _DOUBLY_RULES,
        _LINKED_RULES, _STACK_RULES, _THREADED_RULES, _STABILITY_RULES, _SORT_RULES,
    )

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
    if method == "doubly_pointer":
        return (tuple(instance.get("nodes") or ()), tuple(instance.get("operations") or ()),
                instance.get("method"), instance.get("ask"))
    if method == "linked_insert":
        return tuple(instance.get("values") or ()), instance.get("method"), instance.get("ask")
    if method == "stack_ops":
        return tuple(tuple(item) for item in instance.get("operations") or ()), instance.get("ask")
    if method == "threaded_inorder":
        return instance.get("tree"), instance.get("node"), instance.get("ask")
    if method == "sort_trace":
        return (tuple(instance.get("values") or ()), instance.get("mode"), instance.get("passes"),
                instance.get("gap"), instance.get("pass_index"), instance.get("method"),
                tuple(instance.get("left") or ()), tuple(instance.get("right") or ()),
                instance.get("ask"))
    if method == "sort_stability":
        return instance.get("target"), instance.get("ask")
    if method == "tree_order":
        return instance.get("tree"), instance.get("mode")
    if method == "floyd":
        return instance.get("initial"), tuple(tuple(row) for row in instance.get("rounds") or ())
    if method == "prim":
        return tuple(instance.get("edges") or ())
    if method == "sequence":
        if "left" in instance and "right" in instance:
            return tuple(instance["left"]), tuple(instance["right"])
        return tuple(instance.get("values") or instance.get("result") or ())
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
    expected: int | str | None = None


def checkpoint_method(content):
    source = (content or {}).get("source") or {}
    if source.get("kind") != "verified_variant" or source.get("rule_version") != "v1":
        return None
    rule_id = source.get("rule_id")
    if rule_id == _QUICK_PARTITION_RULE and content.get("quick_partition_practice"):
        return "quick_partition"
    if method := _RULES.get(rule_id):
        return method
    if rule_id in _FLOYD_RULES:
        return "floyd"
    if rule_id in _PRIM_RULES:
        return "prim"
    if rule_id in _DOUBLY_RULES:
        return "doubly_pointer"
    if rule_id in _LINKED_RULES:
        return "linked_insert"
    if rule_id in _STACK_RULES:
        return "stack_ops"
    if rule_id in _THREADED_RULES:
        return "threaded_inorder"
    if rule_id in _STABILITY_RULES:
        return "sort_stability"
    if rule_id in _SORT_RULES:
        return "sort_trace"
    return _SEQUENCE_RULES.get(rule_id)


def _choice(content, key):
    return content["question_options"][key]


def _answer_text(content, answer):
    """把选项字母还原为文本；填空或旧回执保持原值。"""
    options = content.get("question_options") or {}
    if isinstance(options, dict) and answer in options:
        return str(options[answer])
    return str(answer or "")


def _sequence_hint(content):
    source = content.get("source") or {}
    rule_id = str(source.get("rule_id") or "")
    instance = source.get("instance") or {}
    if rule_id.startswith("section.5.3"):
        mode = str(instance.get("mode") or "in")
        order = {"pre": "根左右", "in": "左根右", "post": "左右根",
                 "level": "逐层从左到右"}.get(mode, "按遍历顺序")
        return f"{_TREE_LABELS.get(mode, '遍历')}规则：{order}。先按子树整体核对，再看空子树返回。"
    if rule_id == "section.8.2.shell_sort.v1":
        return "按当前增量 d 分组，每组做插入排序；只在本组内向前比较，跨组不交换。"
    if rule_id == "section.8.2.v1":
        return "直接插入排序第 i 趟把当前元素插入前面已排序部分的正确位置，未处理部分保持原序。"
    if rule_id == "section.8.3.v1":
        return "冒泡排序相邻比较，逆序交换；一趟至少把一个最大值送到未排序区末尾。"
    if rule_id == "section.8.4.heap_sort.v1":
        return "建堆从最后一个非叶结点开始向下调整；第一趟交换堆顶与末尾后，只调整剩余堆。"
    if rule_id == "section.8.4.v1":
        return "简单选择排序每趟在未排序区选最小元素，与未排序区首位交换一次。"
    if rule_id in ("section.8.5.v1", "section.8.5.merge_sort.v1"):
        return "归并时每次取两段当前较小者；整趟基于上一趟的结果，不重排已有序段内部。"
    if rule_id in ("section.8.6.v1", "section.8.6.radix_sort.v1"):
        return "基数排序按当前位分配再收集，保持上一趟的相对顺序；注意低位先排。"
    return "从第一个不一致的位置开始，按算法每一步重新核对，不要只看最终结果。"


def _sequence_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = _sequence_hint(content)
    tree = str((content.get("source") or {}).get("rule_id") or "").startswith("section.5.3")
    if tree:
        hint = f"{hint} {_TREE_DETAIL.get(str(instance.get('mode') or 'in'), '')}".strip()
    if instance.get("ask") == "kth":
        kth = instance.get("kth")
        label = f"第 {kth} 个访问结点"
        return CheckpointIssue(
            label, "seq:0", f"你选的是 {selected}，不是{label}。", hint, selected,
            position=kth, expected=expected,
        )
    if instance.get("ask") == "comparisons":
        return CheckpointIssue("比较次数", "comparisons", f"你填了 {selected} 次，需要核对比较过程。",
                               hint, selected, expected=expected)
    wanted = expected.split()
    chosen = selected.split()
    if len(wanted) != len(chosen):
        return CheckpointIssue(
            "完整序列", "sequence", f"你提交的是「{selected}」，与复算结果长度不同。",
            hint, selected, expected=expected,
        )
    for index, (want, seen) in enumerate(zip(wanted, chosen)):
        if want != seen:
            label = f"第 {index + 1} 个访问结点" if tree else f"第 {index + 1} 个元素"
            return CheckpointIssue(
                label, f"seq:{index}", f"首个不一致的是{label}，你填了 {seen}。",
                hint, seen, index + 1, want,
            )
    return None


def _matrix_cells(text):
    rows = [row.strip() for row in str(text or "").split("/")]
    return [[cell for cell in row.split() if cell] for row in rows]


def _floyd_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = "Floyd 每轮都基于上一轮矩阵，逐格比较 D[i,j] 与 D[i,k]+D[k,j]；∞ 表示当前不可达。"
    if instance.get("mode") == "cell":
        round_index = int(instance.get("round") or 0)
        middle = ("ABC"[round_index] if round_index < 3 else str(round_index + 1))
        label = f"经 {middle} 后 D[{instance.get('row')}][{instance.get('column')}]"
        return CheckpointIssue(
            label, f"cell:{round_index}:{instance.get('row')}:{instance.get('column')}",
            f"你选的是 {selected}，{label} 复算后应为 {expected}。", hint, selected, expected=expected,
        )
    if instance.get("mode") == "single_round":
        round_index = int(instance.get("round") or 0)
        middle = ("ABC"[round_index] if round_index < 3 else str(round_index + 1))
        wanted_cells, chosen_cells = _matrix_cells(expected), _matrix_cells(selected)
        for row in range(min(len(wanted_cells), len(chosen_cells))):
            for column in range(min(len(wanted_cells[row]), len(chosen_cells[row]))):
                want, seen = wanted_cells[row][column], chosen_cells[row][column]
                if want != seen:
                    label = f"经 {middle} 后 D[{row}][{column}]"
                    return CheckpointIssue(
                        label, f"cell:{round_index}:{row}:{column}",
                        f"首个不一致的矩阵格是「{label}」，你填了 {seen}。",
                        hint, seen, row * 10 + column + 1, want,
                    )
        return None
    wanted, chosen = expected.split("；"), selected.split("；")
    rounds = instance.get("rounds") or []
    labels = list(instance.get("intermediates") or ["A", "B", "C"])
    for round_index in range(min(len(wanted), len(chosen))):
        wanted_cells, chosen_cells = _matrix_cells(wanted[round_index]), _matrix_cells(chosen[round_index])
        for row in range(min(len(wanted_cells), len(chosen_cells))):
            for column in range(min(len(wanted_cells[row]), len(chosen_cells[row]))):
                want, seen = wanted_cells[row][column], chosen_cells[row][column]
                if want == seen:
                    continue
                if len(wanted) == 1:
                    label = f"D[{row}][{column}]"
                elif round_index == len(wanted) - 1:
                    label = f"最终 D[{row}][{column}]"
                else:
                    middle = labels[round_index] if round_index < len(labels) else str(round_index + 1)
                    label = f"经 {middle} 后 D[{row}][{column}]"
                checked_round = len(rounds) - 1 if round_index == len(wanted) - 1 and rounds else round_index
                skill = f"cell:{checked_round}:{row}:{column}"
                return CheckpointIssue(
                    label, skill, f"首个不一致的矩阵格是「{label}」，你填了 {seen}。",
                    hint, seen, row * 10 + column + 1, want,
                )
    return CheckpointIssue(
        "距离矩阵", "matrix", "你提交的矩阵格式与复算结果不同，无法逐格核对。",
        hint, selected, expected=expected,
    )


def _prim_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = "每轮只在连接已选顶点集合与未选顶点集合的边中选权值最小的一条；选够 n-1 条为止。"
    if instance.get("mode") == "prefix_total":
        steps = instance.get("steps")
        label = f"前 {steps} 条选边的累计权值"
        return CheckpointIssue(
            label, "prefix", f"你选的是 {selected}，{label} 复算后应为 {expected}。",
            "把前 k 条已选边的权值相加；不要提前加入后面的边。", selected, expected=expected,
        )
    wanted_edges, wanted_total = expected.split("；总权值 ", 1)
    chosen_edges, _, chosen_total = selected.partition("；总权值 ")
    if chosen_edges.startswith("总权值 "):
        return CheckpointIssue("第 1 条选入的边", "edge:0", "这项只填写了总权值，缺少选边顺序。",
                               hint, selected, 1, wanted_edges.split("，", 1)[0])
    wanted = [item for item in wanted_edges.split("，") if item]
    chosen = [item for item in chosen_edges.split("，") if item]
    for index in range(min(len(wanted), len(chosen))):
        if wanted[index] != chosen[index]:
            label = f"第 {index + 1} 条选入的边"
            return CheckpointIssue(
                label, f"edge:{index}", f"首个不一致的是{label}，你填了 {chosen[index]}。",
                hint, chosen[index], index + 1, wanted[index],
            )
    if wanted_total != chosen_total:
        return CheckpointIssue(
            "最小生成树总权值", "total", f"选边顺序一致，但总权值填了 {chosen_total}。",
            "把已选各条边的权值相加；不要重复计算或漏加最后一条。",
            chosen_total, expected=wanted_total,
        )
    return None


def _sequence_values(text):
    return [part for part in str(text or "").replace("→", " ").replace("，", " ").replace(",", " ").split()
            if part]


def _pointer_map(text):
    result = {}
    for group in str(text or "").replace("；", ";").split(";"):
        for part in group.replace("，", ",").split(","):
            part = part.strip()
            if "=" in part:
                field, value = part.split("=", 1)
                field, value = field.strip(), value.strip()
                if field and value:
                    result[field] = value
    return result


def _doubly_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = "先找操作位置两侧的邻居；插入时先接后继再接前驱，删除时前驱直接指向后继、后继指回前驱。"
    if instance.get("ask") == "pointers":
        wanted, chosen = _pointer_map(expected), _pointer_map(selected)
        for field, value in wanted.items():
            if chosen.get(field) != value:
                return CheckpointIssue(
                    field, f"ptr:{field}",
                    f"你写的是 {field}={chosen.get(field, '缺失')}，复算应为 {field}={value}。",
                    hint, chosen.get(field, ""), expected=value,
                )
        return CheckpointIssue(
            "指针更新", "ptr:format", f"你提交的是「{selected}」，与复算结果「{expected}」不同。",
            hint, selected, expected=expected,
        )
    wanted, chosen = _sequence_values(expected), _sequence_values(selected)
    if len(wanted) != len(chosen):
        return CheckpointIssue(
            "完整结点序列", "seq:shape",
            f"你提交的是「{selected}」，与复算结果长度不同。", hint, selected, expected=expected,
        )
    for index, (want, seen) in enumerate(zip(wanted, chosen)):
        if want != seen:
            label = f"第 {index + 1} 个结点"
            return CheckpointIssue(
                label, f"seq:{index}", f"首个不一致的是{label}，你写的是 {seen}。",
                hint, seen, position=index + 1, expected=want,
            )
    return None


def _linked_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = "头插法每次插在头结点之后，结果与输入顺序相反；尾插法保持输入顺序，并维护尾指针。"
    if instance.get("ask") == "head":
        return CheckpointIssue(
            "首元结点", "ptr:head",
            f"你选的是 {selected}，按题目插入方法首元应为 {expected}。",
            hint, selected, expected=expected,
        )
    wanted, chosen = _sequence_values(expected), _sequence_values(selected)
    if len(wanted) != len(chosen):
        return CheckpointIssue(
            "完整结点序列", "seq:shape",
            f"你提交的是「{selected}」，与复算结果长度不同。", hint, selected, expected=expected,
        )
    for index, (want, seen) in enumerate(zip(wanted, chosen)):
        if want != seen:
            label = f"第 {index + 1} 个结点"
            return CheckpointIssue(
                label, f"seq:{index}", f"首个不一致的是{label}，你写的是 {seen}。",
                hint, seen, position=index + 1, expected=want,
            )
    return None


def _stack_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    hint = "按后进先出模拟：入栈压到栈顶，出栈取走栈顶；最后成功入栈且未出栈的元素在栈顶。"
    if "栈顶" in str(instance.get("ask") or ""):
        return CheckpointIssue(
            "最终栈顶", "top",
            f"你选的是 {selected}，按操作序列复算栈顶应为 {expected}。",
            hint, selected, expected=expected,
        )
    wanted, chosen = _sequence_values(expected), _sequence_values(selected)
    if len(wanted) != len(chosen):
        return CheckpointIssue(
            "完整栈序列", "seq:shape",
            f"你提交的是「{selected}」，与复算结果长度不同。", hint, selected, expected=expected,
        )
    for index, (want, seen) in enumerate(zip(wanted, chosen)):
        if want != seen:
            label = f"从栈顶数第 {index + 1} 个元素"
            return CheckpointIssue(
                label, f"seq:{index}", f"首个不一致的是{label}，你写的是 {seen}。",
                hint, seen, position=index + 1, expected=want,
            )
    return None


def _threaded_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    ask = str(instance.get("ask") or "successor")
    label = f"结点 {instance.get('node')} 的中序{'后继' if ask == 'successor' else '前驱'}"
    sequence = " ".join(map(str, instance.get("sequence") or ()))
    relation = "下一个" if ask == "successor" else "上一个"
    hint = f"中序序列为 {sequence}；目标结点在序列中的{relation}结点就是答案。线索只是把空指针改为指向这个相邻结点。"
    return CheckpointIssue(
        label, f"thread:{ask}",
        f"你选的是 {selected}，复算后{label}是 {expected}。",
        hint, selected, expected=expected,
    )


def _stability_issue(content, answer, instance):
    selected = _choice(content, answer)
    expected = _choice(content, content.get("question_answer"))
    if selected == expected:
        return None
    return CheckpointIssue(
        "稳定性判断", "stable",
        f"你选的是「{selected}」，教材口径下应为「{expected}」。",
        "稳定排序保持相等元素的相对次序；插入、冒泡、归并和基数排序稳定，堆、简单选择、希尔和快速排序不稳定。",
        selected, expected=expected,
    )


def _sort_context(content, instance):
    rule = str((content.get("source") or {}).get("rule_id") or "")
    values = list(instance.get("values") or [])
    result = list(instance.get("result") or [])
    if rule == "section.8.2.v1":
        passes = int(instance.get("passes") or 0)
        if instance.get("mode") == "pass" and 0 <= passes < len(values):
            key = values[passes]
            write = result.index(key) if key in result else passes
            return (f"第 {passes} 趟写回位置",
                    f"第 {passes} 趟处理 {key}，把它插入前面已排序部分；写回下标是 {write}，"
                    f"下一趟范围是前 {passes + 2} 个元素。相等元素不越过原次序。",
                    "sort:write", write)
        return ("最终写回位置", "逐趟插入后得到有序序列；相等元素保持原次序。", "sort:write", None)
    if rule == "section.8.3.v1":
        if instance.get("mode") == "pass":
            last = max((index for index in range(min(len(values), len(result)))
                        if values[index] != result[index]), default=0)
            return (f"最后一个交换位置",
                    f"一趟冒泡从前往后比较相邻元素，最后一个交换位置是 {last}；"
                    "它之后已经有序，下一趟范围缩小 1。相等键不交换，保持稳定。",
                    "sort:pointer", last)
        return ("最终写回位置", "每趟把当前最大值送到末尾，下一趟范围缩小 1；相等键不交换。", "sort:pointer", None)
    if rule == "section.8.4.v1":
        if instance.get("mode") == "pass":
            return ("本趟最小值写回位置",
                    "在未排序区找最小值，与未排序区首位交换；下一趟从未排序区第 2 个开始。"
                    "选择排序可能改变相等键次序。",
                    "sort:write", 0)
        return ("最终写回位置", "每趟选最小值放到未排序区首位；下一趟范围缩小 1；选择排序不稳定。",
                "sort:write", None)
    if rule == "section.8.4.heap_sort.v1":
        return ("堆顶写回位置",
                "建堆后堆顶最大；第一趟交换到末尾，下一趟堆范围缩小 1。堆排序不稳定。",
                "sort:pointer", len(result) - 1 if result else None)
    if rule == "section.8.5.v1":
        if instance.get("ask") == "comparisons":
            return ("比较次数", "逐项取较小者；相等时取左段以保持稳定。", "sort:stable", None)
        return ("归并写回位置",
                "每次比较两段当前首项，取较小者写回；相等时取左段，保持相等键原序。",
                "sort:write", None)
    if rule == "section.8.5.merge_sort.v1":
        pass_index = instance.get("pass_index")
        if instance.get("mode") == "final":
            return ("最终写回位置", "逐趟合并相邻有序段，最终得到有序序列；相等时先取左段。", "sort:range", None)
        return (f"第 {pass_index} 趟写回/下一趟范围",
                f"第 {pass_index} 趟按当前段宽合并，下一趟段宽翻倍；相等时先取左段保持稳定。",
                "sort:range", pass_index)
    if rule == "section.8.6.v1":
        if instance.get("mode") == "final":
            return ("最终写回位置", "按个位、十位逐趟稳定分配—收集，最终得到有序序列。", "sort:stable", None)
        return ("第 1 趟桶内顺序",
                "按个位稳定分配到 0～9 号桶，桶内保持读入顺序；下一趟按十位。",
                "sort:stable", None)
    if rule == "section.8.6.radix_sort.v1":
        pass_index = instance.get("pass_index")
        if instance.get("mode") == "final":
            return ("最终写回位置", "低位优先逐趟稳定分配—收集，最终得到有序序列。", "sort:stable", None)
        return (f"第 {pass_index} 趟桶内顺序",
                f"第 {pass_index} 趟按当前位稳定分配，桶内保持上一趟顺序；下一趟处理更高位。",
                "sort:stable", pass_index)
    if rule == "section.8.2.shell_sort.v1":
        gap = instance.get("gap")
        if instance.get("mode") == "final":
            return ("最终写回位置", "按增量分组做插入排序并逐步缩小增量；希尔排序跨组移动，不稳定。", "sort:pointer", None)
        return ("增量分组写回位置",
                f"同组下标相隔 {gap}，组内做插入排序；下一趟缩小增量。希尔排序跨组移动，不稳定。",
                "sort:pointer", gap)
    return ("排序检查点", "按算法每一步核对写回位置和下一趟范围。", "sort:write", None)


def _sort_issue(content, answer, instance):
    selected = _answer_text(content, answer)
    expected = _answer_text(content, content.get("question_answer"))
    if selected == expected:
        return None
    label, hint, skill, anchor = _sort_context(content, instance)
    if instance.get("ask") == "comparisons" or not _sequence_values(expected) or not _sequence_values(selected):
        return CheckpointIssue(
            label, skill,
            f"你提交的是「{selected}」，复算结果是「{expected}」。",
            hint, selected, expected=expected,
        )
    wanted, chosen = _sequence_values(expected), _sequence_values(selected)
    if len(wanted) != len(chosen):
        return CheckpointIssue(
            label, skill,
            f"你提交的是「{selected}」，与复算结果长度不同。",
            hint, selected, expected=expected,
        )
    for index, (want, seen) in enumerate(zip(wanted, chosen)):
        if want != seen:
            return CheckpointIssue(
                label, skill,
                f"{label}：首个不一致在第 {index + 1} 个元素，你写的是 {seen}，应为 {want}。",
                hint, seen, position=index + 1, expected=want,
            )
    return CheckpointIssue(
        label, skill,
        f"你提交的是「{selected}」，复算结果是「{expected}」。",
        hint, selected, expected=expected,
    )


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
    if instance.get("ask") == "entry":
        position = int(instance["position"])
        target = expected[position - 1]
        chosen = int(selected)
        if chosen == target:
            return None
        hint = (
            "先截出 P[1..j-1]，找最长相等的真前缀与真后缀，再按教材口径换算。"
            if position > 1 else "教材约定 next[1]=0，先核对起算下标。"
        )
        return CheckpointIssue(
            f"next[{position}]", "offset" if position == 1 else "border",
            f"你选的 next[{position}] 是 {chosen}，复算应为 {target}。",
            hint, selected, position, target,
        )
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
    if method == "tree_order" and skill.startswith("seq:"):
        index = int(skill.split(":", 1)[1])
        mode = str(instance.get("mode") or "in")
        sequence = list(instance.get(mode) or [])
        if 0 <= index < len(sequence):
            label = f"第 {index + 1} 个访问结点"
            hint = _sequence_hint({"source": {"rule_id": f"section.5.3.{mode}.v1", "instance": instance}})
            return f"这棵树的{_TREE_LABELS.get(mode, '遍历')}序列中，{label}是什么？", label, sequence[index], hint
    if method == "sequence" and skill.startswith("seq:"):
        index = int(skill.split(":", 1)[1])
        result = instance.get("result")
        if result is None and instance.get("passes"):
            result = instance["passes"][-1]
        if result and 0 <= index < len(result):
            label = f"第 {index + 1} 个元素"
            return f"本题结果中，{label}应是什么？", label, result[index], _sequence_hint({"source": {"instance": instance}})
    if method == "floyd" and skill.startswith("cell:"):
        _, round_index, row, column = skill.split(":")
        rounds = instance.get("rounds") or []
        index = int(round_index)
        if 0 <= index < len(rounds):
            value = rounds[index][int(row)][int(column)]
            expected = "∞" if value is None else value
            label = f"第 {index + 1} 轮 D[{row}][{column}]"
            return f"完成第 {index + 1} 轮 Floyd 后，D[{row}][{column}] 应是多少？", label, expected, \
                "每轮基于上一轮矩阵，比较 D[i,j] 与 D[i,k]+D[k,j]。"
    if method == "prim" and skill.startswith("edge:"):
        index = int(skill.split(":", 1)[1])
        selected = list(instance.get("selected") or [])
        if 0 <= index < len(selected):
            a, b, weight = selected[index]
            label = f"第 {index + 1} 条选入的边"
            return f"Prim 第 {index + 1} 条选入的边是什么？", label, f"{a}-{b}({weight})", \
                "每轮选连接已选集合与未选集合的最小边。"
    if method == "prim" and skill == "total":
        return "这棵最小生成树的总权值是多少？", "总权值", instance.get("total"), \
            "把已选各条边的权值相加。"
    if method == "linked_insert":
        result = list(instance.get("result") or [])
        hint = "头插法结果与输入顺序相反，尾插法保持输入顺序。"
        if skill == "ptr:head" and result:
            return "本题插入完成后，首元结点的值是多少？", "首元结点", result[0], hint
        if skill.startswith("seq:"):
            index = int(skill.split(":", 1)[1])
            if 0 <= index < len(result):
                return f"本题插入完成后，第 {index + 1} 个结点值是多少？", f"第 {index + 1} 个结点", \
                    result[index], hint
    if method == "stack_ops":
        stack = list(instance.get("stack") or [])
        hint = "按后进先出模拟：入栈压到栈顶，出栈取走栈顶。"
        if skill == "top" and stack:
            return "执行完这些栈操作后，栈顶元素是多少？", "最终栈顶", stack[-1], hint
        if skill.startswith("seq:"):
            sequence = list(reversed(stack))
            index = int(skill.split(":", 1)[1])
            if 0 <= index < len(sequence):
                return f"从栈顶数第 {index + 1} 个元素是多少？", f"从栈顶数第 {index + 1} 个元素", \
                    sequence[index], hint
    if method == "threaded_inorder":
        ask = skill.split(":", 1)[-1]
        expected = instance.get("successor" if ask == "successor" else "predecessor")
        label = f"结点 {instance.get('node')} 的中序{'后继' if ask == 'successor' else '前驱'}"
        hint = f"中序序列为 {' '.join(map(str, instance.get('sequence') or ()))}；找目标结点在序列中的相邻结点。"
        return f"{label}是什么？", label, expected, hint
    return None


def checkpoint_issue(content, answer):
    method = checkpoint_method(content)
    if not method:
        return None
    functions = {
        "circular_queue": _queue_issue, "kmp_next": _kmp_issue, "hash_probe": _hash_issue,
        "quick_partition": _quick_partition_issue, "tree_order": _sequence_issue,
        "sequence": _sequence_issue, "floyd": _floyd_issue, "prim": _prim_issue,
        "doubly_pointer": _doubly_issue, "linked_insert": _linked_issue,
        "stack_ops": _stack_issue, "threaded_inorder": _threaded_issue,
        "sort_trace": _sort_issue, "sort_stability": _stability_issue,
    }
    try:
        instance = content["source"]["instance"]
        if skill := content.get("checkpoint_skill"):
            focused = focused_check(method, instance, skill)
            if focused is not None:
                _, label, expected, hint = focused
                chosen = int(answer)
                if str(expected) == content["question_answer"] and chosen != expected:
                    return CheckpointIssue(label, skill, f"你填的「{label}」是 {chosen}，与题面复算不一致。",
                                           hint, str(chosen), expected=expected)
                return None
        return functions[method](content, answer, instance)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        # 题面、答案或规则实例缺失时，旧回执仍可读，具体错因不参与判定。
        return None


def _checkpoint_question(method, issue, rng):
    skill = issue.skill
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


def _project_checkpoint(method, skill, instance, variant):
    if method == "floyd" and skill.startswith("cell:"):
        round_index, row, column = map(int, skill.split(":")[1:])
        rounds = instance["rounds"]
        if round_index >= len(rounds):
            return None
        if row == column or round_index in (row, column):
            row, column = (index for index in range(len(rounds)) if index != round_index)
        before = rounds[round_index - 1] if round_index else _matrix_cells(instance["initial"])
        before = [["∞" if value is None else str(value) for value in line] for line in before]
        via = str(rounds[round_index][row][column]) if rounds[round_index][row][column] is not None else "∞"
        initial = " / ".join(" ".join(line) for line in before)
        choices = [before[row][column], before[row][round_index], before[round_index][column], "∞", "0"]
        return (f"上一轮距离矩阵为 {initial}（/ 分行，下标从 0 开始）。"
                f"本轮只经下标 {round_index} 的顶点松弛，更新后的 D[{row}][{column}] 是多少？", via, choices)
    if method == "prim" and skill.startswith("edge:"):
        index = int(skill.split(":")[1])
        selected = instance["selected"]
        if index >= len(selected):
            return None
        visited = {1, *(end for _, end, _ in selected[:index])}
        edges = [f"{min(a, b)}-{max(a, b)}({weight})" for a, b, weight in instance["edges"]]
        a, b, weight = selected[index]
        return (f"无向图边（括号内为权值）：{'，'.join(edges)}。"
                f"Prim 已选顶点 {{{', '.join(map(str, sorted(visited)))}}}，下一条加入哪条边？",
                f"{min(a, b)}-{max(a, b)}({weight})", edges)
    if method in ("tree_order", "sequence") and skill.startswith("seq:"):
        index = int(skill.split(":")[1])
        mode = str(instance.get("mode") or "in")
        if method == "tree_order":
            sequence = list(instance.get(mode) or ())
            if index >= len(sequence):
                return None
            return (f"二叉树为 {instance['tree']}。按{_TREE_LABELS.get(mode, '指定')}遍历，"
                    f"第 {index + 1} 个访问结点是什么？", sequence[index], sequence)
        # 同题形的答案给出原规则所要求的那一趟序列，复用其位置和值。
        sequences = [str(value).split() for value in variant.options.values()]
        answer = str(variant.options[variant.answer]).split()
        if index >= len(answer) or not all(part.lstrip("-").isdigit() for part in answer):
            return None
        return (f"{variant.description}\n这次只核对结果的第 {index + 1} 个元素。", answer[index],
                [line[index] for line in sequences if index < len(line)] + answer)
    return variant.description, variant.options.get(variant.answer, ""), list(variant.options.values())


def _generated_checkpoint(method, issue, seed, content, excluded):
    from app.services.learning_verification_rules import generate_variants, method_rule_id

    source = content.get("source") or {}
    original = source.get("instance") or {}
    rule = str(source.get("rule_id") or "")
    capability = ".".join(rule.split(".")[:3])
    method_id = original.get("method")
    if not method_rule_id(capability, method_id):
        method_id = None
    skill = issue.skill
    if method == "tree_order" and original.get("ask") == "kth" and issue.position:
        skill = f"seq:{issue.position - 1}"
    if method in ("tree_order", "sequence") and skill == "sequence":
        skill = "seq:1"
    used = set(excluded or ()) | {content.get("variant_id") or ""}

    def suitable(variant):
        data = variant.source["instance"]
        if variant.rule_id != rule or checkpoint_shape(method, data) == checkpoint_shape(method, original):
            return False
        if method in ("tree_order", "sequence"):
            if data.get("mode") != original.get("mode"):
                return False
        if method in ("doubly_pointer", "linked_insert", "stack_ops", "threaded_inorder",
                      "sort_trace", "sort_stability"):
            if data.get("ask") != original.get("ask"):
                return False
        if method == "sort_trace" and data.get("mode") != original.get("mode"):
            return False
        if method == "prim" and skill == "prefix" and data.get("mode") != "prefix_total":
            return False
            if method == "sequence" and data.get("ask") != original.get("ask"):
                return False
        projected = _project_checkpoint(method, skill, data, variant)
        return bool(projected and projected[1] != "" and
                    any(str(value) != str(projected[1]) for value in projected[2]))

    variant = generate_variants(capability, 1, str(seed), method=method_id, excluded=used, suitable=suitable)[0]
    return (*_project_checkpoint(method, skill, variant.source["instance"], variant), f"rule:{variant.signature}")


def checkpoint_preview(method, issue, seed, *, content=None, excluded=None):
    rng = Random(f"checkpoint-coaching.v1:{seed}")
    signature = None
    if method in ("circular_queue", "kmp_next", "quick_partition", "hash_probe"):
        question, answer, range_of_options = _checkpoint_question(method, issue, rng)
    else:
        question, answer, range_of_options, signature = _generated_checkpoint(method, issue, seed, content or {}, excluded)
    answer = str(answer)
    alternatives = list(dict.fromkeys(str(value) for value in range_of_options if str(value) != answer))
    choices = [answer, *rng.sample(alternatives, min(3, len(alternatives)))]
    rng.shuffle(choices)
    options = [{"value": key, "text": str(value)} for key, value in zip("ABCD", choices)]
    hint = ("先写下所求下标之前的字符串，检查最长相等的真前后缀，再按教材口径换算。"
            if method == "kmp_next" else issue.hint)
    preview = {"question": question, "options": options}
    if signature:
        preview["variant_id"] = signature
    return preview, hint, "ABCD"[choices.index(answer)]
