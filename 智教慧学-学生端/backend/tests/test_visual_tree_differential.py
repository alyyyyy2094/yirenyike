"""二叉树遍历参考程序的独立交叉校验。"""
import copy
import random

import pytest

from app.services.visual_oracle import traversal_cases

ORDER_KEYS = ("preorder", "inorder", "postorder")
STRUCTURE_KEYS = ("treeRoot", "treeLinks")
ALLOWED_SELECTORS = {"#target", "#label", "#addLeft", "#addRight", "#deleteLeaf", "#reset"}
MAX_NODES = 32
RANDOM_SEED = 20261220


def _iter_orders(root, nodes):
    """用独立数据表示和迭代遍历计算先中后序，不调用生产遍历辅助函数。"""
    preorder = []
    stack = [root]
    while stack:
        node = stack.pop()
        preorder.append(node)
        left, right = nodes[node]
        if right is not None:
            stack.append(right)
        if left is not None:
            stack.append(left)

    inorder = []
    stack = []
    node = root
    while stack or node is not None:
        while node is not None:
            stack.append(node)
            node = nodes[node][0]
        node = stack.pop()
        inorder.append(node)
        node = nodes[node][1]

    postorder = []
    stack = [(root, False)]
    while stack:
        node, expanded = stack.pop()
        if expanded:
            postorder.append(node)
            continue
        left, right = nodes[node]
        stack.append((node, True))
        if right is not None:
            stack.append((right, False))
        if left is not None:
            stack.append((left, False))
    return {"preorder": preorder, "inorder": inorder, "postorder": postorder}


def _links_to_nodes(links):
    return {key: (pair[0], pair[1]) for key, pair in links.items()}


def _nodes_to_links(nodes):
    return {key: [left, right] for key, (left, right) in nodes.items()}


def _check_expected(expected, root, nodes, *, require_orders=True, require_structure=False):
    assert isinstance(expected, dict) and expected, "预期必须是非空对象"
    assert set(expected) <= set(ORDER_KEYS) | set(STRUCTURE_KEYS), "出现树协议以外的预期字段"
    if require_orders:
        assert set(ORDER_KEYS) <= set(expected), "三序预期必须完整"
    if require_structure:
        assert set(STRUCTURE_KEYS) <= set(expected), "拒绝动作必须核对根与完整连接关系"
    orders = _iter_orders(root, nodes)
    for key in ORDER_KEYS:
        if key in expected:
            assert expected[key] == orders[key], f"{key} 与独立迭代遍历不一致"
    if "treeRoot" in expected:
        assert expected["treeRoot"] == root, "根标识不一致"
    if "treeLinks" in expected:
        assert expected["treeLinks"] == _nodes_to_links(nodes), "完整连接关系不一致"


def _new_stats():
    return {
        "accepted_add_left": 0,
        "accepted_add_right": 0,
        "accepted_delete": 0,
        "restorations": 0,
        "rejected_add": 0,
        "rejected_delete_root": 0,
        "rejected_delete_nonleaf": 0,
        "reset": 0,
        "filled_labels": [],
    }


def _verify_cases(initial_root, initial_links, cases, stats=None):
    """独立解释生成的 select、fill、click 动作并核对逐步预期与终态。"""
    assert isinstance(cases, list) and cases, "用例列表不能为空"
    if stats is None:
        stats = _new_stats()
    initial_nodes = _links_to_nodes(initial_links)
    for case in cases:
        assert isinstance(case, dict), "用例必须为对象"
        steps = case.get("steps")
        assert isinstance(steps, list) and steps, "用例必须有动作"
        root = initial_root
        nodes = dict(initial_nodes)
        selected = None
        fill_value = None
        pending_inserts = []
        last_click_rejected = False
        for step in steps:
            assert isinstance(step, dict), "动作必须为对象"
            action = step.get("action")
            selector = step.get("selector")
            value = step.get("value", "")
            assert action in ("select", "fill", "click"), "树协议不支持该动作"
            assert selector in ALLOWED_SELECTORS, "树协议不支持该控件"
            assert isinstance(value, str), "动作取值必须为字符串"

            before_orders = None
            if action in ("select", "fill"):
                before_orders = _iter_orders(root, nodes)

            accepted = None
            if action == "select":
                assert selector == "#target", "select 只能选择目标节点"
                assert value in nodes, "select 只能选择已有节点"
                selected = value
                last_click_rejected = False
            elif action == "fill":
                assert selector == "#label", "fill 只能填写新节点标识"
                fill_value = value
                last_click_rejected = False
            else:
                assert value == "", "click 不应携带非空取值"
                if selector in ("#addLeft", "#addRight"):
                    side = 0 if selector == "#addLeft" else 1
                    assert selected is not None and selected in nodes, "插入前必须选中已有节点"
                    assert fill_value is not None, "插入前必须填写新节点标识"
                    left, right = nodes[selected]
                    occupied = (left if side == 0 else right) is not None
                    duplicate = fill_value in nodes
                    accepted = not (occupied or duplicate)
                    if accepted:
                        nodes = dict(nodes)
                        nodes[selected] = (fill_value, right) if side == 0 else (left, fill_value)
                        nodes[fill_value] = (None, None)
                        pending_inserts.append(fill_value)
                        stats["accepted_add_left" if side == 0 else "accepted_add_right"] += 1
                    else:
                        stats["rejected_add"] += 1
                elif selector == "#deleteLeaf":
                    assert selected is not None and selected in nodes, "删除前必须选中已有节点"
                    left, right = nodes[selected]
                    rejected = selected == root or left is not None or right is not None
                    accepted = not rejected
                    if accepted:
                        removed = selected
                        nodes = dict(nodes)
                        del nodes[removed]
                        parent_key = None
                        parent_pair = None
                        for key, (parent_left, parent_right) in nodes.items():
                            if parent_left == removed:
                                parent_key, parent_pair = key, (None, parent_right)
                                break
                            if parent_right == removed:
                                parent_key, parent_pair = key, (parent_left, None)
                                break
                        assert parent_key is not None, "非根叶子必须存在父节点"
                        nodes[parent_key] = parent_pair
                        if removed in pending_inserts:
                            pending_inserts.remove(removed)
                            if not pending_inserts:
                                assert (root == initial_root and nodes == initial_nodes), (
                                    "删除先前插入的叶子后未恢复初始结构"
                                )
                                stats["restorations"] += 1
                        selected = None
                        stats["accepted_delete"] += 1
                    else:
                        if selected == root:
                            stats["rejected_delete_root"] += 1
                        else:
                            stats["rejected_delete_nonleaf"] += 1
                elif selector == "#reset":
                    accepted = True
                    root = initial_root
                    nodes = dict(initial_nodes)
                    selected = None
                    fill_value = None
                    pending_inserts.clear()
                    assert _iter_orders(root, nodes) == _iter_orders(initial_root, initial_nodes)
                    stats["reset"] += 1
                else:
                    raise AssertionError("click 控件不受树协议支持")
                last_click_rejected = accepted is False

            if action in ("select", "fill"):
                assert _iter_orders(root, nodes) == before_orders, "选择或输入不应改变树结构"
                if action == "fill":
                    stats["filled_labels"].append(value)

            if "expected" in step:
                _check_expected(
                    step["expected"],
                    root,
                    nodes,
                    require_orders=(action == "click"),
                    require_structure=(action == "click" and accepted is False),
                )

        _check_expected(
            case.get("expected"),
            root,
            nodes,
            require_orders=True,
            require_structure=last_click_rejected,
        )
    return stats


def _verify_tree(state, stats=None):
    snapshot = copy.deepcopy(state)
    cases = traversal_cases(state)
    assert state == snapshot, "用例生成不应修改输入状态"
    stats = _verify_cases(state["treeRoot"], state["treeLinks"], cases, stats)
    assert state == snapshot, "交叉校验不应修改输入状态"
    return stats


def _assert_tree_coverage(state, stats):
    assert stats["accepted_add_left"] >= 1
    assert stats["accepted_add_right"] >= 1
    assert stats["accepted_delete"] >= 1
    assert stats["restorations"] >= 2, "成功编辑后应核对三序与恢复"
    assert stats["rejected_delete_root"] >= 1, "必须覆盖删除根拒绝"
    occupied = any(
        child is not None
        for pair in state["treeLinks"].values()
        for child in pair
    )
    if occupied:
        assert stats["rejected_add"] >= 1, "存在已有孩子时必须覆盖覆盖孩子拒绝"


def _state(root, nodes, order=None):
    keys = list(nodes) if order is None else list(order)
    return {
        "traversalKind": "tree-v1",
        "treeRoot": root,
        "treeLinks": {key: [nodes[key][0], nodes[key][1]] for key in keys},
    }


ASYMMETRIC_NODES = {
    "rootK": ("z9", "a2"),
    "z9": ("M7", "0b"),
    "M7": ("Bx", None),
    "0b": (None, None),
    "a2": (None, "Q1"),
    "Bx": (None, None),
    "Q1": ("c", None),
    "c": (None, None),
}


def _chain_nodes(keys):
    nodes = {}
    for index, key in enumerate(keys):
        if index + 1 < len(keys):
            child = keys[index + 1]
            nodes[key] = (child, None) if index % 2 == 0 else (None, child)
        else:
            nodes[key] = (None, None)
    return nodes


def _valid_fixtures():
    return [
        ("single", _state("R", {"R": (None, None)})),
        ("left_chain", _state("m4", {
            "m4": ("z1", None),
            "z1": ("A0", None),
            "A0": ("k9", None),
            "k9": (None, None),
        }, order=["k9", "A0", "m4", "z1"])),
        ("right_chain", _state("a2", {
            "a2": (None, "Z9"),
            "Z9": (None, "m"),
            "m": (None, "0x"),
            "0x": (None, None),
        }, order=["m", "0x", "a2", "Z9"])),
        ("asymmetric_nonlex", _state(
            "rootK",
            ASYMMETRIC_NODES,
            order=["c", "rootK", "Q1", "Bx", "0b", "z9", "a2", "M7"],
        )),
        ("asymmetric_shuffled_keys", _state(
            "rootK",
            ASYMMETRIC_NODES,
            order=["M7", "a2", "c", "0b", "z9", "Q1", "rootK", "Bx"],
        )),
        ("max_nodes_chain", _state(
            "Z",
            _chain_nodes(list("ZYXWVUTSRQPONMLKJIHGFEDCBA987654")),
            order=list("4ZYXWVUTSRQPONMLKJIHGFEDCBA98765"),
        )),
    ]


@pytest.mark.parametrize("state", [fixture[1] for fixture in _valid_fixtures()],
                         ids=[fixture[0] for fixture in _valid_fixtures()])
def test_reference_tree_cases_follow_protocol(state):
    stats = _verify_tree(state)
    _assert_tree_coverage(state, stats)


def test_key_order_does_not_change_computed_orders():
    base_keys = list(ASYMMETRIC_NODES)
    permutations = [
        base_keys,
        list(reversed(base_keys)),
        base_keys[3:] + base_keys[:3],
    ]
    for order in permutations:
        state = _state("rootK", ASYMMETRIC_NODES, order=order)
        assert list(state["treeLinks"].keys()) == order
        stats = _verify_tree(state)
        _assert_tree_coverage(state, stats)


def test_candidate_label_collision_skips_occupied_identifiers():
    keys = list("ZYXWVUTSRQPONMLKJIHGFEDCBA987654")
    assert len(keys) == MAX_NODES
    state = _state("Z", _chain_nodes(keys), order=list(reversed(keys)))
    stats = _verify_tree(state)
    _assert_tree_coverage(state, stats)
    assert stats["filled_labels"], "应至少填写一次新节点标识"
    assert not (set(stats["filled_labels"]) & set(keys)), "候选标签与已有节点碰撞"


def test_case_generation_does_not_mutate_input_state():
    state = _state("rootK", ASYMMETRIC_NODES,
                   order=["c", "rootK", "Q1", "Bx", "0b", "z9", "a2", "M7"])
    snapshot = copy.deepcopy(state)
    cases = traversal_cases(state)
    assert state == snapshot
    _verify_cases(state["treeRoot"], state["treeLinks"], cases)
    assert state == snapshot


def test_case_generation_ignores_claimed_traversal_fields():
    state = _state("rootK", ASYMMETRIC_NODES)
    state.update({"preorder": ["wrong"], "inorder": ["wrong"], "postorder": ["wrong"]})
    stats = _verify_tree(state)
    _assert_tree_coverage(state, stats)


def _random_shape(rng, size):
    children = {0: [None, None]}
    slots = [(0, 0), (0, 1)]
    for index in range(1, size):
        slot_position = rng.randrange(len(slots))
        parent, side = slots.pop(slot_position)
        children[parent][side] = index
        children[index] = [None, None]
        slots.extend([(index, 0), (index, 1)])
    return children


def _shape_signature(root, children):
    signature = {}
    stack = [(root, False)]
    while stack:
        node, expanded = stack.pop()
        if expanded:
            left, right = children[node]
            signature[node] = (
                signature[left] if left is not None else None,
                signature[right] if right is not None else None,
            )
            continue
        stack.append((node, True))
        left, right = children[node]
        if right is not None:
            stack.append((right, False))
        if left is not None:
            stack.append((left, False))
    return signature[root]


def _random_labels(rng, size):
    prefixes = ["z", "A", "m", "Q", "0", "x", "B", "7", "k", "R", "2", "y", "C", "p", "8", "M"]
    labels = []
    seen = set()
    while len(labels) < size:
        label = f"{rng.choice(prefixes)}{rng.randrange(100000)}"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    rng.shuffle(labels)
    return labels


def _build_random_tree(rng, children, size):
    labels = _random_labels(rng, size)
    label_to_index = {label: index for index, label in enumerate(labels)}
    key_order = list(labels)
    rng.shuffle(key_order)
    links = {}
    for label in key_order:
        left, right = children[label_to_index[label]]
        links[label] = [
            labels[left] if left is not None else None,
            labels[right] if right is not None else None,
        ]
    return {
        "traversalKind": "tree-v1",
        "treeRoot": labels[0],
        "treeLinks": links,
    }


def _generated_trees(count=60):
    rng = random.Random(RANDOM_SEED)
    shapes = []
    signatures = set()
    attempts = 0
    while len(shapes) < count and attempts < 5000:
        attempts += 1
        size = rng.randint(1, MAX_NODES)
        children = _random_shape(rng, size)
        signature = _shape_signature(0, children)
        if signature in signatures:
            continue
        signatures.add(signature)
        shapes.append((children, size))
    assert len(shapes) >= 50, "固定种子未生成至少 50 棵结构不同的合法树"
    assert len({_shape_signature(0, children) for children, _ in shapes}) == len(shapes)
    return [_build_random_tree(rng, children, size) for children, size in shapes]


def test_fixed_seed_generates_distinct_trees():
    states = _generated_trees()
    assert len(states) >= 50
    for state in states:
        assert 1 <= len(state["treeLinks"]) <= MAX_NODES
        stats = _verify_tree(state)
        _assert_tree_coverage(state, stats)


INVALID_TREES = {
    "duplicate_parent": {
        "treeRoot": "A",
        "treeLinks": {"A": ["B", "C"], "B": [None, "D"], "C": ["D", None], "D": [None, None]},
    },
    "duplicate_child_same_parent": {
        "treeRoot": "A",
        "treeLinks": {"A": ["B", "B"], "B": [None, None]},
    },
    "self_cycle": {"treeRoot": "A", "treeLinks": {"A": ["A", None]}},
    "two_node_cycle": {
        "treeRoot": "A",
        "treeLinks": {"A": ["B", None], "B": ["A", None]},
    },
    "unreachable_isolated": {
        "treeRoot": "A",
        "treeLinks": {"A": [None, None], "B": [None, None]},
    },
    "unreachable_branch": {
        "treeRoot": "A",
        "treeLinks": {
            "A": ["B", "C"], "B": [None, None], "C": [None, None], "D": ["E", None],
            "E": [None, None],
        },
    },
    "missing_child_reference": {
        "treeRoot": "A",
        "treeLinks": {"A": ["ghost", None]},
    },
    "missing_child_reference_right": {
        "treeRoot": "A",
        "treeLinks": {"A": [None, "ghost"]},
    },
    "missing_root": {"treeRoot": "R", "treeLinks": {"A": [None, None]}},
    "empty_links": {"treeRoot": "A", "treeLinks": {}},
    "too_many_nodes": {
        "treeRoot": "n0",
        "treeLinks": {
            **{f"n{i}": [f"n{i + 1}", None] for i in range(MAX_NODES)},
            f"n{MAX_NODES}": [None, None],
        },
    },
    "identifier_too_long": {
        "treeRoot": "A",
        "treeLinks": {"A": ["B" * 25, None], "B" * 25: [None, None]},
    },
    "children_wrong_length": {"treeRoot": "A", "treeLinks": {"A": ["B"], "B": [None, None]}},
}


@pytest.mark.parametrize("state", list(INVALID_TREES.values()), ids=list(INVALID_TREES))
def test_invalid_tree_inputs_are_rejected_without_mutation(state):
    state = {"traversalKind": "tree-v1", **copy.deepcopy(state)}
    snapshot = copy.deepcopy(state)
    with pytest.raises(ValueError):
        traversal_cases(state)
    assert state == snapshot, "拒绝无效树时不应修改输入"


def _tree_fixture_cases():
    state = _state("rootK", ASYMMETRIC_NODES,
                   order=["c", "rootK", "Q1", "Bx", "0b", "z9", "a2", "M7"])
    return state, traversal_cases(state)


def _expected_steps(cases):
    for case in cases:
        for step in case["steps"]:
            if "expected" in step:
                yield step


@pytest.mark.parametrize("order_key", ORDER_KEYS)
def test_tampered_frame_orders_are_detected(order_key):
    state, cases = _tree_fixture_cases()
    tampered = copy.deepcopy(cases)
    step = next(item for item in _expected_steps(tampered)
                if order_key in item["expected"] and len(item["expected"][order_key]) >= 2)
    values = step["expected"][order_key]
    step["expected"][order_key] = [values[1], values[0], *values[2:]]
    with pytest.raises(AssertionError):
        _verify_cases(state["treeRoot"], state["treeLinks"], tampered)
    _verify_cases(state["treeRoot"], state["treeLinks"], cases)


def test_tampered_terminal_orders_are_detected():
    state, cases = _tree_fixture_cases()
    tampered = copy.deepcopy(cases)
    values = tampered[0]["expected"]["inorder"]
    assert len(values) >= 2
    tampered[0]["expected"]["inorder"] = [values[1], values[0], *values[2:]]
    with pytest.raises(AssertionError):
        _verify_cases(state["treeRoot"], state["treeLinks"], tampered)


def test_tampered_frame_structure_is_detected():
    state, cases = _tree_fixture_cases()
    tampered = copy.deepcopy(cases)
    step = next(item for item in _expected_steps(tampered) if "treeLinks" in item["expected"])
    links = step["expected"]["treeLinks"]
    owner = next(key for key, pair in links.items() if pair[0] is not None or pair[1] is not None)
    side = 0 if links[owner][0] is not None else 1
    links[owner][side] = None
    with pytest.raises(AssertionError):
        _verify_cases(state["treeRoot"], state["treeLinks"], tampered)
    _verify_cases(state["treeRoot"], state["treeLinks"], cases)
