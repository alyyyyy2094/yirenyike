"""树与哈夫曼算例：遍历、线索化、B 树/B+ 树、AVL、森林和哈夫曼解码。"""
from __future__ import annotations

from app.services.learning_algorithms.huffman import (
    huffman_codes,
    huffman_decode_steps,
)
from app.services.learning_algorithms.tree import (
    avl_steps,
    bst_trace,
    iterative_trace,
    threaded_steps,
    tree_diagram_from_children,
    tree_traversal_sequences,
)
from app.services.learning_trace_evidence import inorder_trace
from app.services.learning_tree_insert import bplus_insert_trace, btree_insert_trace


def handle(args) -> dict | None:
    if args.algorithm in {"btree_insert", "bplus_insert"}:
        if args.capacity is None or args.values is None:
            raise ValueError("B 树/B+ 树演算需要 capacity（阶数）和 values 关键字。")
        if args.algorithm == "btree_insert":
            steps = btree_insert_trace(args.capacity, args.values)
            label = "B 树"
        else:
            steps = bplus_insert_trace(args.capacity, args.values)
            label = "B+ 树"
        return {
            "algorithm": args.algorithm,
            "description": f"{label}，阶 {args.capacity}，依次插入 {args.values}；分裂时提升关键字。",
            "steps": steps,
        }
    if args.algorithm == "avl_rotate":
        if args.values is None:
            raise ValueError("AVL 演算需要 values 插入序列。")
        raw = avl_steps(args.values)
        steps = []
        for index, frame in enumerate(raw, 1):
            rotations = "、".join(frame["rotations"]) or "无"
            values = "、".join(map(str, frame["values"]))
            text = (f"插入 {frame['inserted']}：触发 {rotations} 旋转，中序 {values}。"
                    if frame["rotations"] else f"插入 {frame['inserted']}：无需旋转，中序 {values}。")
            steps.append({**frame, "rotation_label": rotations, "text": text})
        return {
            "algorithm": args.algorithm,
            "description": f"AVL 树依次插入 {args.values}，每次插入后检查平衡并旋转。",
            "steps": steps,
        }
    if args.algorithm == "bst":
        if args.values is None or any(
            value is not None for value in (
                args.weights, args.edges, args.weighted_edges, args.start, args.capacity,
                args.operations, args.root, args.children, args.text, args.pattern, args.payload,
            )
        ):
            raise ValueError("二叉排序树演算需要 values 插入序列，可选 target 查找值。")
        data = bst_trace(args.values, target=args.target)
        return {"algorithm": args.algorithm, **data}
    if args.algorithm == "tree_inorder":
        if args.root is None or args.children is None or any(
            value is not None for value in (args.weights, args.edges, args.start, args.capacity, args.operations)
        ):
            raise ValueError("中序遍历需要根节点与明确的左右孩子关系。")
        steps = inorder_trace(args.root, args.children)
        children = {name: (pair.left, pair.right) for name, pair in args.children.items()}
        return {
            "algorithm": args.algorithm,
            "description": f"根节点 {args.root}；中序顺序为左子树、根、右子树。",
            "diagram": tree_diagram_from_children(args.root, children),
            "steps": steps,
        }
    if args.algorithm == "huffman_decode":
        if args.values is None or args.text is None:
            raise ValueError("哈夫曼解码需要 values 权值和 text 编码串。")
        codes = huffman_codes(args.values)
        raw = huffman_decode_steps(codes, args.text)
        decoded = "".join(frame["char"] for frame in raw)
        steps = []
        for index, frame in enumerate(raw, 1):
            steps.append({**frame, "text": f"第 {index} 步读到编码 {frame['code']}，解出 {frame['char']}。"})
        return {
            "algorithm": args.algorithm,
            "description": f"哈夫曼解码，权值 {args.values}，编码串 {args.text}，逐段匹配码表。",
            "codes": codes, "encoded": args.text, "decoded": decoded, "steps": steps,
        }
    if args.algorithm == "forest_traversal":
        if args.payload is None or not isinstance(args.payload.get("children"), dict) or not args.payload.get("root"):
            raise ValueError("一般树遍历需要 payload.root 和 payload.children。")
        root = str(args.payload["root"])
        children = {str(key): [str(item) for item in value] for key, value in args.payload["children"].items()}
        preorder: list[str] = []
        stack = [root]
        while stack:
            node = stack.pop()
            preorder.append(node)
            stack.extend(reversed(children.get(node, [])))
        levelorder: list[str] = []
        queue = [root]
        while queue:
            node = queue.pop(0)
            levelorder.append(node)
            queue.extend(children.get(node, []))
        steps = []
        for index, node in enumerate(preorder, 1):
            steps.append({
                "node": node, "preorder": preorder[:index], "levelorder": levelorder,
                "text": f"第 {index} 步先序访问 {node}；当前先序序列：{'、'.join(preorder[:index])}。",
            })
        return {
            "algorithm": args.algorithm,
            "description": f"一般树/森林遍历，根 {root}，先序和层次序列均按从左到右。",
            "preorder": preorder, "levelorder": levelorder, "steps": steps,
        }
    if args.algorithm == "tree_iterative":
        variants = {"preorder_iterative", "inorder_iterative", "postorder_iterative", "threaded_inorder"}
        if args.root is None or args.children is None or args.tree_variant not in variants:
            raise ValueError("非递归遍历需要 root、children 和对应的 tree_variant。")

        def tree_tuple(node: str | None):
            if node is None:
                return None
            pair = args.children.get(node, None)
            left, right = (pair.left, pair.right) if pair is not None else (None, None)
            return (node, tree_tuple(left), tree_tuple(right))

        tree = tree_tuple(args.root)
        diagram = tree_diagram_from_children(args.root, {
            name: (pair.left, pair.right) for name, pair in args.children.items()
        })
        if args.tree_variant == "threaded_inorder":
            raw = threaded_steps(tree)
            steps = [
                {
                    "node": frame["node"], "successor": frame["successor"],
                    "text": (f"访问 {frame['node']}，中序后继是 {frame['successor']}。"
                             if frame["successor"] is not None else f"访问 {frame['node']}，没有中序后继。"),
                }
                for frame in raw
            ]
            description = f"中序线索化，根节点 {args.root}，沿中序顺序写出每个节点的后继。"
        else:
            mode = args.tree_variant.removesuffix("_iterative")
            visited, snapshots = iterative_trace(tree, mode)
            steps = [
                {
                    "node": node, "visited": visited[:index],
                    "stack": [item[0] if isinstance(item, tuple) else item for item in stack],
                    "text": f"第 {index} 步访问 {node}，栈：{'、'.join(item[0] if isinstance(item, tuple) else str(item) for item in stack) or '空'}。",
                }
                for index, (node, stack) in enumerate(zip(visited, snapshots), 1)
            ]
            label = {"preorder": "先序", "inorder": "中序", "postorder": "后序"}[mode]
            description = f"{label}非递归遍历，根节点 {args.root}，用显式栈记录待访问节点。"
        return {
            "algorithm": args.algorithm,
            "description": description,
            "diagram": diagram,
            "steps": steps,
        }
    if args.algorithm == "tree_traversal":
        if args.root is None or args.children is None or any(
            value is not None for value in (args.weights, args.edges, args.start, args.capacity, args.operations)
        ):
            raise ValueError("先序/中序对照需要根节点与明确的左右孩子关系。")
        children = {name: (pair.left, pair.right) for name, pair in args.children.items()}
        data = tree_traversal_sequences(args.root, children)
        levelorder: list[str] = []
        queue = [args.root]
        while queue:
            node = queue.pop(0)
            levelorder.append(node)
            for child in children.get(node, (None, None)):
                if child is not None:
                    queue.append(child)
        return {
            "algorithm": args.algorithm,
            "description": f"根节点 {args.root}；先序、中序、后序和层次遍历。",
            **data,
            "levelorder": levelorder,
            "diagram": tree_diagram_from_children(args.root, children),
            "steps": [
                {"text": "先序：" + "、".join(data["preorder"])},
                {"text": "中序：" + "、".join(data["inorder"])},
                {"text": "后序：" + "、".join(data["postorder"])},
                {"text": "层次：" + "、".join(levelorder)},
            ],
        }
    return None
