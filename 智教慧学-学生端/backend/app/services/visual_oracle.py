"""共享栈、同图遍历和二叉树编辑的独立参考演算。"""
import hashlib
import json
import re
from dataclasses import dataclass


class OracleConflict(RuntimeError):
    """运行前测试本身不一致，不应驱动制品修复。"""


class _RestoreConflict(OracleConflict, ValueError):
    """恢复检查点非法，同时保持历史调用方的 ValueError 兼容。"""


@dataclass(frozen=True)
class FrozenCases:
    _payload: str
    _references: int

    @property
    def cases(self):
        # 每次向运行器交付独立副本，重试不能继承上一次的写入。
        return json.loads(self._payload)

    @property
    def evidence(self):
        raw = f"v1:{self._references}:{self._payload}".encode("utf-8")
        return dict(scope="limited", sha256=hashlib.sha256(raw).hexdigest(),
                    reference_count=self._references, case_count=len(self.cases),
                    basis="independent_reference" if self._references else "observations_only")


def _same_value(left, right):
    # 浏览器数值不区分整数和浮点，但布尔值不能充当数字。
    if type(left) is not type(right):
        return type(left) in (int, float) and type(right) in (int, float) and left == right
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_value(left[k], right[k]) for k in left)
    return left == right


def same_value(left, right):
    """对外提供与冻结器一致的类型感知值比较，供管线与审计复用。"""
    return _same_value(left, right)


def _validate_expected_value(value, depth=0):
    """拒绝非字符串对象键、非有限数值与不可 JSON 化的值，避免序列化时类型混同。"""
    if depth > 128:
        raise OracleConflict("验证用例不能安全序列化")
    if value is None or type(value) in (bool, int, str):
        return
    if type(value) is float:
        if value != value or value in (float("inf"), float("-inf")):
            raise OracleConflict("验证用例不能安全序列化")
        return
    if type(value) is list:
        for item in value:
            _validate_expected_value(item, depth + 1)
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise OracleConflict("用例预期键必须为字符串")
            _validate_expected_value(item, depth + 1)
        return
    raise OracleConflict("验证用例不能安全序列化")


def _validate_case_payload(case):
    if not isinstance(case, dict):
        return
    steps = case.get("steps")
    if "restoreAfter" in case:
        position = case["restoreAfter"]
        if (type(position) is not int or not isinstance(steps, list)
                or not 1 <= position <= len(steps) or not isinstance(steps[position - 1], dict)
                or not isinstance(steps[position - 1].get("expected"), dict)):
            raise _RestoreConflict("恢复检查点无效")
    if isinstance(case.get("expected"), dict):
        _validate_expected_value(case["expected"])
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict) and "expected" in step and isinstance(step["expected"], dict):
                _validate_expected_value(step["expected"])


def freeze_cases(reference: list[dict], cases: list[dict], *, static=False) -> FrozenCases:
    """按实际动作前缀核对独立参考、动态用例的交集，绝不取制品输出当作预期。"""
    if not isinstance(reference, list) or not isinstance(cases, list) or not (reference or cases):
        raise OracleConflict("验证用例缺失")
    suite = reference + cases
    for case in suite:
        _validate_case_payload(case)
        if isinstance(case, dict) and "resumeOnly" in case:
            steps, cut = case.get("steps"), case.get("restoreAfter")
            if (case["resumeOnly"] is not True or not isinstance(steps, list)
                    or type(cut) is not int or not 1 <= cut < len(steps)
                    or not case.get("expected") or not isinstance(case["expected"], dict)
                    or any(not isinstance(s, dict) or s.get("action") not in ("fill", "select", "click")
                           or ("expected" in s) != (i == cut) for i, s in enumerate(steps, 1))
                    or steps[cut-1]["expected"] != {} or steps[cut-1]["action"] != "click"
                    or steps[-1]["action"] != "click"):
                raise _RestoreConflict("续做断点无效")
            original = [{k: v for k, v in s.items() if k != "expected"} for s in steps]
            if not any(isinstance(base, dict) and "restoreAfter" not in base
                       and base.get("steps") == original and _same_value(base.get("expected"), case["expected"])
                       for base in suite):
                raise _RestoreConflict("续做缺少同操作同终态的原用例")
    try:
        payload = json.dumps(reference + cases, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError) as exc:
        raise OracleConflict("验证用例不能安全序列化") from exc
    assertions = {}

    def check(path, expected, index):
        if not isinstance(expected, dict):
            raise OracleConflict("预期必须为对象")
        for field, value in expected.items():
            if type(field) is not str:
                raise OracleConflict("用例预期键必须为字符串")
            key = (tuple(path), field)
            if key in assertions:
                previous, other = assertions[key]
                if not _same_value(value, other):
                    origin = "独立参考" if previous < len(reference) else "动态用例"
                    raise OracleConflict(f"{origin}与用例预期冲突：第{previous+1}和{index+1}例，第{len(path)}步")
            else:
                assertions[key] = index, value

    for index, case in enumerate(json.loads(payload)):
        if not isinstance(case, dict) or not isinstance(case.get("name"), str) or not case["name"].strip():
            raise OracleConflict("用例缺少名称")
        steps = case.get("steps")
        if not isinstance(steps, list) or (not static and (not steps or not case.get("expected"))):
            raise OracleConflict("交互用例缺少动作或预期")
        restore_after = case.get("restoreAfter")
        if type(restore_after) is not int or restore_after < 1 or restore_after > len(steps):
            restore_after = None
        path = []
        for position, step in enumerate(steps, 1):
            if not isinstance(step, dict):
                raise OracleConflict("动作格式无效")
            action, selector = step.get("action"), step.get("selector")
            value = step.get("value", "") if action in ("select", "fill") else ""
            if (action not in ("click", "advance", "select", "fill") or not isinstance(value, str)
                    or not isinstance(selector, str) or not re.fullmatch(r"[#.][a-zA-Z_][\w-]{0,79}", selector, re.ASCII)):
                raise OracleConflict("动作或控件不符合运行器要求")
            path.append((action, selector, value))
            if "expected" in step:
                check(path, step["expected"], index)
                if position == restore_after:
                    path.append(("restore",))
        check(path, case.get("expected"), index)
    return FrozenCases(payload, len(reference))


def reference_cases(instruction: str, product: dict, *, slot=None, multi=False) -> list[dict]:
    spec = product.get("shared_stack")
    if spec is None:
        # 多槽仅检查当前目标，避免将其他槽或已否定的目标当作硬约束。
        slot = slot or {}
        target = slot.get("form", "") if multi else instruction
        target = re.sub(r"(?:不要|不需要|不是|不用|取消|去掉|别用)\s*(?:共享栈|双向栈|shared\s*stack)", "", target, flags=re.I)
        if slot.get("state_schema") == "shared.stack.v1" or re.search(
                r"共享栈|双向栈|栈.{0,12}(共用|共享).{0,6}(空间|数组|存储)|shared\s*stack", target, re.I):
            raise ValueError("共享存储实验缺少 shared_stack 控件与状态映射")
        return []
    fields = ("cells", "left", "right", "accepted", "removed")
    controls = ("input", "push_left", "push_right", "pop_left", "pop_right", "reset")
    capacity = spec.get("capacity")
    if type(capacity) is not int or not 1 <= capacity <= 16:
        raise ValueError("共享栈验证容量应在 1 到 16 之间")
    for keys, pattern in ((fields, r"[a-zA-Z]\w{0,48}"), (controls, r"#[a-zA-Z]\w{0,48}")):
        names = [spec.get(k) for k in keys]
        if not all(isinstance(k, str) and re.fullmatch(pattern, k, re.ASCII) for k in names) or len(set(names)) != len(names):
            raise ValueError("共享栈控件或状态映射无效")

    def build(name, operations):
        steps = []
        stacks = [[], []]
        for i, op in enumerate(operations):
            removed = None
            target = stacks[int(op.islower())]
            if op == "!":
                stacks = [[], []]
                action, accepted = "reset", True
            elif op.lower() == "p":
                action = "push_left" if op == "P" else "push_right"
                accepted = sum(map(len, stacks)) < capacity
                value = i % 9 + 1
                steps.append(dict(action="fill", selector=spec["input"], value=str(value)))
                if accepted:
                    target.append(value)
            else:
                action = "pop_left" if op == "O" else "pop_right"
                accepted = bool(target)
                if accepted:
                    removed = target.pop()
            left, right = stacks
            cells = left + [None] * (capacity-len(left)-len(right)) + right[::-1]
            values = (cells, len(left)-1, capacity-len(right), accepted, removed)
            expected = {spec[key]: value for key, value in zip(fields, values)}
            steps.append(dict(action="click", selector=spec[action], value="", expected=expected))
        return dict(name=name, steps=steps, expected=steps[-1]["expected"])

    # 大写操作左端，小写操作右端。先交替占满，再跨端复用最后释放的单元。
    cases = [
        build("相向增长、双端拒满和跨端复用", ("Pp"*capacity)[:capacity]+"Pp"+("oP" if capacity > 1 else "Op")),
        build("左侧独占并拒绝第一个越界写入", "Oo"+"P"*capacity+"P"),
        build("复位后右侧独占、拒满并出栈", "P!"+"p"*capacity+"po"),
    ]

    # 满栈后重建沙箱，恢复后还须拒绝两侧越界写入并允许跨端复用。
    cases[0]["restoreAfter"] = 2 * capacity
    return cases


def shared_stack_covered(product: dict, discovery: dict) -> bool:
    """仅在独立参考已校验映射、且页面恰好实现完整空双栈协议时省去首轮出题。"""
    mapping = product.get("shared_stack")
    if not isinstance(mapping, dict):
        return False
    controls = discovery.get("controls")
    if not isinstance(controls, list) or len(controls) != 6:
        return False
    expected = {mapping["input"][1:]: "INPUT"}
    for role in ("push_left", "push_right", "pop_left", "pop_right", "reset"):
        expected[mapping[role][1:]] = "BUTTON"
    for control in controls:
        if not isinstance(control, dict) or control.get("disabled") is not False:
            return False
        name = control.get("id")
        if type(name) is not str or name not in expected or expected.pop(name) != control.get("tag"):
            return False
    capacity = mapping["capacity"]
    empty = {
        mapping["cells"]: [None] * capacity, mapping["left"]: -1, mapping["right"]: capacity,
        mapping["accepted"]: True, mapping["removed"]: None,
    }
    return (set(product.get("snapshot_fields") or {}) == set(empty)
            and same_value(discovery.get("initial"), empty))


TRAVERSAL_SCHEMAS = {"traversal.graph.v1": "graph-v1", "traversal.tree.v1": "tree-v1"}


def traversal_cases(state: dict, schema: str = "") -> list[dict]:
    """仅取初始输入，独立演算，不读取制品的结果字段。"""
    required = TRAVERSAL_SCHEMAS.get(schema)
    if required and (not isinstance(state, dict) or state.get("traversalKind") != required):
        raise ValueError(f"初始快照应声明 traversalKind={required}，并提供相应输入")
    if not isinstance(state, dict):
        return []
    kind = state.get("traversalKind")
    if kind not in ("graph-v1", "tree-v1"):
        return []
    graph = kind == "graph-v1"
    links = state.get("adjacency" if graph else "treeLinks")
    root = state.get("start" if graph else "treeRoot")
    if (not isinstance(links, dict) or not 1 <= len(links) <= 32
            or not isinstance(root, str) or root not in links
            or any(not isinstance(k, str) or not 1 <= len(k) <= 24 for k in links)):
        raise ValueError("请核对遍历输入的根、节点标识与规模")
    for children in links.values():
        if (not isinstance(children, list) or len(children) > 32
                or (not graph and len(children) != 2)
                or any((graph or child is not None) and
                       (not isinstance(child, str) or child not in links) for child in children)):
            raise ValueError("邻接表或左右孩子引用无效")

    def click(selector, expected):
        return dict(action="click", selector=selector, expected=expected)

    def case(name, steps):
        return dict(name=name, steps=steps, expected=steps[-1]["expected"])

    if graph:
        bfs = [root]
        dfs = []

        def visit(node):
            if node not in dfs:
                dfs.append(node)
                for child in links[node]:
                    visit(child)

        visit(root)
        for node in bfs:
            for child in links[node]:
                if child not in bfs:
                    bfs.append(child)
        steps = [click("#next", dict(bfsOrder=bfs[:i], dfsOrder=dfs[:i]))
                 for i in range(1, len(bfs)+1)]
        return [case("逐步核对同图广搜与深搜", steps),
                case("直接完成再复位", [click("#runAll", steps[-1]["expected"]),
                                       click("#reset", dict(bfsOrder=[], dfsOrder=[]))])]

    def orders(tree):
        pre, mid, post = [], [], []

        def walk(node):
            if node is None:
                return
            if node in pre:
                raise ValueError("二叉树有环或重复父节点")
            pre.append(node)
            walk(tree[node][0])
            mid.append(node)
            walk(tree[node][1])
            post.append(node)

        walk(root)
        if len(pre) != len(tree):
            raise ValueError("存在不可达的二叉树节点")
        return dict(preorder=pre, inorder=mid, postorder=post)

    initial = orders(links)
    leaf = next(k for k, pair in links.items() if pair == [None, None])
    label = next(chr(i) for i in range(90, 32, -1) if chr(i).isalnum() and chr(i) not in links)
    cases = []
    for side, selector in enumerate(("#addLeft", "#addRight")):
        edited = {**links, label: [None, None]}
        edited[leaf] = [None, label] if side else [label, None]
        cases.append(case("插入并删除叶子核对三序" + ("右" if side else "左"), [
            dict(action="select", selector="#target", value=leaf),
            dict(action="fill", selector="#label", value=label),
            click(selector, orders(edited)),
            dict(action="select", selector="#target", value=label),
            click("#deleteLeaf", initial),
        ]))
    # 拒绝操作必须保留结构本身，不能只验证结果缓存。
    unchanged = dict(initial, treeLinks=links, treeRoot=root)
    rejects = [dict(action="select", selector="#target", value=root),
               click("#deleteLeaf", unchanged)]
    occupied = [(k, side) for k, pair in links.items()
                for side, child in enumerate(pair) if child is not None]
    if occupied:
        target, side = next((entry for entry in occupied if entry[0] != root), occupied[0])
        rejects.extend([dict(action="select", selector="#target", value=target),
                        dict(action="fill", selector="#label", value=label),
                        click(("#addLeft", "#addRight")[side], unchanged)])
    cases.append(case("拒绝删除根及覆盖已有孩子", rejects))
    return cases
