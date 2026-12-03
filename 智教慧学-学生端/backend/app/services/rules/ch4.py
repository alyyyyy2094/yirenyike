"""第4章 串与广义表：4.1～4.3 小节与 KMP/稀疏矩阵方法规则。"""
from __future__ import annotations

import random
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _distinct, _index, _make, _seed_variant, _seq


def _kmp_next(pattern: str) -> list[int]:
    m = len(pattern)
    nxt = [0] * (m + 1)
    if m == 0:
        return []
    nxt[1] = 0
    j, k = 1, 0
    while j < m:
        if k == 0 or pattern[j - 1] == pattern[k - 1]:
            j += 1; k += 1; nxt[j] = k
        else:
            k = nxt[k]
    return nxt[1:m + 1]


def _section_4_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.1:{seed}")
    length = rng.randint(3, 6)
    pattern = "".join(rng.choice("ABC") for _ in range(length))
    if len(set(pattern)) == length and length > 3:
        pattern = pattern[:2] + pattern[0] + pattern[2:]
    nxt = _kmp_next(pattern)
    ask = "array" if _index(f"4.1.ask:{seed}", 2) == 0 else "entry"
    if ask == "entry":
        position = rng.randint(2, length)
        correct = str(nxt[position - 1])
        distractors = _distinct(correct, [str(value) for value in nxt if str(value) != correct] +
                                [str(max(nxt)), "无定义"], 3)
        question = (
            f"模式串 P='{pattern}'，按教材口径（下标从 1 起，next[1]=0）。"
            f"next[{position}] 的值是（ ）。"
        )
        explanation = f"P[1..{position - 1}] 的最长相等前后缀长度加 1，得到 next[{position}]={correct}。"
        instance = {"pattern": pattern, "next": nxt, "ask": ask, "position": position}
    else:
        correct = _seq(nxt)
        failure = [0] + [1] * (length - 1)
        shift = [0] + list(range(1, length))
        zeros = [0] * length
        lengths_without_offset = [0] + [value - 1 for value in nxt[1:]]
        distractors = _distinct(correct, [
            _seq(lengths_without_offset), _seq(failure), _seq(shift), _seq(zeros), _seq(list(reversed(nxt))),
        ], 3)
        question = (
            f"模式串 P='{pattern}'，按教材口径（下标从 1 起，next[1]=0）的 next 数组是（ ）。"
        )
        explanation = f"按 next 数组递推计算，得到 {correct}。"
        instance = {"pattern": pattern, "next": nxt, "ask": ask}
    return _make(
        "section.4.1.v1", "section.4.1", question, correct, distractors, explanation,
        "next[j] 表示 P[1..j-1] 的最长相等前后缀长度加 1；next[1]=0。",
        instance, difficulty, seed,
    )


def _section_4_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2:{seed}")
    n = rng.randint(4, 8)
    ask = "index" if _seed_variant(seed, 2) == 0 else "inverse"
    if ask == "inverse":
        index = rng.randrange(1, n * (n + 1) // 2)
        row = 0
        while index >= (row + 1) * (row + 2) // 2:
            row += 1
        column = index - row * (row + 1) // 2
        correct = f"a[{row}][{column}]"
        distractors = _distinct(correct, [
            f"a[{column}][{row}]", f"a[{row + 1}][{column}]",
            f"a[{row}][{column + 1}]", f"a[{n - 1}][{n - 1}]",
        ], 3)
        question = (
            f"一个 {n}×{n} 的对称矩阵采用下三角压缩存储（按行优先，a[0][0] 存于 S[0]）。"
            f"S[{index}] 对应下三角元素（ ）。"
        )
        explanation = f"前 {row} 行共 {row * (row + 1) // 2} 个元素，余下 {column} 个落在第 {row} 行，所以是 a[{row}][{column}]。"
        instance = {"n": n, "index": index, "row": row, "column": column, "ask": ask}
    else:
        i = rng.randint(2, n - 1)
        j = rng.randint(0, i)
        correct = str(i * (i + 1) // 2 + j)
        candidates = [
            i * (i - 1) // 2 + j,
            j * (j + 1) // 2 + i,
            i * n + j,
            i * (i + 1) // 2 + i,
        ]
        distractors = _distinct(correct, [str(value) for value in candidates], 3)
        question = (
            f"一个 {n}×{n} 的对称矩阵采用下三角压缩存储（按行优先，a[0][0] 存于 S[0]）。"
            f"a[{i}][{j}]（i≥j）的存放位置是（ ）。"
        )
        explanation = "前 i 行共 1+2+...+i = i(i+1)/2 个元素，第 i 行第 j 列再加 j。"
        instance = {"n": n, "i": i, "j": j, "index": int(correct), "ask": ask}
    return _make(
        "section.4.2.v1", "section.4.2", question, correct, distractors, explanation,
        "下三角按行优先：先数完前 i 行，再数本行前面的 j 个元素；反查时先定位行号。",
        instance, difficulty, seed,
    )


def _sparse_matrix_entries(rng: random.Random, rows: int, cols: int, count: int) -> list[tuple[int, int, int]]:
    positions = rng.sample([(row, col) for row in range(rows) for col in range(cols)], count)
    return sorted((row, col, rng.randint(1, 9)) for row, col in positions)


def _sparse_triple_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2.triple:{seed}")
    rows, cols = rng.randint(4, 7), rng.randint(4, 7)
    entries = _sparse_matrix_entries(rng, rows, cols, rng.randint(3, 5))
    mode = "transpose" if _index(seed, 2) else "row"
    if mode == "transpose":
        table = sorted((col, row, value) for row, col, value in entries)
        label = "转置后"
        why = "转置后行列互换，再按行优先（原列号优先）排序。"
    else:
        table = entries
        label = "按行优先"
        why = "三元组表通常按行优先、同一行按列号递增排列。"
    ask = "entry" if _index(f"sparse.ask:{seed}", 2) == 0 else "count"
    if ask == "count":
        correct = str(len(table))
        distractors = _distinct(correct, [str(len(table) - 1), str(len(table) + 1),
                                          str(rows), str(cols)], 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵，非零元（行,列,值）为 "
            f"{', '.join(f'({r},{c},{v})' for r, c, v in entries)}。"
            f"{label}三元组表共有多少个非零元三元组？"
        )
        explanation = f"三元组表只存非零元，共 {len(table)} 个；转置不改变非零元个数。"
        instance = {"method": "sparse_triple", "mode": mode, "rows": rows, "cols": cols,
                    "entries": entries, "table": table, "ask": ask}
    else:
        index = rng.randrange(len(table))
        row, col, value = table[index]
        correct = f"({row},{col},{value})"
        others = [
            f"({col},{row},{value})",
            f"({row},{col},{value + 1})",
            f"({table[-1][0]},{table[-1][1]},{table[-1][2]})",
            f"({table[0][0]},{table[0][1]},{table[0][2]})",
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵，非零元（行,列,值）为 "
            f"{', '.join(f'({r},{c},{v})' for r, c, v in entries)}。"
            f"{label}三元组表的第 {index + 1} 个三元组是（ ）。"
        )
        explanation = why + f" 第 {index + 1} 个是 {correct}。"
        instance = {"method": "sparse_triple", "mode": mode, "rows": rows, "cols": cols,
                    "entries": entries, "table": table, "index": index, "ask": ask}
    return _make(
        "section.4.2.sparse_triple.v1", "section.4.2", question, correct, distractors, explanation,
        "三元组按行优先排序；转置时交换行列后重新按行优先排序。",
        instance, difficulty, seed,
    )


def _sparse_cross_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.2.cross:{seed}")
    rows, cols = rng.randint(4, 7), rng.randint(4, 7)
    entries = _sparse_matrix_entries(rng, rows, cols, rng.randint(3, 5))
    ask = "chains" if _seed_variant(seed, 2) == 0 else "count"
    row, col, _ = rng.choice(entries)
    if ask == "count":
        correct = str(len(entries))
        distractors = _distinct(correct, [str(len(entries) - 1), str(len(entries) + 1),
                                          str(rows), str(cols)], 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵采用十字链表存储，非零元为 "
            f"{', '.join(f'({r},{c})' for r, c, _ in entries)}。"
            "十字链表中共有多少个非零元结点？"
        )
        explanation = f"每个非零元对应一个十字链表结点，共 {len(entries)} 个。"
        instance = {"method": "sparse_cross", "rows": rows, "cols": cols,
                    "entries": entries, "ask": ask}
    else:
        correct = f"第 {row} 行链表和第 {col} 列链表"
        others = [
            f"第 {col} 行链表和第 {row} 列链表",
            f"第 {row} 行链表和第 {row} 列链表",
            f"第 {col} 行链表和第 {col} 列链表",
            "只属于行链表，不属于列链表",
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"一个 {rows}×{cols} 的稀疏矩阵采用十字链表存储。非零元结点 ({row},{col}) "
            "同时链接在哪两条链上？"
        )
        explanation = f"十字链表的每个非零元结点同时属于第 {row} 行链表和第 {col} 列链表。"
        instance = {"method": "sparse_cross", "rows": rows, "cols": cols,
                    "entries": entries, "row": row, "col": col, "ask": ask}
    return _make(
        "section.4.2.sparse_cross.v1", "section.4.2", question, correct, distractors, explanation,
        "行指针沿同一行向右，列指针沿同一列向下；同一结点被两条链共享。",
        instance, difficulty, seed,
    )


def _gen_glist(rng: random.Random, depth: int = 0) -> tuple[str, int, int]:
    """返回 (文本, 深度, 长度)。原子深度 0、长度 1；空表深度 1、长度 0。"""
    if depth >= 2 or rng.random() < 0.45:
        return rng.choice("abcdef"), 0, 1
    count = rng.randint(1, 3)
    parts = []
    max_depth = 0
    for _ in range(count):
        text, child_depth, _ = _gen_glist(rng, depth + 1)
        parts.append(text)
        max_depth = max(max_depth, child_depth)
    return f"({','.join(parts)})", max_depth + 1, count


def _section_4_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"4.3:{seed}")
    text, glist_depth, glist_length = _gen_glist(rng)
    ask = rng.choice(["depth", "length"])
    if ask == "depth":
        correct = glist_depth
        question = f"广义表 L={text} 的深度是（ ）。"
        why = f"按最外层括号逐层计数，深度为 {glist_depth}。"
        distractors = _distinct(correct, [correct - 1, correct + 1, glist_length], 3)
    else:
        correct = glist_length
        question = f"广义表 L={text} 的长度（最外层元素个数）是（ ）。"
        why = f"最外层逗号分隔的元素共有 {glist_length} 个。"
        distractors = _distinct(correct, [correct - 1, correct + 1, glist_depth], 3)
    return _make(
        "section.4.3.v1", "section.4.3", question, correct, distractors,
        why, "深度看括号嵌套层数，长度只看最外层元素个数。",
        {"text": text, "depth": glist_depth, "length": glist_length, "ask": ask},
        difficulty, seed,
    )
