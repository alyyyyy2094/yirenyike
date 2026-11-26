"""森林遍历与无权图最短路的专用验证。"""
from collections import deque
from random import Random

from app.services.learning_section_rules import _distinct, _index, _make, _random_graph


FOREST_CAPABILITY = "tree.forest.traversal"
SHORTEST_CAPABILITY = "graph.bfs.unweighted_shortest_path"
FOREST_RULE = "tree.forest.traversal.v1"
SHORTEST_RULE = "graph.bfs.unweighted_shortest_path.v1"


def forest_instance(seed, difficulty):
    rng = Random(f"forest:{seed}")
    labels = rng.sample("ABCDEFGHJKLMNP", 7)
    a, b, c, d, e, f, g = labels
    roots = [a, e] if rng.randrange(2) else [a]
    children = {a: [b, c], b: [d], c: [], d: [], e: [f, g], f: [], g: []}
    if len(roots) == 1:
        children[c] = [e]
    if rng.randrange(2):
        children[a].reverse()
    if rng.randrange(2):
        children[b].remove(d)
        children[c].append(d)
    if rng.randrange(2):
        children[e].remove(g)
        children[f].append(g)

    def traverse(nodes, root_first):
        result = []
        for node in nodes:
            descendants = traverse(children[node], root_first)
            result.extend([node, *descendants] if root_first else [*descendants, node])
        return result

    pre = " ".join(traverse(roots, True))
    post = " ".join(traverse(roots, False))
    roots_reversed = " ".join(traverse(roots[::-1], True))
    if len(roots) == 1:
        roots_reversed = " ".join([a, *traverse(children[a][::-1], True)])
    order = "、".join(f"{node} 的孩子从左到右为 {'、'.join(kids)}" for node, kids in children.items() if kids)
    ask = "both" if _index(f"forest.ask:{seed}", 2) == 0 else "pre"
    if ask == "pre":
        correct = pre
        distractors = _distinct(correct, [post, roots_reversed, " ".join(reversed(pre.split()))], 3)
        question = (
            f"根结点从左到右为 {'、'.join(roots)}。{order}，其余为叶子。"
            "按从左到右遍历，森林的先根序列是什么？（森林依次处理每棵树。）"
        )
        explanation = f"先根时先访问根再遍历孩子，结果是 {pre}。"
        instance = {"roots": roots, "children": children, "ask": ask}
    else:
        correct = f"{pre} / {post}"
        distractors = [f"{post} / {pre}", f"{pre} / {pre}", f"{roots_reversed} / {post}"]
        question = (
            f"根结点从左到右为 {'、'.join(roots)}。{order}，其余为叶子。"
            "按从左到右遍历，先根序列和后根序列分别是什么？（森林依次处理每棵树。）"
        )
        explanation = (
            f"先根时先访问根再遍历孩子，结果是 {pre}。后根等孩子都访问完才访问根，结果是 {post}。"
            "转为左孩子右兄弟表示后，分别对应二叉树的先序和中序。"
        )
        instance = {"roots": roots, "children": children, "ask": ask}
    return _make(
        FOREST_RULE, FOREST_CAPABILITY, question, correct, distractors, explanation,
        "从左到右处理每棵树。区分访问根的时机，先根在孩子之前，后根在孩子之后。",
        instance, difficulty, seed,
    )


def _shortest_path(edges, start, target):
    neighbors = {}
    for left, right in edges:
        neighbors.setdefault(left, []).append(right)
        neighbors.setdefault(right, []).append(left)
    parents = {start: None}
    queue = deque([start])
    while queue and target not in parents:
        node = queue.popleft()
        for neighbor in sorted(neighbors.get(node, ())):
            if neighbor not in parents:
                parents[neighbor] = node
                queue.append(neighbor)
    path = []
    if target in parents:
        node = target
        while node is not None:
            path.append(node)
            node = parents[node]
    return path[::-1]


def shortest_instance(seed, difficulty):
    rng = Random(f"unweighted-path:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, 2)
    endpoints = [(a, b) for a in range(1, size + 1) for b in range(1, size + 1)
                 if a != b and tuple(sorted((a, b))) not in edges]
    rng.shuffle(endpoints)
    # 删掉参考链上的一条边，再找一条有效路径作为干扰项。
    for start, target in [*endpoints, *edges]:
        path = _shortest_path(edges, start, target)
        alternatives = []
        for a, b in zip(path, path[1:]):
            removed = tuple(sorted((a, b)))
            other = _shortest_path([edge for edge in edges if edge != removed], start, target)
            if other and other not in alternatives:
                alternatives.append(other)
        if alternatives:
            break
    else:
        raise ValueError("最短路变式缺少可比较的另一条路径")

    def as_text(sequence):
        return " → ".join(map(str, sequence))

    path_text = as_text(path)
    edge_count = len(path) - 1
    ask = "path" if _index(f"shortest.ask:{seed}", 2) == 0 else "distance"
    if ask == "distance":
        correct = str(edge_count)
        distractors = _distinct(correct, [str(edge_count - 1), str(edge_count + 1),
                                          str(len(path)), str(len(edges))], 3)
        question = (
            f"无权无向图的边为 {'、'.join(f'{a}–{b}' for a, b in edges)}。从 {start} 做 BFS，"
            f"按编号升序处理邻点。从 {start} 到 {target} 的最短路径长度（边数）是（ ）。"
        )
        explanation = f"BFS 首次发现 {target} 的层数就是最短边数；前驱链为 {path_text}，共 {edge_count} 条边。"
        instance = {"edges": edges, "start": start, "target": target, "ask": ask}
    else:
        correct = f"{path_text}，{edge_count} 条边"
        distractors = [f"{as_text(other)}，{len(other) - 1} 条边" for other in alternatives[:2]]
        distractors.append(f"{path_text}，{edge_count + 1} 条边")
        distractors.append(f"{as_text(alternatives[0])}，{edge_count} 条边")
        if distractors[-1] in distractors[:-1]:
            distractors[-1] = f"{as_text(path[::-1])}，{edge_count} 条边"
        question = (
            f"无权无向图的边为 {'、'.join(f'{a}–{b}' for a, b in edges)}。从 {start} 做 BFS，"
            f"按编号升序处理邻点，首次入队时记录前驱。从 {start} 到 {target} 的前驱链还原出的最短路径及边数是什么？"
        )
        explanation = (
            f"首次发现时记录前驱。从 {target} 沿前驱回到 {start}，然后反转得到 {path_text}。"
            f"路径长按边计，是 {edge_count}，不用访问序列代替前驱链。"
        )
        instance = {"edges": edges, "start": start, "target": target, "ask": ask}
    return _make(
        SHORTEST_RULE, SHORTEST_CAPABILITY, question, correct, distractors[:3], explanation,
        "先按层记录每个点第一次从哪里进入队列，再从目标沿前驱倒推，最后反转。",
        instance, difficulty, seed,
    )


FOCUS_RULES = {
    FOREST_CAPABILITY: (FOREST_RULE, "v1", forest_instance),
    SHORTEST_CAPABILITY: (SHORTEST_RULE, "v1", shortest_instance),
}
