"""共享栈、同图遍历和二叉树编辑的独立参考演算。"""
import re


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
