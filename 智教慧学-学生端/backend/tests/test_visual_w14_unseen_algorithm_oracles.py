"""W14-AJ-A 未覆盖算法独立正确性验证：AVL 树旋转与 KMP 模式匹配。

纯标准库、离线、合成数据；不依赖生产模块、数据库、网络、容器、浏览器或模型。
本模块只提供独立正确性证据（合成轨迹、判据、冻结真值与错误反例），
不代表统一运行时实现、真实页面生成或第一阶段准入。

约定：
- AVL：平衡因子 balance = height(left) - height(right)；空树高度 0，叶子高度 1。
  插入按普通 BST 落位得到暂态；暂态中所有 |balance| = 2 的节点记录为
  transient_unbalanced（按节点键排序），最深的失衡节点为旋转轴（pivot）：
  左重时插入键小于左孩子键为 LL，否则为 LR；
  右重时插入键大于右孩子键为 RR，否则为 RL。
  再平衡完成后所有节点 |balance| <= 1，记录 rotation = {"pivot", "type"} 或 None。
  重复键约定为“忽略”：不新增节点、不旋转、状态不变。
- KMP：文本与模式下标均从 0 开始；pattern_index（j）指向下一个待比较字符。
  lps[i] 为 pattern[:i + 1] 的最长真前缀长度，该前缀同时是后缀。
  匹配完成后 j 置为 lps[m - 1]，从而保留重叠匹配。
  空模式约定：不产生任何匹配，lps、steps、matches 均为空；
  不采用“空模式在位置 0 匹配”的约定。

独立真值来源：
1. 手工冻结真值（AVL_CASES / AVL_STEP_TRUTH / ORDER_ROTATIONS / KMP_CASES /
   KMP_STEP_TRUTH 中的字面量）；
2. 数学性质检查（AVL 中序严格递增、节点集合守恒、高度/平衡因子重算、
   父指针与子链接一致、无环且无重复引用；KMP 中 LPS 定义暴力核对、
   指针范围、回退链与朴素匹配一致）；
3. 独立参考实现交叉核验（AVL 判据用不可变嵌套元组树独立重算期望转移，
   与使用扁平父指针字典的轨迹构建器写法不同；KMP 判据用按定义暴力求
   LPS 与滑动窗口朴素匹配，不使用前缀函数生成期望）。
"""
from __future__ import annotations

import copy
from itertools import permutations, product

import pytest


def _dedupe(codes):
    out = []
    for code in codes:
        if code not in out:
            out.append(code)
    return out


# ===========================================================================
# AVL：合成轨迹构建器（扁平父指针字典 + 显式旋转）
# ===========================================================================

def _empty_avl_state():
    return {"root": None, "nodes": {}}


def _avl_copy(state):
    return {"root": state["root"], "nodes": {k: dict(v) for k, v in state["nodes"].items()}}


def _avl_height(state, key):
    return 0 if key is None else state["nodes"][key]["height"]


def _avl_update(state, key):
    node = state["nodes"][key]
    left_height = _avl_height(state, node["left"])
    right_height = _avl_height(state, node["right"])
    node["height"] = 1 + max(left_height, right_height)
    node["balance"] = left_height - right_height


def _avl_recompute_all(state):
    def walk(key):
        if key is None:
            return 0
        node = state["nodes"][key]
        left_height = walk(node["left"])
        right_height = walk(node["right"])
        node["height"] = 1 + max(left_height, right_height)
        node["balance"] = left_height - right_height
        return node["height"]

    walk(state["root"])


def _avl_plain_insert(state, key):
    nodes = state["nodes"]
    if key in nodes:
        return False
    nodes[key] = {"left": None, "right": None, "parent": None, "height": 1, "balance": 0}
    if state["root"] is None:
        state["root"] = key
        return True
    current = state["root"]
    while True:
        if key < current:
            if nodes[current]["left"] is None:
                nodes[current]["left"] = key
                nodes[key]["parent"] = current
                break
            current = nodes[current]["left"]
        else:
            if nodes[current]["right"] is None:
                nodes[current]["right"] = key
                nodes[key]["parent"] = current
                break
            current = nodes[current]["right"]
    current = nodes[key]["parent"]
    while current is not None:
        _avl_update(state, current)
        current = nodes[current]["parent"]
    return True


def _avl_rotate_left(state, pivot):
    nodes = state["nodes"]
    child = nodes[pivot]["right"]
    parent = nodes[pivot]["parent"]
    middle = nodes[child]["left"]
    nodes[pivot]["right"] = middle
    if middle is not None:
        nodes[middle]["parent"] = pivot
    nodes[child]["left"] = pivot
    nodes[child]["parent"] = parent
    nodes[pivot]["parent"] = child
    if parent is None:
        state["root"] = child
    elif nodes[parent]["left"] == pivot:
        nodes[parent]["left"] = child
    else:
        nodes[parent]["right"] = child
    _avl_update(state, pivot)
    _avl_update(state, child)


def _avl_rotate_right(state, pivot):
    nodes = state["nodes"]
    child = nodes[pivot]["left"]
    parent = nodes[pivot]["parent"]
    middle = nodes[child]["right"]
    nodes[pivot]["left"] = middle
    if middle is not None:
        nodes[middle]["parent"] = pivot
    nodes[child]["right"] = pivot
    nodes[child]["parent"] = parent
    nodes[pivot]["parent"] = child
    if parent is None:
        state["root"] = child
    elif nodes[parent]["left"] == pivot:
        nodes[parent]["left"] = child
    else:
        nodes[parent]["right"] = child
    _avl_update(state, pivot)
    _avl_update(state, child)


def _avl_insert_and_rebalance(state, key):
    """普通 BST 落位后按最深失衡节点旋转，返回 (暂态失衡列表, 旋转记录)。"""
    _avl_plain_insert(state, key)
    _avl_recompute_all(state)
    unbalanced = tuple(
        sorted((k, node["balance"]) for k, node in state["nodes"].items()
               if abs(node["balance"]) > 1)
    )
    if not unbalanced:
        return (), None
    # 插入只会沿插入路径改变平衡因子；最深失衡节点从新节点父链向上首个找到。
    pivot = None
    current = state["nodes"][key]["parent"]
    while current is not None:
        if abs(state["nodes"][current]["balance"]) > 1:
            pivot = current
            break
        current = state["nodes"][current]["parent"]
    if pivot is None:
        return unbalanced, None
    balance = state["nodes"][pivot]["balance"]
    if balance == 2:
        left_child = state["nodes"][pivot]["left"]
        rotation_type = "LL" if key < left_child else "LR"
    else:
        right_child = state["nodes"][pivot]["right"]
        rotation_type = "RR" if key > right_child else "RL"
    if rotation_type == "LL":
        _avl_rotate_right(state, pivot)
    elif rotation_type == "RR":
        _avl_rotate_left(state, pivot)
    elif rotation_type == "LR":
        _avl_rotate_left(state, state["nodes"][pivot]["left"])
        _avl_rotate_right(state, pivot)
    else:
        _avl_rotate_right(state, state["nodes"][pivot]["right"])
        _avl_rotate_left(state, pivot)
    _avl_recompute_all(state)
    return unbalanced, {"pivot": pivot, "type": rotation_type}


def build_avl_trace(initial_keys, inserts):
    """按约定生成初始状态与逐步插入轨迹（每步含暂态记录和再平衡后状态）。"""
    state = _empty_avl_state()
    for key in initial_keys:
        _avl_insert_and_rebalance(state, key)
    initial_state = _avl_copy(state)
    steps = []
    for key in inserts:
        if key in state["nodes"]:
            steps.append({
                "inserted": key,
                "duplicate": True,
                "transient_unbalanced": (),
                "rotation": None,
                "state": _avl_copy(state),
            })
            continue
        transient_unbalanced, rotation = _avl_insert_and_rebalance(state, key)
        steps.append({
            "inserted": key,
            "duplicate": False,
            "transient_unbalanced": transient_unbalanced,
            "rotation": rotation,
            "state": _avl_copy(state),
        })
    return {"initial_state": initial_state, "steps": steps}


# ===========================================================================
# AVL：独立正确性判据
# ===========================================================================

def _avl_state_tree(state):
    """从状态还原不可变嵌套树并收集结构问题码。"""
    nodes = state.get("nodes")
    root = state.get("root")
    codes = []
    if not isinstance(nodes, dict):
        return None, ["state_malformed"]
    if root is not None and root not in nodes:
        codes.append("missing_child")
    seen = set()

    def walk(key, parent):
        if key is None:
            return None
        if key in seen:
            codes.append("duplicate_or_cycle")
            return None
        node = nodes.get(key)
        if not isinstance(node, dict):
            codes.append("missing_child")
            return None
        seen.add(key)
        if node.get("parent") != parent:
            codes.append("parent_mismatch")
        left = walk(node.get("left"), key)
        right = walk(node.get("right"), key)
        return (key, left, right)

    tree = walk(root, None) if root is not None else None
    if root is None and nodes:
        codes.append("unreachable_node")
    if len(seen) != len(nodes):
        codes.append("unreachable_node")
    for key, node in nodes.items():
        if isinstance(node, dict) and node.get("key", key) != key:
            codes.append("key_mismatch")
    return tree, codes


def _nested_stats(tree):
    """重算嵌套树高度与平衡因子，返回 (高度, {key: (height, balance)})。"""
    if tree is None:
        return 0, {}
    key, left, right = tree
    left_height, left_stats = _nested_stats(left)
    right_height, right_stats = _nested_stats(right)
    stats = dict(left_stats)
    stats.update(right_stats)
    height = 1 + max(left_height, right_height)
    stats[key] = (height, left_height - right_height)
    return height, stats


def _nested_inorder(tree):
    if tree is None:
        return []
    key, left, right = tree
    return _nested_inorder(left) + [key] + _nested_inorder(right)


def avl_state_violations(state, expected_keys=None, *, require_balanced=True):
    """检查单个状态的结构不变量，返回问题码列表（空列表表示通过）。"""
    codes = []
    tree, walk_codes = _avl_state_tree(state)
    codes.extend(walk_codes)
    if tree is not None:
        inorder = _nested_inorder(tree)
        if any(inorder[i] >= inorder[i + 1] for i in range(len(inorder) - 1)):
            codes.append("inorder_not_sorted")
    _, stats = _nested_stats(tree)
    nodes = state.get("nodes") if isinstance(state.get("nodes"), dict) else {}
    for key, (height, balance) in stats.items():
        node = nodes.get(key)
        if not isinstance(node, dict):
            continue
        if node.get("height") != height:
            codes.append("height_mismatch")
        if node.get("balance") != balance:
            codes.append("balance_mismatch")
        if require_balanced and abs(balance) > 1:
            codes.append("balance_exceeded")
    if expected_keys is not None and set(nodes) != set(expected_keys):
        codes.append("node_set_mismatch")
    return _dedupe(codes)


# 独立嵌套元组参考实现（与扁平父指针构建器不同写法）

def _nested_contains(tree, key):
    if tree is None:
        return False
    root, left, right = tree
    if key == root:
        return True
    return _nested_contains(left if key < root else right, key)


def _nested_insert(tree, key):
    if tree is None:
        return (key, None, None)
    root, left, right = tree
    if key < root:
        return (root, _nested_insert(left, key), right)
    if key > root:
        return (root, left, _nested_insert(right, key))
    return tree


def _nested_locate(tree, key):
    root, left, right = tree
    if key == root:
        return tree
    if key < root:
        return _nested_locate(left, key)
    return _nested_locate(right, key)


def _nested_replace(tree, key, replacement):
    root, left, right = tree
    if key == root:
        return replacement
    if key < root:
        return (root, _nested_replace(left, key, replacement), right)
    return (root, left, _nested_replace(right, key, replacement))


def _nested_rotate_right(tree):
    root, left, right = tree
    left_root, left_left, left_right = left
    return (left_root, left_left, (root, left_right, right))


def _nested_rotate_left(tree):
    root, left, right = tree
    right_root, right_left, right_right = right
    return (right_root, (root, left, right_left), right_right)


def _nested_rotate_at(tree, pivot, rotation_type):
    node = _nested_locate(tree, pivot)
    root, left, right = node
    if rotation_type == "LL":
        rotated = _nested_rotate_right(node)
    elif rotation_type == "RR":
        rotated = _nested_rotate_left(node)
    elif rotation_type == "LR":
        rotated = _nested_rotate_right((root, _nested_rotate_left(left), right))
    else:
        rotated = _nested_rotate_left((root, left, _nested_rotate_right(right)))
    return _nested_replace(tree, pivot, rotated)


def _nested_depths(tree, depth=0):
    if tree is None:
        return {}
    root, left, right = tree
    depths = {root: depth}
    depths.update(_nested_depths(left, depth + 1))
    depths.update(_nested_depths(right, depth + 1))
    return depths


def _nested_expected_after(prev_tree, key):
    """独立参考：返回 (期望终态树, 期望暂态失衡元组, 期望旋转)。"""
    if _nested_contains(prev_tree, key):
        return prev_tree, (), None
    transient = _nested_insert(prev_tree, key)
    _, stats = _nested_stats(transient)
    unbalanced = tuple(
        sorted((k, balance) for k, (_, balance) in stats.items() if abs(balance) > 1)
    )
    if not unbalanced:
        return transient, (), None
    depths = _nested_depths(transient)
    pivot = max((k for k, _ in unbalanced), key=lambda k: depths[k])
    pivot_balance = dict(unbalanced)[pivot]
    subtree = _nested_locate(transient, pivot)
    if pivot_balance == 2:
        child_key = subtree[1][0]
        rotation_type = "LL" if key < child_key else "LR"
    else:
        child_key = subtree[2][0]
        rotation_type = "RR" if key > child_key else "RL"
    post = _nested_rotate_at(transient, pivot, rotation_type)
    return post, unbalanced, (pivot, rotation_type)


def avl_trace_violations(trace, initial_keys, inserts):
    """检查整条 AVL 轨迹：初态、逐步转移、暂态、旋转分类、守恒与结构不变量。"""
    codes = []
    initial_state = trace.get("initial_state")
    if not isinstance(initial_state, dict):
        return ["initial_state_missing"]
    codes.extend(avl_state_violations(initial_state, initial_keys))
    initial_tree, initial_codes = _avl_state_tree(initial_state)
    codes.extend(initial_codes)
    expected_keys = set(initial_keys)
    prev_tree = initial_tree
    steps = trace.get("steps")
    if not isinstance(steps, (list, tuple)) or len(steps) != len(inserts):
        codes.append("step_sequence_mismatch")
        return _dedupe(codes)
    for step, expected_insert in zip(steps, inserts):
        if not isinstance(step, dict):
            codes.append("step_sequence_mismatch")
            continue
        if step.get("inserted") != expected_insert:
            codes.append("step_sequence_mismatch")
        key = step.get("inserted")
        is_duplicate = key in expected_keys
        if not is_duplicate:
            expected_keys.add(key)
        if bool(step.get("duplicate")) != is_duplicate:
            codes.append("duplicate_policy_violation")
        state = step.get("state")
        if not isinstance(state, dict):
            codes.append("state_malformed")
            break
        codes.extend(avl_state_violations(state, expected_keys))
        actual_tree, state_codes = _avl_state_tree(state)
        codes.extend(state_codes)
        if is_duplicate:
            if step.get("transient_unbalanced") != () or step.get("rotation") is not None:
                codes.append("duplicate_policy_violation")
            if actual_tree != prev_tree:
                codes.append("duplicate_policy_violation")
        else:
            if prev_tree is not None:
                expected_post, expected_transient, expected_rotation = _nested_expected_after(
                    prev_tree, key
                )
                if step.get("transient_unbalanced") != expected_transient:
                    codes.append("transient_mismatch")
                rotation = step.get("rotation")
                if expected_rotation is None:
                    if rotation is not None:
                        codes.append("rotation_mismatch")
                else:
                    if (not isinstance(rotation, dict)
                            or rotation.get("pivot") != expected_rotation[0]
                            or rotation.get("type") != expected_rotation[1]):
                        codes.append("rotation_mismatch")
                if actual_tree != expected_post:
                    codes.append("shape_mismatch")
        prev_tree = actual_tree
    return _dedupe(codes)


# ===========================================================================
# AVL：手工冻结真值与正常/边界样例
# ===========================================================================

# (name, initial_keys, inserts, init_preorder, rotations, final_preorder, final_height)
AVL_CASES = [
    ("empty_single", (), (42,), (), (None,), (42,), 1),
    ("ll_root", (), (30, 20, 10), (), (None, None, ("LL", 30)), (20, 10, 30), 2),
    ("rr_root", (), (10, 20, 30), (), (None, None, ("RR", 10)), (20, 10, 30), 2),
    ("lr_root", (), (30, 10, 20), (), (None, None, ("LR", 30)), (20, 10, 30), 2),
    ("rl_root", (), (10, 30, 20), (), (None, None, ("RL", 10)), (20, 10, 30), 2),
    ("ll_non_root", (), (50, 20, 60, 10, 5), (),
     (None, None, None, None, ("LL", 20)), (50, 10, 5, 20, 60), 3),
    ("rr_non_root", (), (30, 10, 50, 60, 70), (),
     (None, None, None, None, ("RR", 50)), (30, 10, 60, 50, 70), 3),
    ("lr_non_root", (), (50, 20, 60, 10, 15), (),
     (None, None, None, None, ("LR", 20)), (50, 15, 10, 20, 60), 3),
    ("rl_non_root", (), (50, 20, 60, 70, 65), (),
     (None, None, None, None, ("RL", 60)), (50, 20, 65, 60, 70), 3),
    ("balanced_no_rotation", (20, 10, 30), (25,), (20, 10, 30), (None,),
     (20, 10, 30, 25), 3),
    ("balanced_then_lr", (20, 10, 30), (25, 27), (20, 10, 30), (None, ("LR", 30)),
     (20, 10, 27, 25, 30), 3),
    ("duplicate_ignored", (), (20, 10, 30, 20, 10), (),
     (None, None, None, None, None), (20, 10, 30), 2),
    ("ascending_seven", (), (1, 2, 3, 4, 5, 6, 7), (),
     (None, None, ("RR", 1), None, ("RR", 3), ("RR", 2), ("RR", 5)),
     (4, 2, 1, 3, 6, 5, 7), 3),
    ("descending_seven", (), (7, 6, 5, 4, 3, 2, 1), (),
     (None, None, ("LL", 7), None, ("LL", 5), ("LL", 6), ("LL", 3)),
     (4, 2, 1, 3, 6, 5, 7), 3),
    ("balanced_large_no_rotation", (20, 10, 30, 5, 15, 25, 35), (12,),
     (20, 10, 5, 15, 30, 25, 35), (None,),
     (20, 10, 5, 15, 12, 30, 25, 35), 4),
    ("multi_transient_lr", (100, 50, 150, 25, 200, 120, 110), (105,),
     (100, 50, 25, 150, 120, 110, 200), (("LL", 120),),
     (100, 50, 25, 150, 110, 105, 120, 200), 4),
    ("mixed_multi", (), (50, 30, 70, 20, 40, 10, 25, 35), (),
     (None, None, None, None, None, ("LL", 50), None, None),
     (30, 20, 10, 25, 50, 40, 35, 70), 4),
    ("negative_keys", (), (-5, 0, 5, -10, 2), (),
     (None, None, ("RR", -5), None, None), (0, -5, -10, 5, 2), 3),
    ("order_root_first", (), (20, 10, 30), (), (None, None, None), (20, 10, 30), 2),
    ("order_root_right", (), (20, 30, 10), (), (None, None, None), (20, 10, 30), 2),
]

# 逐步关键中间状态冻结真值：
# (case_name, step_index, expected_rotation_tuple, expected_transient, expected_preorder)
AVL_STEP_TRUTH = [
    ("ascending_seven", 2, ("RR", 1), ((1, -2),), (2, 1, 3)),
    ("ascending_seven", 4, ("RR", 3), ((2, -2), (3, -2)), (2, 1, 4, 3, 5)),
    ("ascending_seven", 6, ("RR", 5), ((5, -2),), (4, 2, 1, 3, 6, 5, 7)),
    ("multi_transient_lr", 0, ("LL", 120), ((100, -2), (120, 2), (150, 2)),
     (100, 50, 25, 150, 110, 105, 120, 200)),
    ("duplicate_ignored", 3, None, (), (20, 10, 30)),
]

# 六个不同插入顺序应得到同一棵冻结 AVL 形状；依次记录唯一一次旋转。
ORDER_ROTATIONS = {
    (10, 20, 30): ("RR", 10),
    (30, 20, 10): ("LL", 30),
    (30, 10, 20): ("LR", 30),
    (10, 30, 20): ("RL", 10),
    (20, 10, 30): None,
    (20, 30, 10): None,
}
ORDER_FINAL_PREORDER = [20, 10, 30]
ORDER_FINAL_SHAPE = (20, (10, None, None), (30, None, None))


# ===========================================================================
# KMP：合成轨迹构建器与独立判据
# ===========================================================================

EMPTY_PATTERN_MATCHES = ()


def _build_lps(pattern):
    lps = [0] * len(pattern)
    length = 0
    for i in range(1, len(pattern)):
        while length and pattern[i] != pattern[length]:
            length = lps[length - 1]
        if pattern[i] == pattern[length]:
            length += 1
        lps[i] = length
    return tuple(lps)


def build_kmp_trace(text, pattern):
    if not pattern:
        return {"text": text, "pattern": pattern, "lps": (), "steps": [], "matches": ()}
    lps = _build_lps(pattern)
    m = len(pattern)
    j = 0
    steps = []
    matches = []
    for i in range(len(text)):
        j_in = j
        fallbacks = []
        while j and text[i] != pattern[j]:
            j = lps[j - 1]
            fallbacks.append(j)
        compared = j
        equal = text[i] == pattern[compared]
        match_start = None
        if equal:
            j += 1
            if j == m:
                match_start = i - m + 1
                matches.append(match_start)
                j = lps[m - 1]
        steps.append({
            "text_index": i,
            "j_in": j_in,
            "fallbacks": tuple(fallbacks),
            "j_compared": compared,
            "equal": equal,
            "j_out": j,
            "match_start": match_start,
        })
    return {"text": text, "pattern": pattern, "lps": lps, "steps": steps,
            "matches": tuple(matches)}


def _lps_by_definition(pattern):
    """按定义暴力枚举真前缀长度，独立于前缀函数算法。"""
    result = []
    for i in range(len(pattern)):
        best = 0
        for k in range(1, i + 1):
            if pattern[:k] == pattern[i - k + 1:i + 1]:
                best = k
        result.append(best)
    return tuple(result)


def naive_matches(text, pattern):
    """独立滑动窗口朴素匹配，保留重叠匹配。"""
    if not pattern:
        return EMPTY_PATTERN_MATCHES
    m = len(pattern)
    return tuple(i for i in range(len(text) - m + 1) if text[i:i + m] == pattern)


def kmp_trace_violations(trace):
    codes = []
    text = trace.get("text")
    pattern = trace.get("pattern")
    if not isinstance(text, str) or not isinstance(pattern, str):
        return ["trace_shape_invalid"]
    expected_lps = _lps_by_definition(pattern)

    # 1. LPS 数组独立核对
    lps = trace.get("lps")
    if not isinstance(lps, (tuple, list)):
        codes.append("lps_length")
        lps_tuple = ()
    else:
        lps_tuple = tuple(lps)
    if len(lps_tuple) != len(pattern):
        codes.append("lps_length")
    for i, value in enumerate(lps_tuple):
        if i >= len(pattern):
            break
        if not isinstance(value, int) or value < 0 or value > i:
            codes.append("lps_range")
        if not isinstance(value, int) or value != expected_lps[i]:
            codes.append("lps_mismatch")

    # 2. 忽略匹配结果的原始形状检查
    matches = trace.get("matches")
    if not isinstance(matches, (tuple, list)):
        codes.append("matches_mismatch")
        matches_tuple = ()
    else:
        matches_tuple = tuple(matches)

    # 3. 空模式约定
    if pattern == "":
        if lps_tuple != ():
            codes.append("lps_length")
        if trace.get("steps") not in ([], ()):
            codes.append("empty_pattern_convention")
        if matches_tuple != EMPTY_PATTERN_MATCHES:
            codes.append("empty_pattern_convention")
        return _dedupe(codes)

    steps = trace.get("steps")
    if not isinstance(steps, (tuple, list)):
        return _dedupe(codes + ["step_shape"])
    steps_list = list(steps)
    if len(steps_list) != len(text):
        codes.append("step_count")
        codes.append("termination_incomplete")
    if text == "":
        if steps_list:
            codes.append("step_shape")
        if matches_tuple != ():
            codes.append("matches_mismatch")
        return _dedupe(codes)
    if not steps_list or not isinstance(steps_list[-1], dict) \
            or steps_list[-1].get("text_index") != len(text) - 1:
        codes.append("termination_incomplete")

    m = len(pattern)
    expected_j = 0
    collected = []
    for position, step in enumerate(steps_list):
        if not isinstance(step, dict):
            codes.append("step_shape")
            continue
        i = step.get("text_index")
        if i != position:
            codes.append("step_index_sequence")
        if not isinstance(i, int) or i < 0 or i >= len(text):
            codes.append("text_index_illegal")
            expected_j = step.get("j_out") if isinstance(step.get("j_out"), int) else expected_j
            continue

        j_in = step.get("j_in")
        fallbacks = step.get("fallbacks")
        if not isinstance(fallbacks, (tuple, list)):
            codes.append("fallback_mismatch")
            fallbacks = ()
        else:
            fallbacks = tuple(fallbacks)

        j_in_legal = isinstance(j_in, int) and 0 <= j_in < m
        if not j_in_legal:
            codes.append("pattern_index_illegal")
        else:
            if j_in != expected_j:
                codes.append("pointer_continuity")
            j = j_in
            for fallback in fallbacks:
                if not isinstance(fallback, int) or not (0 <= fallback < m):
                    codes.append("fallback_mismatch")
                    codes.append("pattern_index_illegal")
                    break
                if j <= 0 or text[i] == pattern[j]:
                    codes.append("fallback_mismatch")
                    break
                if fallback != expected_lps[j - 1]:
                    codes.append("fallback_mismatch")
                j = fallback
            compared_check = step.get("j_compared")
            if compared_check != j:
                codes.append("fallback_mismatch")
            if j > 0 and text[i] != pattern[j]:
                codes.append("fallback_mismatch")

        compared = step.get("j_compared")
        if not isinstance(compared, int) or not (0 <= compared < m):
            codes.append("pattern_index_illegal")
            j_out = step.get("j_out")
            expected_j = j_out if isinstance(j_out, int) else expected_j
            continue

        real_equal = text[i] == pattern[compared]
        if step.get("equal") != real_equal:
            codes.append("comparison_mismatch")
        if real_equal:
            next_j = compared + 1
            expected_match_start = None
            if next_j == m:
                expected_match_start = i - m + 1
                next_j = expected_lps[m - 1]
            if step.get("match_start") != expected_match_start:
                codes.append("transition_mismatch")
            if step.get("j_out") != next_j:
                codes.append("transition_mismatch")
            recorded_start = step.get("match_start")
            if isinstance(recorded_start, int):
                collected.append(recorded_start)
            expected_j = next_j
        else:
            if compared != 0:
                codes.append("transition_mismatch")
            if step.get("match_start") is not None:
                codes.append("transition_mismatch")
            if step.get("j_out") != 0:
                codes.append("transition_mismatch")
            expected_j = 0
        j_out = step.get("j_out")
        if not isinstance(j_out, int) or not (0 <= j_out < m):
            codes.append("pattern_index_illegal")

    if tuple(collected) != matches_tuple:
        codes.append("matches_mismatch")
    if matches_tuple != naive_matches(text, pattern):
        codes.append("matches_mismatch")
    return _dedupe(codes)


# ===========================================================================
# KMP：手工冻结真值与正常/边界样例
# ===========================================================================

# (name, text, pattern, expected_lps, expected_matches)
KMP_CASES = [
    ("ordinary_fallback", "ababcabca", "abca", (0, 0, 0, 1), (2, 5)),
    ("no_match", "aaaaac", "aab", (0, 1, 0), ()),
    ("repeated_prefix_suffix", "abababab", "abab", (0, 0, 1, 2), (0, 2, 4)),
    ("textbook_fallback", "abcabcabdabca", "abcabd", (0, 0, 0, 1, 2, 0), (3,)),
    ("overlap_aaa", "aaaaa", "aaa", (0, 1, 2), (0, 1, 2)),
    ("overlap_aa", "aaaa", "aa", (0, 1), (0, 1, 2)),
    ("pattern_longer_than_text", "ab", "abc", (0, 0, 0), ()),
    ("single_char_match", "banana", "a", (0,), (1, 3, 5)),
    ("single_char_no_match", "banana", "z", (0,), ()),
    ("empty_text", "", "a", (0,), ()),
    ("empty_pattern", "abc", "", (), ()),
    ("both_empty", "", "", (), ()),
    ("pattern_equals_text", "abc", "abc", (0, 0, 0), (0,)),
    ("deep_fallback", "abcababcabx", "abcabx", (0, 0, 0, 1, 2, 0), (5,)),
    ("multi_fallback_end", "aabaaabaaac", "aabaaab", (0, 1, 0, 1, 2, 2, 3), (0,)),
    ("repeated_fallback", "aaaaaaaaab", "aaaaab", (0, 1, 2, 3, 4, 0), (4,)),
    ("single_text", "a", "a", (0,), (0,)),
    ("mismatch_chain", "aabaabaaa", "aabaa", (0, 1, 0, 1, 2), (0, 3)),
    ("suffix_fallback", "abcabcabx", "abcab", (0, 0, 0, 1, 2), (0, 3)),
    ("second_chain", "ababaababa", "ababa", (0, 0, 1, 2, 3), (0, 5)),
]

# 关键中间步骤冻结真值：
# (case_name, step_index, expected_fields)
KMP_STEP_TRUTH = [
    ("ordinary_fallback", 2, {"j_in": 2, "fallbacks": (0,), "j_compared": 0,
                              "equal": True, "j_out": 1, "match_start": None}),
    ("ordinary_fallback", 5, {"j_in": 3, "fallbacks": (), "j_compared": 3,
                              "equal": True, "j_out": 1, "match_start": 2}),
    ("overlap_aaa", 3, {"j_in": 2, "fallbacks": (), "j_compared": 2,
                        "equal": True, "j_out": 2, "match_start": 1}),
    ("deep_fallback", 5, {"j_in": 5, "fallbacks": (2, 0), "j_compared": 0,
                          "equal": True, "j_out": 1, "match_start": None}),
    ("multi_fallback_end", 10, {"j_in": 6, "fallbacks": (2, 1, 0), "j_compared": 0,
                                "equal": False, "j_out": 0, "match_start": None}),
    ("repeated_fallback", 5, {"j_in": 5, "fallbacks": (4,), "j_compared": 4,
                              "equal": True, "j_out": 5, "match_start": None}),
]


# ===========================================================================
# 测试辅助：从状态提取冻结展示字段
# ===========================================================================

def _preorder_from_state(state):
    nodes = state["nodes"]

    def walk(key):
        if key is None:
            return []
        node = nodes.get(key)
        if node is None:
            return []
        return [key] + walk(node.get("left")) + walk(node.get("right"))

    return walk(state["root"])


def _root_height_from_state(state):
    root = state["root"]
    if root is None:
        return 0
    return state["nodes"][root]["height"]


# ===========================================================================
# AVL：正常与边界样例测试
# ===========================================================================

@pytest.mark.parametrize(
    "name,initial_keys,inserts,init_preorder,rotations,final_preorder,final_height",
    AVL_CASES,
    ids=[case[0] for case in AVL_CASES],
)
def test_avl_trace_matches_frozen_truth_and_invariants(
        name, initial_keys, inserts, init_preorder, rotations, final_preorder, final_height):
    trace = build_avl_trace(initial_keys, inserts)
    assert avl_trace_violations(trace, initial_keys, inserts) == []
    assert _preorder_from_state(trace["initial_state"]) == list(init_preorder)
    got_rotations = tuple(
        None if step["rotation"] is None
        else (step["rotation"]["type"], step["rotation"]["pivot"])
        for step in trace["steps"]
    )
    assert got_rotations == rotations
    final_state = trace["steps"][-1]["state"] if trace["steps"] else trace["initial_state"]
    assert _preorder_from_state(final_state) == list(final_preorder)
    assert _root_height_from_state(final_state) == final_height


@pytest.mark.parametrize(
    "name,step_index,expected_rotation,expected_transient,expected_preorder",
    AVL_STEP_TRUTH,
    ids=[f"{case[0]}#{case[1]}" for case in AVL_STEP_TRUTH],
)
def test_avl_key_intermediate_states_frozen(
        name, step_index, expected_rotation, expected_transient, expected_preorder):
    case = next(case for case in AVL_CASES if case[0] == name)
    _, initial_keys, inserts, _, _, _, _ = case
    trace = build_avl_trace(initial_keys, inserts)
    assert avl_trace_violations(trace, initial_keys, inserts) == []
    step = trace["steps"][step_index]
    got_rotation = None if step["rotation"] is None \
        else (step["rotation"]["type"], step["rotation"]["pivot"])
    assert got_rotation == expected_rotation
    assert step["transient_unbalanced"] == expected_transient
    assert _preorder_from_state(step["state"]) == list(expected_preorder)


@pytest.mark.parametrize("order", list(ORDER_ROTATIONS), ids=lambda order: "-".join(map(str, order)))
def test_avl_six_insertion_orders_share_frozen_shape(order):
    trace = build_avl_trace((), order)
    assert avl_trace_violations(trace, (), order) == []
    step = trace["steps"][-1]
    if ORDER_ROTATIONS[order] is None:
        assert step["rotation"] is None
    else:
        assert step["rotation"] == {
            "pivot": ORDER_ROTATIONS[order][1],
            "type": ORDER_ROTATIONS[order][0],
        }
    final_state = step["state"]
    assert _preorder_from_state(final_state) == ORDER_FINAL_PREORDER
    tree, codes = _avl_state_tree(final_state)
    assert codes == []
    assert tree == ORDER_FINAL_SHAPE


def test_avl_duplicate_key_convention_is_explicit_ignore():
    inserts = (20, 10, 30, 20, 10, 30)
    trace = build_avl_trace((), inserts)
    assert avl_trace_violations(trace, (), inserts) == []
    assert [step["duplicate"] for step in trace["steps"]] == [
        False, False, False, True, True, True,
    ]
    for index in (3, 4, 5):
        step = trace["steps"][index]
        assert step["state"] == trace["steps"][index - 1]["state"]
        assert step["transient_unbalanced"] == ()
        assert step["rotation"] is None


def test_avl_distinguishes_transient_imbalance_from_rebalanced_state():
    initial_keys = (100, 50, 150, 25, 200, 120, 110)
    inserts = (105,)
    trace = build_avl_trace(initial_keys, inserts)
    assert avl_trace_violations(trace, initial_keys, inserts) == []
    step = trace["steps"][0]
    # 普通 BST 插入 105 后，路径上三个节点暂时失衡；旋转后恢复全部平衡。
    assert step["transient_unbalanced"] == ((100, -2), (120, 2), (150, 2))
    assert step["rotation"] == {"pivot": 120, "type": "LL"}
    assert _preorder_from_state(step["state"]) == [100, 50, 25, 150, 110, 105, 120, 200]
    assert _preorder_from_state(trace["initial_state"]) == [100, 50, 25, 150, 120, 110, 200]
    # 暂态本身应违反平衡约束，不能和再平衡后的终态混同。
    transient_state = copy.deepcopy(trace["initial_state"])
    _avl_plain_insert(transient_state, 105)
    _avl_recompute_all(transient_state)
    transient_codes = avl_state_violations(
        transient_state, set(initial_keys) | {105}, require_balanced=True,
    )
    assert "balance_exceeded" in transient_codes


# ===========================================================================
# AVL：错误反例（独立判据必须识别）
# ===========================================================================

def _avl_mutant_cases():
    base_ll = build_avl_trace((), (30, 20, 10))
    base_balanced = build_avl_trace((), (20, 10, 30))
    base_duplicate = build_avl_trace((), (20, 20))
    mutants = []

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["rotation"]["type"] = "RR"
    mutants.append((
        "rotation_type_wrong", mutant, (), (30, 20, 10), ("rotation_mismatch",),
    ))

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["state"] = {
        "root": 30,
        "nodes": {
            30: {"left": 10, "right": None, "parent": None, "height": 3, "balance": 2},
            10: {"left": None, "right": 20, "parent": 30, "height": 2, "balance": -1},
            20: {"left": None, "right": None, "parent": 10, "height": 1, "balance": 0},
        },
    }
    mutants.append((
        "wrong_rotation_direction", mutant, (), (30, 20, 10),
        ("shape_mismatch", "balance_exceeded"),
    ))

    mutant = copy.deepcopy(base_ll)
    state = mutant["steps"][2]["state"]
    del state["nodes"][10]
    state["nodes"][20]["left"] = None
    state["nodes"][20]["balance"] = -1
    mutants.append((
        "lost_subtree", mutant, (), (30, 20, 10), ("node_set_mismatch", "shape_mismatch"),
    ))

    mutant = copy.deepcopy(base_balanced)
    state = mutant["steps"][2]["state"]
    state["nodes"][20]["left"] = 30
    state["nodes"][20]["right"] = 30
    mutants.append((
        "duplicate_child_reference", mutant, (), (20, 10, 30), ("duplicate_or_cycle",),
    ))

    mutant = copy.deepcopy(base_balanced)
    mutant["steps"][2]["state"]["nodes"][10]["right"] = 20
    mutants.append((
        "cycle", mutant, (), (20, 10, 30), ("duplicate_or_cycle",),
    ))

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["state"]["nodes"][20]["height"] = 3
    mutants.append((
        "height_not_updated", mutant, (), (30, 20, 10), ("height_mismatch",),
    ))

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["state"]["nodes"][20]["balance"] = 1
    mutants.append((
        "balance_factor_wrong", mutant, (), (30, 20, 10), ("balance_mismatch",),
    ))

    mutant = copy.deepcopy(base_balanced)
    mutant["steps"][2]["state"]["nodes"][10]["parent"] = 30
    mutants.append((
        "parent_pointer_wrong", mutant, (), (20, 10, 30), ("parent_mismatch",),
    ))

    mutant = copy.deepcopy(base_balanced)
    mutant["steps"][2]["state"] = {
        "root": 20,
        "nodes": {
            20: {"left": 10, "right": None, "parent": None, "height": 3, "balance": 2},
            10: {"left": None, "right": 30, "parent": 20, "height": 2, "balance": -1},
            30: {"left": None, "right": None, "parent": 10, "height": 1, "balance": 0},
        },
    }
    mutants.append((
        "locally_ordered_globally_wrong", mutant, (), (20, 10, 30),
        ("inorder_not_sorted",),
    ))

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["rotation"] = None
    mutant["steps"][2]["state"] = {
        "root": 30,
        "nodes": {
            30: {"left": 20, "right": None, "parent": None, "height": 3, "balance": 2},
            20: {"left": 10, "right": None, "parent": 30, "height": 2, "balance": 1},
            10: {"left": None, "right": None, "parent": 20, "height": 1, "balance": 0},
        },
    }
    mutants.append((
        "missed_rebalance", mutant, (), (30, 20, 10),
        ("balance_exceeded", "rotation_mismatch"),
    ))

    mutant = copy.deepcopy(base_duplicate)
    mutant["steps"][1]["duplicate"] = False
    mutants.append((
        "duplicate_convention_broken", mutant, (), (20, 20),
        ("duplicate_policy_violation",),
    ))

    mutant = copy.deepcopy(base_ll)
    mutant["steps"][2]["transient_unbalanced"] = ((30, 1),)
    mutants.append((
        "transient_balance_wrong", mutant, (), (30, 20, 10), ("transient_mismatch",),
    ))

    mutant = copy.deepcopy(base_balanced)
    mutant["steps"][2]["state"]["nodes"][99] = {
        "left": None, "right": None, "parent": None, "height": 1, "balance": 0,
    }
    mutants.append((
        "unreachable_extra_node", mutant, (), (20, 10, 30),
        ("unreachable_node", "node_set_mismatch"),
    ))

    return mutants


AVL_MUTANTS = _avl_mutant_cases()


@pytest.mark.parametrize(
    "name,mutant,initial_keys,inserts,expected_codes",
    AVL_MUTANTS,
    ids=[case[0] for case in AVL_MUTANTS],
)
def test_avl_error_counterexamples_detected(
        name, mutant, initial_keys, inserts, expected_codes):
    good = build_avl_trace(initial_keys, inserts)
    assert avl_trace_violations(good, initial_keys, inserts) == []
    violations = avl_trace_violations(mutant, initial_keys, inserts)
    assert violations, f"{name} 未被独立判据识别"
    for code in expected_codes:
        assert code in violations, (name, code, violations)


# ===========================================================================
# KMP：正常与边界样例测试
# ===========================================================================

@pytest.mark.parametrize(
    "name,text,pattern,expected_lps,expected_matches",
    KMP_CASES,
    ids=[case[0] for case in KMP_CASES],
)
def test_kmp_trace_matches_frozen_truth_and_invariants(
        name, text, pattern, expected_lps, expected_matches):
    trace = build_kmp_trace(text, pattern)
    assert kmp_trace_violations(trace) == []
    assert trace["lps"] == expected_lps
    assert trace["matches"] == expected_matches
    # 独立交叉核验：定义暴力 LPS 与朴素匹配。
    assert _lps_by_definition(pattern) == expected_lps
    assert naive_matches(text, pattern) == expected_matches


@pytest.mark.parametrize(
    "name,step_index,expected_fields",
    KMP_STEP_TRUTH,
    ids=[f"{case[0]}#{case[1]}" for case in KMP_STEP_TRUTH],
)
def test_kmp_key_intermediate_steps_frozen(name, step_index, expected_fields):
    case = next(case for case in KMP_CASES if case[0] == name)
    _, text, pattern, _, _ = case
    trace = build_kmp_trace(text, pattern)
    assert kmp_trace_violations(trace) == []
    step = trace["steps"][step_index]
    for field, value in expected_fields.items():
        assert step[field] == value, (name, step_index, field, step)


def test_kmp_empty_pattern_convention_explicit():
    trace = build_kmp_trace("abcabc", "")
    assert trace["lps"] == ()
    assert trace["steps"] == []
    assert trace["matches"] == EMPTY_PATTERN_MATCHES
    assert kmp_trace_violations(trace) == []
    # 空文本与空模式同样遵守空模式约定。
    both_empty = build_kmp_trace("", "")
    assert both_empty["steps"] == []
    assert both_empty["matches"] == ()
    assert kmp_trace_violations(both_empty) == []


# ===========================================================================
# KMP：错误反例（独立判据必须识别）
# ===========================================================================

def _kmp_mutant_cases():
    mutants = []

    base_abab = build_kmp_trace("abababab", "abab")
    mutant = copy.deepcopy(base_abab)
    mutant["lps"] = (0, 0, 1, 1)
    mutants.append(("lps_wrong_value", "abababab", "abab", mutant, ("lps_mismatch",)))

    mutant = copy.deepcopy(base_abab)
    mutant["lps"] = (0, 5, 1, 2)
    mutants.append((
        "lps_out_of_range", "abababab", "abab", mutant, ("lps_range", "lps_mismatch"),
    ))

    base_deep = build_kmp_trace("abcababcabx", "abcabx")
    mutant = copy.deepcopy(base_deep)
    mutant["steps"][5]["fallbacks"] = (3, 0)
    mutant["steps"][5]["j_compared"] = 3
    mutants.append(("fallback_wrong_position", "abcababcabx", "abcabx", mutant,
                    ("fallback_mismatch",)))

    base_overlap = build_kmp_trace("aaaaa", "aaa")
    mutant = copy.deepcopy(base_overlap)
    mutant["steps"][2]["j_out"] = 0
    mutant["steps"][3].update(
        {"j_in": 0, "j_compared": 0, "j_out": 1, "match_start": None},
    )
    mutant["steps"][4].update(
        {"j_in": 1, "j_compared": 1, "j_out": 2, "match_start": None},
    )
    mutant["matches"] = (0,)
    mutants.append(("missed_overlap_match", "aaaaa", "aaa", mutant,
                    ("transition_mismatch", "matches_mismatch")))

    mutant = copy.deepcopy(base_overlap)
    mutant["steps"][3]["fallbacks"] = (1,)
    mutant["steps"][3]["j_compared"] = 1
    mutants.append(("spurious_fallback_on_equal", "aaaaa", "aaa", mutant,
                    ("fallback_mismatch",)))

    base_ordinary = build_kmp_trace("ababcabca", "abca")
    mutant = copy.deepcopy(base_ordinary)
    mutant["steps"][2]["text_index"] = 3
    mutants.append(("text_pointer_sequence_wrong", "ababcabca", "abca", mutant,
                    ("step_index_sequence",)))

    mutant = copy.deepcopy(base_ordinary)
    mutant["steps"] = mutant["steps"][:4]
    mutant["matches"] = ()
    mutants.append(("early_termination", "ababcabca", "abca", mutant,
                    ("termination_incomplete",)))

    base_boundary = build_kmp_trace("xxabc", "abc")
    mutant = copy.deepcopy(base_boundary)
    mutant["steps"][4]["match_start"] = 1
    mutant["matches"] = (1,)
    mutants.append(("match_start_offset", "xxabc", "abc", mutant,
                    ("transition_mismatch", "matches_mismatch")))

    mutant = copy.deepcopy(base_overlap)
    mutant["steps"][1]["j_out"] = 3
    mutants.append(("pattern_index_out_of_range", "aaaaa", "aaa", mutant,
                    ("pattern_index_illegal",)))

    base_single = build_kmp_trace("banana", "a")
    mutant = copy.deepcopy(base_single)
    mutant["steps"][1]["equal"] = False
    mutants.append(("equal_flag_wrong", "banana", "a", mutant,
                    ("comparison_mismatch",)))

    base_empty_pattern = build_kmp_trace("abc", "")
    mutant = copy.deepcopy(base_empty_pattern)
    mutant["matches"] = (0,)
    mutants.append(("empty_pattern_extra_match", "abc", "", mutant,
                    ("empty_pattern_convention",)))

    mutant = copy.deepcopy(base_ordinary)
    mutant["steps"][5]["match_start"] = None
    mutants.append(("missing_match_record", "ababcabca", "abca", mutant,
                    ("transition_mismatch", "matches_mismatch")))

    return mutants


KMP_MUTANTS = _kmp_mutant_cases()


@pytest.mark.parametrize(
    "name,text,pattern,mutant,expected_codes",
    KMP_MUTANTS,
    ids=[case[0] for case in KMP_MUTANTS],
)
def test_kmp_error_counterexamples_detected(name, text, pattern, mutant, expected_codes):
    good = build_kmp_trace(text, pattern)
    assert kmp_trace_violations(good) == []
    violations = kmp_trace_violations(mutant)
    assert violations, f"{name} 未被独立判据识别"
    for code in expected_codes:
        assert code in violations, (name, code, violations)


def test_avl_all_six_key_orders():
    # 六个不同键的所有插入次序，覆盖多层子树重接。
    for order in permutations(range(1, 7)):
        trace = build_avl_trace((), order)
        assert avl_trace_violations(trace, (), order) == [], order


def test_kmp_small_binary_alphabet_exhaustive():
    def words(limit):
        for length in range(limit + 1):
            for chars in product("ab", repeat=length):
                yield "".join(chars)

    for text in words(5):
        for pattern in words(4):
            trace = build_kmp_trace(text, pattern)
            assert kmp_trace_violations(trace) == [], (text, pattern)
            assert trace["matches"] == naive_matches(text, pattern), (text, pattern)
