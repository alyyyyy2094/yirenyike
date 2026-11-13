"""用规则数据生成可渲染的教学图；前端不接收任意 SVG 或脚本。"""
from collections.abc import Mapping


def binary_tree_diagram(leaves: Mapping[str, str]) -> dict:
    """将叶子的左右路径转为节点/边。标号只出现在边上。"""
    labels = {path: label for label, path in leaves.items()}
    paths = sorted({""} | {path[:depth] for path in labels for depth in range(1, len(path) + 1)})
    ids = {path: str(index) for index, path in enumerate(paths)}
    return {
        "kind": "binary_tree",
        "root": ids[""],
        "nodes": [{"id": ids[path], "label": labels.get(path, "根" if not path else "")} for path in paths],
        "edges": [{"from": ids[path[:-1]], "to": ids[path], "label": path[-1]} for path in paths if path],
    }
