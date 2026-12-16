# -*- coding: utf-8 -*-
"""P6/A602 方法演示数据：把独立复算步骤转成前端可渲染的图示载荷。

只读、确定、无模型调用；每一步都来自 ``learning_method_support`` 的复算函数。
页面只接收结构化数据，不接收任意 SVG/脚本。
"""
from __future__ import annotations

import json

from app.services.learning_methods.registry import METHOD_CAPABILITIES, METHOD_NAMES
from app.services.learning_method_support import (
    avl_steps,
    array_tree_diagram,
    bplus_order_steps,
    btree_order_steps,
    chain_steps,
    critical_path_metrics,
    cross_steps,
    double_steps,
    expression_steps,
    huffman_codes,
    huffman_decode_steps,
    huffman_optimality_steps,
    heap_sort_steps,
    iterative_trace,
    loser_steps,
    merge_steps,
    multiway_steps,
    number_base_in_steps,
    quadratic_steps,
    radix_steps,
    rehash_steps,
    replacement_steps,
    sparse_steps,
    support_for,
    threaded_steps,
    traversal_space_steps,
)
from app.services.learning_algorithms.tree import binary_number_steps
from app.services.learning_verification_rules import method_rule_id

TREE = (4, (2, (1, None, None), (3, None, None)), (6, (5, None, None), (7, None, None)))


def _tree_diagram(root) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []

    def walk(node, node_id: str) -> None:
        if node is None:
            return
        nodes.append({"id": node_id, "label": str(node[0])})
        for bit, child in (("0", node[1]), ("1", node[2])):
            if child is not None:
                child_id = f"{node_id}{bit}"
                edges.append({"from": node_id, "to": child_id, "label": bit})
                walk(child, child_id)

    walk(root, "root")
    return {"kind": "binary_tree", "root": "root", "nodes": nodes, "edges": edges}


def _cell(value):
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if value is None:
        return ""
    return value


def _table(rows: list[dict]) -> dict:
    headers: list[str] = []
    for row in rows:
        for key in row:
            if key not in headers:
                headers.append(key)
    return {
        "kind": "table",
        "headers": headers,
        "rows": [[_cell(row.get(header)) for header in headers] for row in rows],
    }


def _timeline(rows: list[dict]) -> dict:
    return {
        "kind": "timeline",
        "events": [
            {"label": str(row.get("node", row.get("item", index + 1))), "value": _cell(row)}
            for index, row in enumerate(rows)
        ],
    }


def _example(method: str) -> tuple[tuple, str]:
    examples = {
        "heap_sort": (([3, 1, 2],), "对 [3, 1, 2] 建大顶堆并完成第一趟取堆顶。"),
        "expression_eval": (("3 4 + 2 *",), "计算后缀表达式 3 4 + 2 *。"),
        "number_base_out": ((255, 16), "把十进制 255 转为十六进制。"),
        "number_base_in": (("FF", 16), "把十六进制 FF 转为十进制。"),
        "hash_chain": ((7, [15, 22, 1]), "表长 7，链地址法依次插入 15、22、1。"),
        "hash_quadratic": ((11, [1, 12, 23]), "表长 11，二次探测依次插入 1、12、23。"),
        "hash_double": ((11, [1, 12, 23]), "表长 11，双重散列依次插入 1、12、23。"),
        "hash_rehash": ((7, [1, 8, 15]), "装载因子达到阈值后扩容，再散列 1、8、15。"),
        "inorder_iterative": ((TREE, "inorder"), "对示例二叉树做非递归中序遍历。"),
        "preorder_iterative": ((TREE, "preorder"), "对示例二叉树做非递归先序遍历。"),
        "postorder_iterative": ((TREE, "postorder"), "对示例二叉树做非递归后序遍历。"),
        "threaded_inorder": ((TREE,), "对示例二叉树做中序线索化。"),
        "huffman_decode": (tuple(), "对给定哈夫曼码表解码一段 0/1 串。"),
        "huffman_optimality": (tuple(), "核对哈夫曼最优性的关键事实。"),
        "merge_sort_full": (([3, 1, 2, 5, 4],), "对 [3, 1, 2, 5, 4] 做完整二路归并。"),
        "multiway_merge": (([[1, 3], [2, 4], [5]],), "对三路有序表做多路归并。"),
        "radix_sort_full": (([100, 10, 25],), "对 [100, 10, 25] 做多趟基数排序。"),
        "sparse_triple": (([(0, 1, 3), (1, 2, 5)],), "把两个非零元写成三元组表。"),
        "sparse_cross": ((1, 2), "定位第 1 行、第 2 列交叉的十字链表结点。"),
        "traversal_space": (tuple(), "比较递归、BFS、DFS 的辅助空间。"),
        "critical_path": ((4, [(1, 2, 2), (1, 3, 3), (2, 4, 4), (3, 4, 2)]), "计算 AOE 网的最早/最迟发生时间。"),
        "avl_rotate": (([30, 10, 20],), "依次插入 30、10、20，触发 LR 旋转。"),
        "btree_order": ((4,), "计算 4 阶 B 树的关键字与孩子范围。"),
        "bplus_order": (tuple(), "核对 B+ 树叶子/索引结构事实。"),
        "replacement_selection": ((2, [4, 2, 7, 1, 5, 3]), "内存 2，输入 [4,2,7,1,5,3]，生成初始归并段。"),
        "loser_tree": ((4,), "k=4 的败者树构建与逐叶更新。"),
    }
    return examples[method]


def method_example_parameters(data: dict) -> dict:
    """还原已登记的固定算例；历史记录须与原说明一致。"""
    method = data.get("method")
    if method not in {"heap_sort", "merge_sort_full", "radix_sort_full"}:
        return {}
    args, description = _example(method)
    if data.get("description") != description:
        return {}
    return {"algorithm": method, "values": list(args[0])}


def _binary_number_visualization() -> dict:
    """规则题方法的最小演示：按层编号列出双亲/孩子，不加入方法覆盖矩阵。"""
    steps = binary_number_steps(7)
    description = "对 7 个结点的完全二叉树按层编号，校验双亲与孩子关系。"
    capability_id = METHOD_CAPABILITIES["binary_number"]
    return {
        "method": "binary_number",
        "section_code": "5.2",
        "label": METHOD_NAMES.get("binary_number", "二叉树编号与结点数"),
        "capability_id": capability_id,
        "rule_id": method_rule_id(capability_id, "binary_number"),
        "diagram_type": "table",
        "limitations": "按层编号关系表，无逐结点图。",
        "boundary_cases": ["单结点", "单孩子", "满层"],
        "description": description,
        "summary": f"{description} 编号 k 的双亲为 ⌊k/2⌋，左孩子 2k，右孩子 2k+1。",
        "steps": steps,
        "diagram": _table([
            {key: value for key, value in row.items() if key != "text"} for row in steps
        ]),
    }


def build_visualization(method: str) -> dict:
    if method == "binary_number":
        return _binary_number_visualization()
    support = support_for(method)
    if support is None:
        raise KeyError(method)
    capability_id = METHOD_CAPABILITIES[method]
    args, description = _example(method)
    diagram: dict | None = None
    summary = description

    if method in {"inorder_iterative", "preorder_iterative", "postorder_iterative"}:
        mode = method.removesuffix("_iterative")
        visited, snapshots = iterative_trace(args[0], mode)
        steps = [{"visit": node, "stack": stack} for node, stack in zip(visited, snapshots)]
        diagram = _tree_diagram(args[0])
        summary = f"{description} 访问顺序：{' → '.join(map(str, visited))}。"
    elif method == "threaded_inorder":
        steps = threaded_steps(args[0])
        diagram = _tree_diagram(args[0])
    elif method == "heap_sort":
        steps = heap_sort_steps(args[0])
        diagram = array_tree_diagram(steps[-1]["values"]) if steps else None
    elif method == "expression_eval":
        steps = expression_steps(args[0])
        diagram = _table(steps)
    elif method == "number_base_in":
        steps = number_base_in_steps(args[0], args[1])
        diagram = _table(steps)
    elif method == "huffman_decode":
        codes = huffman_codes([1, 2, 3])
        encoded = "".join(codes[key] for key in ("A", "B", "C"))
        steps = huffman_decode_steps(codes, encoded)
        summary = f"{description} 码表：{json.dumps(codes, ensure_ascii=False)}；编码串：{encoded}。"
        diagram = _table([{"code": code, "char": char} for code, char in codes.items()])
    elif method == "huffman_optimality":
        steps = huffman_optimality_steps()
        diagram = _table(steps)
    elif method == "critical_path":
        metrics = critical_path_metrics(args[0], args[1])
        steps = [
            {"node": node, "ve": metrics["earliest"][node], "vl": metrics["latest"][node]}
            for node in sorted(metrics["earliest"])
        ]
        steps.append({"node": "关键路径", "ve": metrics["critical"], "vl": metrics["project"]})
        diagram = _timeline(steps)
        summary = f"{description} 工期 {metrics['project']}。"
    elif method == "avl_rotate":
        steps = avl_steps(args[0])
        diagram = steps[-1]["diagram"]
        summary = f"{description} 旋转序列：{'、'.join(item for step in steps for item in step['rotations']) or '无'}。"
    elif method == "replacement_selection":
        steps = replacement_steps(args[0], args[1])
        diagram = _table([step for step in steps if step.get("phase") != "summary"])
        summary = f"{description} 归并段：{steps[-1].get('runs', []) if steps else []}。"
    elif method == "loser_tree":
        steps = loser_steps(args[0])
        diagram = _table(steps)
    elif method == "btree_order":
        steps = btree_order_steps(args[0])
        diagram = _table(steps)
    elif method == "bplus_order":
        steps = bplus_order_steps()
        diagram = _table(steps)
    elif method == "traversal_space":
        steps = traversal_space_steps()
        diagram = _table(steps)
    elif method == "hash_chain":
        steps = chain_steps(args[0], args[1])
        diagram = _table(steps)
    elif method == "hash_quadratic":
        steps = quadratic_steps(args[0], args[1])
        diagram = _table(steps)
    elif method == "hash_double":
        steps = double_steps(args[0], args[1])
        diagram = _table(steps)
    elif method == "hash_rehash":
        steps = rehash_steps(args[0], args[1])
        diagram = _table(steps)
    elif method == "merge_sort_full":
        steps = merge_steps(args[0])
        diagram = _table(steps)
    elif method == "radix_sort_full":
        steps = radix_steps(args[0])
        diagram = _table(steps)
    elif method == "multiway_merge":
        steps = multiway_steps(args[0])
        diagram = _table(steps)
    elif method == "sparse_triple":
        steps = sparse_steps(args[0])
        diagram = _table(steps)
    elif method == "sparse_cross":
        steps = cross_steps(args[0], args[1])
        diagram = _table(steps)
    else:
        step_name = support.step_trace
        step_function = getattr(__import__("app.services.learning_method_support", fromlist=[step_name]), step_name)
        steps = step_function(*args) if callable(step_function) else []
        diagram = _table(steps if isinstance(steps, list) else [steps])

    if diagram is None:
        diagram = _table(steps if isinstance(steps, list) else [steps])
    rule_id = method_rule_id(capability_id, method)
    parameters = method_example_parameters({"method": method, "description": description})
    return {
        **({"parameters": parameters} if parameters else {}),
        "method": method,
        "section_code": support.section_code,
        "label": METHOD_NAMES.get(method, method),
        "capability_id": capability_id,
        "rule_id": rule_id,
        "diagram_type": support.diagram,
        "limitations": support.limitations,
        "boundary_cases": list(support.boundary_cases),
        "description": description,
        "summary": summary,
        "steps": steps,
        "diagram": diagram,
    }


def list_methods() -> list[dict]:
    from app.services.learning_method_support import SUPPORTS
    rows = []
    for method, support in sorted(SUPPORTS.items(), key=lambda pair: (pair[1].section_code, pair[0])):
        rows.append({
            "method": method,
            "section_code": support.section_code,
            "label": METHOD_NAMES.get(method, method),
            "diagram": support.diagram,
            "limitations": support.limitations,
        })
    return rows
