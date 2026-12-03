"""第7章 查找：7.1～7.5 小节与 AVL/B树/散列方法规则。"""
from __future__ import annotations

import math
import random
from app.services.learning_example_algorithms import linear_probe_trace
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _concept, _distinct, _index, _make, _seed_variant


def _section_7_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.1:{seed}")
    n = rng.choice([9, 11, 13, 15, 17, 19])
    ask = rng.choice(["success", "fail"])
    if ask == "success":
        correct = (n + 1) // 2
        question = f"长度为 {n} 的顺序表采用顺序查找，查找成功时的平均查找长度是（ ）。"
        why = "成功 ASL = (1+2+...+n)/n = (n+1)/2。"
    else:
        correct = n
        question = f"长度为 {n} 的顺序表采用顺序查找，查找失败时的平均查找长度是（ ）。"
        why = "失败时要比较 n 次才能确定不存在。"
    distractors = _distinct(correct, [correct - 1, correct + 1, n, (n + 1) // 2], 3)
    return _make(
        "section.7.1.v1", "section.7.1", question, correct, distractors,
        why, "顺序查找成功 ASL=(n+1)/2，失败 ASL=n。",
        {"n": n, "ask": ask}, difficulty, seed,
    )


def _section_7_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3:{seed}")
    ask = "comparisons" if rng.randrange(2) == 0 else "root"
    keys = rng.sample(range(10, 99), rng.randint(5, 7))
    tree = None
    class Node:
        __slots__ = ("key", "left", "right")
        def __init__(self, key):
            self.key = key; self.left = None; self.right = None
    for key in keys:
        if tree is None:
            tree = Node(key); continue
        node = tree
        while True:
            if key < node.key:
                if node.left is None:
                    node.left = Node(key); break
                node = node.left
            else:
                if node.right is None:
                    node.right = Node(key); break
                node = node.right
    target = rng.choice(keys)
    comparisons = 0
    node = tree
    while node is not None:
        comparisons += 1
        if target == node.key:
            break
        node = node.left if target < node.key else node.right
    if ask == "root":
        correct = str(tree.key)
        distractors = _distinct(correct, [str(value) for value in keys if str(value) != correct], 3)
        question = (
            f"按顺序 [{', '.join(str(k) for k in keys)}] 插入二叉排序树（不旋转）。"
            "该树的根结点关键字是（ ）。"
        )
        explanation = f"第一个插入的 {correct} 成为根结点，后续关键字按左小右大插入。"
    else:
        correct = str(comparisons)
        distractors = _distinct(correct, [str(comparisons - 1), str(comparisons + 1), str(len(keys))], 3)
        question = (
            f"按顺序 [{', '.join(str(k) for k in keys)}] 插入二叉排序树（不旋转），"
            f"查找关键字 {target} 需要比较多少次？"
        )
        explanation = f"从根开始按大小关系比较，找到 {target} 共比较 {correct} 次。"
    return _make(
        "section.7.3.v1", "section.7.3", question, correct, distractors, explanation,
        "二叉排序树左小右大；比较次数等于查找路径上的结点数。",
        {"keys": keys, "target": target, "comparisons": comparisons, "ask": ask}, difficulty, seed,
    )


def _avl_rotate_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3.avl:{seed}")
    low = rng.randint(10, 40)
    middle = low + rng.randint(5, 20)
    high = middle + rng.randint(5, 20)
    mode = rng.choice(["LL", "RR", "LR", "RL"])
    if mode == "LL":
        order, rotation = [high, middle, low], "LL 型：对最低失衡结点右旋"
    elif mode == "RR":
        order, rotation = [low, middle, high], "RR 型：对最低失衡结点左旋"
    elif mode == "LR":
        order, rotation = [high, low, middle], "LR 型：先左旋后右旋"
    else:
        order, rotation = [low, high, middle], "RL 型：先右旋后左旋"
    ask = "rotation" if _seed_variant(seed, 2) == 0 else "root"
    if ask == "root":
        correct = str(middle)
        distractors = _distinct(correct, [str(low), str(high), str(low + high), str(high - low)], 3)
        question = (
            f"向空 AVL 树依次插入 {', '.join(map(str, order))} 后出现失衡。"
            "完成平衡旋转后，新的根结点关键字是（ ）。"
        )
        explanation = f"三个关键字中大小为中间的 {middle} 会成为旋转后的根；{rotation}。"
        instance = {"method": "avl_rotate", "mode": mode, "order": order,
                    "rotation": rotation, "ask": ask}
    else:
        correct = rotation
        options = [
            "LL 型：对最低失衡结点右旋",
            "RR 型：对最低失衡结点左旋",
            "LR 型：先左旋后右旋",
            "RL 型：先右旋后左旋",
        ]
        distractors = [item for item in options if item != correct]
        question = (
            f"向空 AVL 树依次插入 {', '.join(map(str, order))} 后出现失衡。"
            "最低失衡结点及其旋转方式是（ ）。"
        )
        explanation = f"插入顺序构成 {mode} 型失衡；{correct}。"
        instance = {"method": "avl_rotate", "mode": mode, "order": order,
                    "rotation": rotation, "ask": ask}
    return _make(
        "section.7.3.avl_rotate.v1", "section.7.3", question, correct, distractors, explanation,
        "看最低失衡结点到新插入结点的路径：左左右、右右左、左右、右左分别对应 LL/RR/LR/RL。",
        instance, difficulty, seed,
    )


def _btree_order_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.3.btree:{seed}")
    order = rng.choice([3, 4, 5, 6])
    ask = rng.choice(["max_keys", "min_keys", "max_children", "min_children"])
    if ask == "max_keys":
        correct = order - 1
        question = f"一棵 {order} 阶 B 树中，非根结点最多包含多少个关键字？"
        why = f"m 阶 B 树每个结点最多 m-1 个关键字。"
    elif ask == "min_keys":
        correct = math.ceil(order / 2) - 1
        question = f"一棵 {order} 阶 B 树中，非根结点最少包含多少个关键字？"
        why = f"非根结点至少有 ⌈m/2⌉ 个孩子，即 ⌈m/2⌉-1 个关键字。"
    elif ask == "max_children":
        correct = order
        question = f"一棵 {order} 阶 B 树中，一个结点最多有多少个孩子？"
        why = "m 阶 B 树每个结点最多 m 个孩子。"
    else:
        correct = math.ceil(order / 2)
        question = f"一棵 {order} 阶 B 树中，非根结点最少有多少个孩子？"
        why = "非根结点至少有 ⌈m/2⌉ 个孩子。"
    distractors = _distinct(correct, [correct - 1, correct + 1, order - 1, order], 3)
    return _make(
        "section.7.3.btree_order.v1", "section.7.3", question, correct, distractors,
        why, "记牢 m 阶 B 树的关键字范围与孩子数范围，根结点例外。",
        {"method": "btree_order", "order": order, "ask": ask},
        difficulty, seed,
    )


def _bplus_order_instance(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("B+ 树的所有关键字都出现在叶子结点", True),
        ("B+ 树的非叶结点只作索引，不保存记录的完整数据", True),
        ("B+ 树的叶子结点按关键字大小链接，支持顺序遍历", True),
        ("B+ 树的叶子结点都在同一层", True),
        ("B+ 树的非叶结点也直接存储完整记录", False),
        ("B+ 树的叶子结点之间没有链接", False),
        ("B+ 树不支持范围查询", False),
        ("B+ 树的高度一定比同阶 B 树高", False),
    ]
    return _concept(seed, "section.7.3", "section.7.3.bplus_order.v1",
                    "B+ 树结构", facts, difficulty, method="bplus_order")


def _section_7_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4:{seed}")
    size = rng.choice([7, 11, 13])
    keys = rng.sample(range(10, 90), rng.randint(4, min(6, size - 1)))
    trace = linear_probe_trace(size, keys)
    collisions = sum(len(path) - 1 for path in trace)
    ask = rng.choice(["collisions", "index"])
    target = None
    if ask == "collisions":
        correct = collisions
        question = (
            f"哈希表长度 {size}，散列函数 H(key)=key mod {size}，用线性探测法解决冲突。"
            f"依次插入 {', '.join(map(str, keys))}，发生的冲突次数是（ ）。"
        )
        why = f"逐项插入并线性探测，共发生 {collisions} 次冲突。"
        distractors = _distinct(correct, [correct - 1, correct + 1, len(keys)], 3)
    else:
        target = rng.choice(keys)
        index = trace[keys.index(target)][-1]
        correct = index
        question = (
            f"哈希表长度 {size}，散列函数 H(key)=key mod {size}，用线性探测法解决冲突。"
            f"依次插入 {', '.join(map(str, keys))} 后，关键字 {target} 的存储下标是（ ）。"
        )
        why = f"从 H({target})={target % size} 开始线性探测，最终落在下标 {index}。"
        distractors = _distinct(correct, [target % size, (correct + 1) % size, (correct - 1) % size], 3)
    return _make(
        "section.7.4.v1", "section.7.4", question, correct, distractors,
        why, "H(key)=key mod m；线性探测冲突后看下一个位置，到表尾回绕。",
        {"size": size, "keys": keys, "ask": ask, "collisions": collisions, "target": target},
        difficulty, seed,
    )


def _hash_chain_buckets(size: int, keys: list[int]) -> list[list[int]]:
    """链地址法；新结点插入到对应链表头部。"""
    buckets: list[list[int]] = [[] for _ in range(size)]
    for key in keys:
        buckets[key % size].insert(0, key)
    return buckets


def _hash_chain_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.chain:{seed}")
    size = rng.choice([7, 11, 13])
    keys = rng.sample(range(10, 90), rng.randint(4, min(6, size - 1)))
    buckets = _hash_chain_buckets(size, keys)
    index = max(range(size), key=lambda item: (len(buckets[item]), -item))
    bucket = buckets[index]
    ask = "chain" if _index(f"chain.ask:{seed}", 2) == 0 else "longest"
    if ask == "longest":
        correct = str(len(bucket))
        distractors = _distinct(correct, [str(len(bucket) - 1), str(len(bucket) + 1),
                                          str(len(keys)), str(size)], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，采用链地址法，新结点头插。"
            f"依次插入 {', '.join(map(str, keys))} 后，最长链的长度是（ ）。"
        )
        explanation = f"下标 {index} 的链最长，包含 {correct} 个关键字。"
        instance = {"method": "hash_chain", "size": size, "keys": keys,
                    "buckets": buckets, "index": index, "result": bucket, "ask": ask}
    else:
        correct = " -> ".join(map(str, bucket))
        others = [
            " -> ".join(map(str, reversed(bucket))),
            " -> ".join(map(str, sorted(bucket))),
            " -> ".join(map(str, keys)),
            " -> ".join(map(str, next((item for item in buckets if item != bucket and item), []))),
        ]
        distractors = _distinct(correct, others, 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，采用链地址法（拉链法），"
            f"新结点插入到对应链表的头部。依次插入 {', '.join(map(str, keys))} 后，"
            f"下标 {index} 的链表中关键字顺序是（ ）。"
        )
        explanation = f"关键字按 H(key) 进入同一条链；头插法使后插入的结点排在前面，得到 {correct}。"
        instance = {"method": "hash_chain", "size": size, "keys": keys,
                    "buckets": buckets, "index": index, "result": bucket, "ask": ask}
    return _make(
        "section.7.4.hash_chain.v1", "section.7.4", question, correct, distractors, explanation,
        "先算桶下标，再按插入顺序头插；链地址法的同义词是拉链法。",
        instance, difficulty, seed,
    )


def _quadratic_probe_trace(size: int, keys: list[int]) -> list[list[int]]:
    """二次探测 H_i=(H(key)+i^2) mod size；返回每个关键字的探测路径。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        base = key % size
        path: list[int] = []
        for step in range(size):
            index = (base + step * step) % size
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("二次探测没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def _hash_quadratic_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.quadratic:{seed}")
    for _ in range(32):
        size = rng.choice([11, 13, 17])
        keys = rng.sample(range(10, 90), rng.randint(3, min(5, size - 1)))
        try:
            trace = _quadratic_probe_trace(size, keys)
            break
        except ValueError:
            continue
    else:  # pragma: no cover - 固定种子的兜底
        raise ValueError("无法生成二次探测实例")
    target_index = max(range(len(keys)), key=lambda item: len(trace[item]))
    target = keys[target_index]
    path = trace[target_index]
    ask = "index" if _index(f"quadratic.ask:{seed}", 2) == 0 else "probes"
    if ask == "probes":
        correct = str(len(path))
        distractors = _distinct(correct, [str(len(path) - 1), str(len(path) + 1),
                                          str(size), str(len(keys))], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，二次探测 H_i(key)="
            f"(H(key)+i²) mod {size}（i=0,1,2,...）。依次插入 {', '.join(map(str, keys))} 后，"
            f"关键字 {target} 共探测了多少个位置（含第一次）？"
        )
        explanation = f"{target} 的探测路径为 {path}，共 {correct} 个位置。"
        instance = {"method": "hash_quadratic", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    else:
        correct = str(path[-1])
        distractors = _distinct(correct, [
            target % size, (target % size + 1) % size, (target % size + 4) % size,
            (path[-1] + 1) % size,
        ], 3)
        question = (
            f"哈希表长度 {size}，H(key)=key mod {size}，二次探测 H_i(key)="
            f"(H(key)+i²) mod {size}（i=0,1,2,...）。依次插入 {', '.join(map(str, keys))} 后，"
            f"关键字 {target} 的存储下标是（ ）。"
        )
        explanation = f"从 H({target})={target % size} 开始，冲突后依次尝试 +1²、+2²，最终落在下标 {path[-1]}。"
        instance = {"method": "hash_quadratic", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    return _make(
        "section.7.4.hash_quadratic.v1", "section.7.4", question, correct, distractors, explanation,
        "二次探测每次增加 i 的平方，不是每次加 1；注意对表长取模。",
        instance, difficulty, seed,
    )


def _double_hash_trace(size: int, keys: list[int]) -> list[list[int]]:
    """双重散列 H_i=(H1+i*H2) mod size，H2=1+key mod (size-1)。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        first = key % size
        step = 1 + key % (size - 1)
        path: list[int] = []
        for index in range(size):
            slot = (first + index * step) % size
            path.append(slot)
            if slot not in occupied:
                break
        else:
            raise ValueError("双重散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def _hash_double_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.double:{seed}")
    for _ in range(32):
        size = rng.choice([11, 13, 17])
        keys = rng.sample(range(10, 90), rng.randint(3, min(5, size - 1)))
        try:
            trace = _double_hash_trace(size, keys)
            break
        except ValueError:
            continue
    else:  # pragma: no cover - 固定种子的兜底
        raise ValueError("无法生成双重散列实例")
    target_index = max(range(len(keys)), key=lambda item: len(trace[item]))
    target = keys[target_index]
    path = trace[target_index]
    step = 1 + target % (size - 1)
    ask = "index" if _index(f"double.ask:{seed}", 2) == 0 else "probes"
    if ask == "probes":
        correct = str(len(path))
        distractors = _distinct(correct, [str(len(path) - 1), str(len(path) + 1),
                                          str(size), str(len(keys))], 3)
        question = (
            f"哈希表长度 {size}，H1(key)=key mod {size}，H2(key)=1+key mod {size - 1}，"
            f"双重散列 H_i(key)=(H1+i·H2) mod {size}。依次插入 "
            f"{', '.join(map(str, keys))} 后，关键字 {target} 共探测了多少个位置（含第一次）？"
        )
        explanation = f"{target} 的探测路径为 {path}，共 {correct} 个位置。"
        instance = {"method": "hash_double", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    else:
        correct = str(path[-1])
        distractors = _distinct(correct, [
            target % size, (target % size + step) % size,
            (target % size + 1) % size, (path[-1] + 1) % size,
        ], 3)
        question = (
            f"哈希表长度 {size}，H1(key)=key mod {size}，H2(key)=1+key mod {size - 1}，"
            f"双重散列 H_i(key)=(H1+i·H2) mod {size}。依次插入 "
            f"{', '.join(map(str, keys))} 后，关键字 {target} 的存储下标是（ ）。"
        )
        explanation = f"H1({target})={target % size}，H2({target})={step}，逐次加 {step} 并对 {size} 取模，最终落在下标 {path[-1]}。"
        instance = {"method": "hash_double", "size": size, "keys": keys,
                    "target": target, "path": path, "ask": ask}
    return _make(
        "section.7.4.hash_double.v1", "section.7.4", question, correct, distractors, explanation,
        "双重散列的第二散列函数决定步长；步长与表长互素时能覆盖更多位置。",
        instance, difficulty, seed,
    )


def _next_prime(value: int) -> int:
    candidate = max(2, value)
    while True:
        if all(candidate % divisor for divisor in range(2, math.isqrt(candidate) + 1)):
            return candidate
        candidate += 1


def _hash_rehash_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"7.4.rehash:{seed}")
    size = rng.choice([7, 11, 13])
    existing_count = max(1, int(size * 0.7))
    new_size = _next_prime(2 * size + 1)
    keys = rng.sample(range(10, 90), existing_count + 1)
    existing, new_key = keys[:-1], keys[-1]
    trace = linear_probe_trace(new_size, keys)
    new_index = trace[-1][-1]
    old_index = new_key % size
    base = new_key % new_size
    ask = "index" if _index(f"rehash.ask:{seed}", 2) == 0 else "size"
    if ask == "size":
        correct = str(new_size)
        distractors = _distinct(correct, [str(size), str(2 * size), str(new_size + 2),
                                          str(_next_prime(new_size + 1))], 3)
        question = (
            f"哈希表初始长度 {size}，装填因子阈值 0.7，当前已有 {len(existing)} 个关键字；"
            f"再插入 {new_key} 会触发再散列。新表长取大于 {2 * size} 的最小素数，"
            "新表长是多少？"
        )
        explanation = f"大于 {2 * size} 的最小素数是 {new_size}。"
        instance = {"method": "hash_rehash", "size": size, "new_size": new_size,
                    "existing": existing, "new_key": new_key, "keys": keys,
                    "new_index": new_index, "ask": ask}
    else:
        correct = str(new_index)
        distractors = _distinct(correct, [
            old_index, base, (base + 1) % new_size, (new_index + 1) % new_size,
        ], 3)
        question = (
            f"哈希表初始长度 {size}，装填因子阈值 0.7。当前已按 H(key)=key mod {size}、"
            f"线性探测依次插入 {', '.join(map(str, existing))}；接着插入 {new_key} 会触发再散列。"
            f"新表长取大于 {2 * size} 的最小素数 {new_size}，按原顺序把所有关键字"
            f"（含 {new_key}）用 H(key)=key mod {new_size} 和线性探测重新插入。"
            f"关键字 {new_key} 的新下标是（ ）。"
        )
        explanation = f"再散列后表长 {new_size}；按原顺序重插并线性探测，{new_key} 最终落在下标 {new_index}。"
        instance = {"method": "hash_rehash", "size": size, "new_size": new_size,
                    "existing": existing, "new_key": new_key, "keys": keys,
                    "new_index": new_index, "ask": ask}
    return _make(
        "section.7.4.hash_rehash.v1", "section.7.4", question, correct, distractors, explanation,
        "再散列要换表长并重新计算全部关键字；旧下标不能直接沿用。",
        instance, difficulty, seed,
    )


def _section_7_5(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("有序数组可以使用折半查找", True),
        ("哈希表平均查找时间接近 O(1)", True),
        ("二叉排序树的中序遍历序列有序", True),
        ("AVL 树是平衡的二叉排序树", True),
        ("B+ 树的关键字通常集中在叶子结点", True),
        ("平衡二叉树的查找时间复杂度为 O(log n)", True),
        ("哈希表查找不会发生冲突", False),
        ("二叉排序树查找最坏一定是 O(log n)", False),
        ("有序数组插入元素平均需要 O(1)", False),
        ("AVL 树不要求左右子树高度平衡", False),
        ("B+ 树只在根结点存储全部关键字", False),
        ("哈希表适合范围查询", False),
    ]
    return _concept(seed, "section.7.5", "section.7.5.v1", "查找结构小结", facts, difficulty)
