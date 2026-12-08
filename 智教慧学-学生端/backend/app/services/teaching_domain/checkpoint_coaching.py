"""P4 对话检查点复算：KMP next 与哈希线性探测。

只在学生明确说“核对 / 错在哪 / 对不对 / 我写的是”等意图，并且消息里已经给出
题目数据时触发。这里只做确定性复算和首个差异定位，不判分、不写掌握度，也不
调用模型。数据不全时只追问缺什么，不替学生补造条件。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.services.learning_example_algorithms import linear_probe_trace
from app.services.learning_section_rules import _kmp_next

_INT = r"-?\d{1,9}"

# 只认明确的核对意图，避免把“讲讲 next 数组”或“哈希怎么探测”当成检查请求。
_VERIFY_INTENT = re.compile(
    r"核对|校验|复查|检查|错在哪|哪里错|哪一步错|哪个.{0,6}错|对不对|对吗|正确吗|"
    r"是否正确|我写的是|我写的|我算的是|我算的|我记录的是|我记录的|有错吗|有问题吗",
    re.I,
)
_KMP_TOPIC = re.compile(
    r"\bkmp\b|模式串|next\s*(?:数组|值|序列|[\[\(（])|next\s*(?:是|为|[:=：])",
    re.I,
)
_HASH_TOPIC = re.compile(r"哈希|散列|hash", re.I)
_LINEAR = re.compile(r"线性\s*(?:探测|探查|开放定址)|linear\s*prob", re.I)
_OTHER_PROBE = re.compile(
    r"二次探测|平方探测|双重散列|双散列|再散列|链地址|拉链法|随机探测|伪随机探测|"
    r"向左探测|倒序探测",
    re.I,
)

_PATTERN_LABELLED = re.compile(
    r"(?:模式串\s*(?:P)?|(?<![A-Za-z])P)\s*(?:是|为|[:=：])?\s*"
    r"(?:['\"「“]([A-Za-z0-9]{1,256})['\"」”]|([A-Za-z0-9]{1,256}))",
    re.I,
)
_PATTERN_BARE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z0-9]{2,256})\s*的\s*next",
    re.I,
)

_NEXT_BRACKET = re.compile(
    rf"next\s*(?:数组|序列|值)?\s*(?:是|为|写成|写作|填成|填|得到|结果|[:=：])?\s*"
    rf"[\[\(]\s*({_INT}(?:\s*[,，、;；\s]\s*{_INT})+)\s*[\])]",
    re.I,
)
_NEXT_ARRAY_WORD = re.compile(
    rf"next\s*(?:数组|序列|值)\s*(?:是|为|写成|写作|填成|填|得到|结果|[:=：])?\s*"
    rf"({_INT}(?:\s*[,，、;；\s]\s*{_INT})+)",
    re.I,
)
_NEXT_PLAIN = re.compile(
    rf"next\s*(?:是|为|写成|写作|填成|填|得到|结果|[:=：])\s*"
    rf"({_INT}(?:\s*[,，、;；\s]\s*{_INT})+)",
    re.I,
)
# “next 数组……我写的是 [..]”把核对说明插在数据前面，也要能读到数组本身。
_NEXT_CLAIMED = re.compile(
    rf"(?:next\s*(?:数组|序列|值)?\s*)?"
    rf"(?:我写的是|我写的|我算的是|我算的|填的是|填成|写成|写作)\s*[:：]?\s*"
    rf"[\[\(]?\s*({_INT}(?:\s*[,，、;；\s]\s*{_INT})+)",
    re.I,
)
_NEXT_ENTRY = re.compile(
    rf"next\s*[\[\(]\s*(\d{{1,4}})\s*[\])]\s*"
    rf"(?:(?:的)?(?:值|结果|答案)?\s*"
    rf"(?:是|为|我写的是|我写的|我算的是|我算的|填的是|填|写成|写作|应为|[:=：]))?\s*"
    rf"({_INT})",
    re.I,
)
_NEXT_ORDINAL = re.compile(
    rf"(?:next\s*(?:数组)?\s*)?第\s*(\d{{1,4}})\s*(?:个|项|位)?\s*(?:的)?\s*"
    rf"next\s*(?:值|元素)?\s*(?:是|为|我写的是|我写的|填的是|填|[:=：])?\s*({_INT})",
    re.I,
)
_NEXT_ARRAY_ORDINAL = re.compile(
    rf"next\s*(?:数组)?\s*第\s*(\d{{1,4}})\s*(?:项|位|个)\s*"
    rf"(?:是|为|我写的是|我写的|填的是|填|[:=：])?\s*({_INT})",
    re.I,
)
# 题面自带的“next[1]=0”是口径说明，不应被当成学生提交的检查值。
_NEXT_CONVENTION = re.compile(
    r"(?:教材口径|约定|规定|默认|按|且|其中)[^。；\n]{0,24}?"
    r"next\s*[\[\(]\s*1\s*[\])]\s*=\s*0",
    re.I,
)

_HASH_SIZE = re.compile(
    r"(?:(?:哈希表|散列表)\s*(?:的)?\s*"
    r"(?:表长(?:度)?|长|长度|表容量|表大小|容量|槽位数(?:量)?|槽位个数)|"
    r"(?:表长(?:度)?|表容量|表大小|槽位数(?:量)?|槽位个数))"
    r"\s*(?:是|为|=|：|:)?\s*(\d{1,4})",
    re.I,
)
_HASH_SLOTS = re.compile(
    r"(?:哈希表|散列表)\s*(?:(?:一共|总共|共有|有)\s*)?(?:有\s*)?"
    r"(\d{1,4})\s*(?:个)?\s*(?:槽位|位置|格子)",
    re.I,
)
_HASH_MODULUS = re.compile(r"(?:mod|%|取模)\s*(\d{1,4})", re.I)
_KEY_SEQUENCE = re.compile(
    rf"(?:关键字(?:序列|顺序)?|依次\s*(?:插入|放入)\s*(?:关键字|键)?|插入(?:顺序|序列))"
    rf"\s*(?:(?:依次)?(?:为|是))?\s*[:=：]?\s*[\[\(]?\s*"
    rf"({_INT}(?:\s*(?:[,，、;；和及与]|\s)\s*{_INT})*)",
    re.I,
)
_SINGLE_KEY_POSITION = re.compile(
    rf"(?:关键字|键)\s*({_INT})\s*(?:的)?\s*"
    rf"(?:我写的是|我写的|我算的是|我算的|填的是|填)?\s*"
    rf"(?:存储)?(?:下标|位置)\s*"
    rf"(?:是|为|我写的是|我写的|我算的是|我算的|填的是|填|=|：|:)?\s*({_INT})"
)
_SINGLE_KEY_POSITION_2 = re.compile(
    rf"({_INT})\s*(?:的)?\s*"
    rf"(?:我写的是|我写的|我算的是|我算的|填的是|填)?\s*"
    rf"(?:存储)?(?:下标|位置)\s*"
    rf"(?:是|为|我写的是|我写的|我算的是|我算的|填的是|填|=|：|:)\s*({_INT})"
)
_SINGLE_KEY_POSITION_3 = re.compile(
    rf"({_INT})\s*(?:落在|位于|存到|存入|存储在|存储到|存储在下标|写入|放在|在下标)\s*({_INT})"
)
_SINGLE_POSITION_KEY = re.compile(
    rf"(?:下标|位置)\s*({_INT})\s*(?:是|为|对应|存放)\s*(?:关键字|键)?\s*({_INT})"
)
_ORDINAL_POSITION = re.compile(
    rf"第\s*(\d{{1,4}})\s*(?:个|次)\s*(?:关键字|键)?\s*(?:的)?\s*"
    rf"(?:存储)?(?:下标|位置)\s*(?:是|为|=|：|:)?\s*({_INT})"
)
_PAIR_ARROW = re.compile(rf"({_INT})\s*(?:→|->|=>|⇒)\s*({_INT})")
_POSITION_SEQUENCE = re.compile(
    rf"(?:下标序列|位置序列|存储下标|存储位置|存放位置|落点|下标|位置|"
    rf"分别(?:落在|位于|存到|存入|写入|放在)|分别|落在|位于|存到|存入|存储在|"
    rf"存储到|存储在下标|写入|放在)"
    rf"\s*(?:(?:分别|依次)?(?:为|是|写成|填成|得到)|"
    rf"我写的是|我写的|我算的是|我算的|填的是|填)?\s*[:=：]?\s*"
    rf"[\[\(]?\s*({_INT}(?:\s*(?:[,，、;；和及与]|\s)\s*{_INT})*)",
    re.I,
)
_CLAIMED_GENERIC = re.compile(
    rf"(?:我写的是|我写的|我算的是|我算的|我的结果是|结果是|得到)\s*[:：]?\s*"
    rf"[\[\(]?\s*({_INT}(?:\s*(?:[,，、;；和及与]|\s)\s*{_INT})*)",
    re.I,
)


@dataclass(frozen=True)
class KmpNextCheck:
    pattern: str | None = None
    expected: tuple[int, ...] = ()
    claimed: tuple[int, ...] | None = None
    entries: tuple[tuple[int, int], ...] = ()
    missing: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.missing


@dataclass(frozen=True)
class HashProbeCheck:
    size: int | None = None
    keys: tuple[int, ...] = ()
    divisor: int | None = None
    expected: tuple[int, ...] = ()
    paths: tuple[tuple[int, ...], ...] = ()
    claimed: tuple[int, ...] | None = None
    entries: tuple[tuple[int, int], ...] = ()
    missing: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.missing


@dataclass(frozen=True)
class CheckpointReview:
    method: str
    complete: bool
    text: str
    data: dict[str, Any]


def _text(message: str) -> str:
    return unicodedata.normalize("NFKC", message or "")


def _values(raw: str) -> tuple[int, ...]:
    return tuple(int(value) for value in re.findall(_INT, raw))


def _pattern_from(text: str) -> str | None:
    for match in _PATTERN_LABELLED.finditer(text):
        value = match.group(1) or match.group(2) or ""
        if value.lower() in {"next", "kmp", "数组"}:
            continue
        return value
    match = _PATTERN_BARE.search(text)
    if match and match.group(1).lower() not in {"next", "kmp"}:
        return match.group(1)
    return None


def _claimed_next(text: str) -> tuple[tuple[int, ...] | None, tuple[tuple[int, int], ...]]:
    """优先读完整数组；否则收集 next[k]=值 这类单项。"""
    for pattern in (_NEXT_BRACKET, _NEXT_ARRAY_WORD, _NEXT_PLAIN, _NEXT_CLAIMED):
        match = pattern.search(text)
        if match:
            values = _values(match.group(1))
            if len(values) >= 2:
                return values, ()
    entries: dict[int, int] = {}
    for pattern in (_NEXT_ENTRY, _NEXT_ORDINAL, _NEXT_ARRAY_ORDINAL):
        for match in pattern.finditer(text):
            entries.setdefault(int(match.group(1)), int(match.group(2)))
    if entries.get(1) == 0 and (convention := _NEXT_CONVENTION.search(text)):
        explicit = re.search(
            r"(?:我写的是|我写的|我算的是|我算的|我填的是|填的是|填写)\s*"
            r"next\s*[\[\(]\s*1\s*[\])]",
            text,
        )
        targeted = re.search(
            r"(?:核对|检查|看看|判断)[^。；\n]{0,12}next\s*[\[\(]\s*1\s*[\])]|"
            r"next\s*[\[\(]\s*1\s*[\])][^。；\n]{0,12}(?:对不对|对吗|正确吗|是否正确)",
            text,
        )
        other_index = re.search(r"next\s*[\[\(]\s*(?!1\s*[\])])\d{1,4}\s*[\])]", text)
        array_request = re.search(r"next\s*(?:数组|序列)", text)
        if (not explicit and not targeted and not re.search(r"我写|我算|我填", convention.group(0))
                and (other_index or array_request)):
            entries.pop(1, None)
    return None, tuple(sorted(entries.items()))


def kmp_next_check_from_message(message: str) -> KmpNextCheck | None:
    """识别“KMP next 数组/某个 next[k] + 核对意图”；不满足触发条件返回 None。"""
    text = _text(message)
    if not _VERIFY_INTENT.search(text) or not _KMP_TOPIC.search(text):
        return None
    pattern = _pattern_from(text)
    missing: list[str] = []
    if not pattern:
        missing.append("模式串 P")
    elif not 1 <= len(pattern) <= 64:
        missing.append("1 到 64 位的模式串 P")
    claimed, entries = _claimed_next(text)
    if claimed is None and not entries:
        missing.append("你写的 next 数组或某个 next[k]")
    if pattern and claimed is not None and len(claimed) != len(pattern):
        missing.append(f"完整的 next 数组（应含 {len(pattern)} 项，你给了 {len(claimed)} 项）")
    if pattern:
        invalid = [index for index, _ in entries if not 1 <= index <= len(pattern)]
        if invalid:
            missing.append(f"有效的 next 下标（1 到 {len(pattern)}）")
    expected = tuple(_kmp_next(pattern)) if pattern else ()
    return KmpNextCheck(
        pattern=pattern,
        expected=expected,
        claimed=claimed,
        entries=entries,
        missing=tuple(dict.fromkeys(missing)),
    )


def _hash_sizes(text: str) -> tuple[int, ...]:
    values = [int(match.group(1)) for match in _HASH_SIZE.finditer(text)]
    values.extend(int(match.group(1)) for match in _HASH_SLOTS.finditer(text))
    return tuple(dict.fromkeys(values))


def _hash_keys(text: str) -> tuple[int, ...]:
    match = _KEY_SEQUENCE.search(text)
    if not match:
        return ()
    return _values(match.group(1))


def _hash_modulus(text: str) -> int | None:
    values = tuple(dict.fromkeys(int(match.group(1)) for match in _HASH_MODULUS.finditer(text)))
    return values[0] if len(values) == 1 else None


def _hash_entries(text: str, keys: tuple[int, ...]) -> tuple[tuple[int, int], ...]:
    """收集“某个关键字落在哪一格”的单项；完整序列由调用方另行优先处理。"""
    entries: dict[int, int] = {}
    for pattern in (_SINGLE_KEY_POSITION, _SINGLE_KEY_POSITION_2, _SINGLE_KEY_POSITION_3):
        for match in pattern.finditer(text):
            entries.setdefault(int(match.group(1)), int(match.group(2)))
    for match in _ORDINAL_POSITION.finditer(text):
        index = int(match.group(1))
        if 1 <= index <= len(keys):
            entries.setdefault(keys[index - 1], int(match.group(2)))
    for match in _PAIR_ARROW.finditer(text):
        entries.setdefault(int(match.group(1)), int(match.group(2)))
    for match in _SINGLE_POSITION_KEY.finditer(text):
        entries.setdefault(int(match.group(2)), int(match.group(1)))
    return tuple(sorted(entries.items(), key=lambda item: (keys.index(item[0]) if item[0] in keys else 10**9,
                                                           item[0])))


def _hash_claimed(text: str, keys: tuple[int, ...]) -> tuple[tuple[int, ...] | None, tuple[tuple[int, int], ...]]:
    entries = _hash_entries(text, keys)
    for pattern in (_POSITION_SEQUENCE, _CLAIMED_GENERIC):
        match = pattern.search(text)
        if not match:
            continue
        values = _values(match.group(1))
        if not values:
            continue
        if len(values) == len(keys):
            return values, entries
        if len(values) == 1 and len(keys) == 1 and not entries:
            return values, entries
    if not keys:
        # 关键字还没给全时，先把学生写的下标保留下来，追问时不再重复问。
        for pattern in (_POSITION_SEQUENCE, _CLAIMED_GENERIC):
            match = pattern.search(text)
            if match and (values := _values(match.group(1))):
                return values, entries
    return None, entries


def hash_probe_check_from_message(message: str) -> HashProbeCheck | None:
    """识别“表长 + 关键字序列 + 线性探测 + 核对意图”；不满足触发条件返回 None。"""
    text = _text(message)
    if not _VERIFY_INTENT.search(text):
        return None
    # 没有“哈希/散列”字样时，至少要有线性探测加表长或关键字，才算在核对具体题。
    if not _HASH_TOPIC.search(text) and not (
        _LINEAR.search(text) and (_HASH_SIZE.search(text) or _KEY_SEQUENCE.search(text))
    ):
        return None
    # 二次探测、双重散列等先不扩；只有明确说明用线性探测才接管。
    if _OTHER_PROBE.search(text) and not _LINEAR.search(text):
        return None

    missing: list[str] = []
    sizes = _hash_sizes(text)
    if not sizes:
        missing.append("哈希表长度")
    elif len(sizes) > 1:
        missing.append("一个明确的哈希表长度")
    size = sizes[0] if len(sizes) == 1 else None
    if size is not None and not 2 <= size <= 128:
        missing.append("2 到 128 之间的哈希表长度")
        size = None

    keys = _hash_keys(text)
    if not keys:
        missing.append("关键字序列")
    elif len(set(keys)) != len(keys):
        missing.append("互不相同的关键字序列")
    elif size is not None and len(keys) >= size:
        missing.append("少于表长的关键字序列（至少留一个空位）")

    if not _LINEAR.search(text):
        missing.append("是否使用线性探测")

    divisor = _hash_modulus(text)
    if divisor is None and _HASH_MODULUS.search(text):
        missing.append("一个明确的散列模数")
    if divisor is None:
        divisor = size
    elif not 1 <= divisor <= 128 or (size is not None and divisor > size):
        missing.append("不超过表长的散列模数")
        divisor = None

    expected: tuple[int, ...] = ()
    paths: tuple[tuple[int, ...], ...] = ()
    if size is not None and keys and len(set(keys)) == len(keys) and len(keys) < size and divisor is not None:
        try:
            trace = linear_probe_trace(size, list(keys), modulus=divisor)
        except ValueError:
            missing.append("可复算的表长、模数和互异关键字")
        else:
            paths = tuple(tuple(path) for path in trace)
            expected = tuple(path[-1] for path in paths)

    claimed, entries = _hash_claimed(text, keys)
    if claimed is None and not entries:
        missing.append("你写的下标序列，或某个关键字的位置")
    if keys and claimed is None and entries:
        outside = [key for key, _ in entries if key not in keys]
        if outside:
            missing.append("要核对的关键字在插入序列中")
    if keys and claimed is not None and len(claimed) != len(keys):
        missing.append(f"按插入顺序给出 {len(keys)} 个下标，或指明某个关键字的位置")

    return HashProbeCheck(
        size=size,
        keys=keys,
        divisor=divisor,
        expected=expected,
        paths=paths,
        claimed=claimed,
        entries=entries,
        missing=tuple(dict.fromkeys(missing)),
    )


def _format(values: tuple[int, ...] | list[int]) -> str:
    return "[" + ", ".join(str(value) for value in values) + "]"


def _kmp_review(check: KmpNextCheck) -> CheckpointReview:
    if check.missing:
        text = "要核对 KMP 的 next，还缺：" + "；".join(check.missing) + "。请补齐后我再复算，不会猜。"
        return CheckpointReview("kmp_next", False, text, {
            "pattern": check.pattern, "missing": list(check.missing), "recorded_grade": False,
        })

    pattern, expected = check.pattern or "", check.expected
    lines = [
        f"按教材口径（下标从 1 起，next[1]=0）复算，模式串 P={pattern} 的 next 数组是 {_format(expected)}。",
    ]
    first: dict[str, int] | None = None
    if check.claimed is not None:
        for index, (seen, want) in enumerate(zip(check.claimed, expected), 1):
            if seen != want:
                first = {"index": index, "submitted": seen, "expected": want}
                lines.append(f"第一个不一致在 next[{index}]：你写的是 {seen}，复算应为 {want}。")
                break
        if first is None:
            lines.append(f"你写的是 {_format(check.claimed)}，逐项一致。")
    else:
        for index, seen in check.entries:
            want = expected[index - 1]
            if seen != want:
                first = {"index": index, "submitted": seen, "expected": want}
                lines.append(f"第一个不一致在 next[{index}]：你写的是 {seen}，复算应为 {want}。")
                break
        if first is None:
            entries = "、".join(f"next[{index}]={seen}" for index, seen in check.entries)
            lines.append(f"你写的是 {entries}，与复算一致。")
    lines.append("换个记法：next[j] 是 P[1..j-1] 的最长相等前后缀长度加 1；next[1] 直接取 0。")
    data = {
        "pattern": pattern,
        "expected_next": list(expected),
        "submitted_next": list(check.claimed) if check.claimed is not None else None,
        "submitted_entries": [{"index": index, "value": value} for index, value in check.entries],
        "first_mismatch": first,
        "recorded_grade": False,
    }
    return CheckpointReview("kmp_next", True, "\n".join(lines), data)


def _hash_review(check: HashProbeCheck) -> CheckpointReview:
    if check.missing:
        text = "要核对哈希线性探测，还缺：" + "；".join(check.missing) + "。请补齐后我再复算，不会猜。"
        return CheckpointReview("hash_probe", False, text, {
            "size": check.size, "keys": list(check.keys), "missing": list(check.missing),
            "recorded_grade": False,
        })

    size, divisor = check.size, check.divisor
    placements = [{"key": key, "index": index} for key, index in zip(check.keys, check.expected)]
    lines = [
        f"按表长 {size}、H(key)=key mod {divisor} 做线性探测复算："
        + "、".join(f"{key}→{index}" for key, index in zip(check.keys, check.expected)) + "。",
    ]
    first: dict[str, int] | None = None
    if check.claimed is not None:
        for index, (seen, want) in enumerate(zip(check.claimed, check.expected)):
            if seen == want:
                continue
            key = check.keys[index]
            first = {"key": key, "submitted": seen, "expected": want}
            lines.append(f"第一个不一致在关键字 {key}：你写的是下标 {seen}，复算应为 {want}。")
            path = check.paths[index]
            if len(path) > 1:
                lines.append(f"它从 H({key})={path[0]} 开始，探测路径为 {'→'.join(map(str, path))}。")
            break
        if first is None:
            lines.append(f"你写的是 {_format(check.claimed)}，逐项一致。")
    else:
        for key, seen in check.entries:
            index = check.keys.index(key)
            want = check.expected[index]
            if seen == want:
                continue
            first = {"key": key, "submitted": seen, "expected": want}
            lines.append(f"第一个不一致在关键字 {key}：你写的是下标 {seen}，复算应为 {want}。")
            path = check.paths[index]
            if len(path) > 1:
                lines.append(f"它从 H({key})={path[0]} 开始，探测路径为 {'→'.join(map(str, path))}。")
            break
        if first is None:
            entries = "、".join(f"关键字 {key}→下标 {seen}" for key, seen in check.entries)
            lines.append(f"你写的是 {entries}，与复算一致。")
    lines.append("换个记法：先看 H(key) 指向哪一格；被占用就按 (当前位置+1) mod 表长 往后找，遇到空位才写入。")
    data = {
        "size": size,
        "keys": list(check.keys),
        "divisor": divisor,
        "placements": placements,
        "submitted_positions": list(check.claimed) if check.claimed is not None else None,
        "submitted_entries": [{"key": key, "index": value} for key, value in check.entries],
        "first_mismatch": first,
        "recorded_grade": False,
    }
    return CheckpointReview("hash_probe", True, "\n".join(lines), data)


def checkpoint_review_from_message(message: str) -> CheckpointReview | None:
    """检查点复算入口；返回 None 表示不满足触发条件，交回原教学流程。"""
    text = _text(message)
    if not _VERIFY_INTENT.search(text):
        return None
    if (check := kmp_next_check_from_message(message)) is not None:
        return _kmp_review(check)
    if (check := hash_probe_check_from_message(message)) is not None:
        return _hash_review(check)
    return None


__all__ = [
    "CheckpointReview",
    "HashProbeCheck",
    "KmpNextCheck",
    "checkpoint_review_from_message",
    "hash_probe_check_from_message",
    "kmp_next_check_from_message",
]
