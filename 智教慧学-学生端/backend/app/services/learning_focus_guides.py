"""知识点的原创讲解与公开教材出处。"""
from app.services.learning_focus_rules import FOREST_CAPABILITY, SHORTEST_CAPABILITY
from app.services.learning_reference_search import BFS_READING


FOCUS_GUIDES = {
    FOREST_CAPABILITY: dict(
        title="森林遍历怎样对应到二叉树",
        body="设森林的两棵树以 A、E 为根，A 有从左到右的两个孩子 B、C，B 的孩子为 D。"
             "原森林先根是 A → B → D → C → E，后根是 D → B → C → A → E。"
             "转换后，A 的左指针指 B，右指针指 E，B 的右指针指 C。"
             "沿二叉树做先序，可以复核原森林的先根顺序。沿二叉树做中序，可以复核原森林的后根顺序。",
        source_title="OpenDSA · General Tree Implementations",
        url="https://opendsa-server.cs.vt.edu/ODSA/StandaloneModules/help/20221201151914/html/GenTreeImplement.html",
    ),
    SHORTEST_CAPABILITY: dict(
        title="用前驱链还原最短路",
        body="设无向边为 A–B、A–C、B–D、C–D。从 A 出发，按字母顺序枚举邻点。"
             "B 和 C 属于第 1 层。B 先发现 D，所以 D 的距离是 2，前驱记为 B，C 再遇到 D 时保留这个前驱。"
             "从 D 沿前驱倒推得到 D → B → A，反过来就是 A → B → D。"
             "最短距离按边数计算。访问序列 A → B → C → D 本身不是路径。",
        source_title="MIT OpenCourseWare · 6.006 Recitation 9",
        url="https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/6afd7e9a85d7d36e204533569f9fccf6_MIT6_006S20_r09.pdf",
    ),
}


_BFS_STUDY_POINTS = {
    "queue": dict(
        title="队列状态",
        key_point="从队首取出一个顶点进行访问，把新发现的邻点依次加到队尾。原先就在队列里的点保持相对顺序。",
        common_error="把新发现的点插到队首，或只写本轮新入队的点，漏掉原先还在等待的点。",
        example="A 先发现 B、C。B 出队并处理邻点时，发现新顶点 D。此时 C 还在队首，D 加到队尾，队列是 C → D。",
        check="如果处理 B 时，在 D 之后又发现 E，队列从队首到队尾怎样写？",
    ),
    "discovery": dict(
        title="入队标记",
        key_point="顶点首次入队就标记为已发现。即使它还没出队，其他邻点再次遇到它也应跳过。",
        common_error="只在出队时标记，又没有单独记录已入队的顶点。两个顶点先后遇到同一个邻点，它就可能被重复入队。",
        example="B 和 C 都连着 D。处理 B 时，D 已入队并标记。处理 C 时再次遇到 D，跳过即可，D 仍在原来的位置。",
        check="如果改成 C 先让 D 入队，B 后遇到 D，应该怎样处理 D？",
    ),
}


_TREE_STUDY_POINTS = {
    "tree_order": dict(
        title="根节点的访问时机",
        key_point="先序先访问根，中序在左右子树之间访问根，后序等两棵子树都处理完再访问根。",
        common_error="把进入某棵子树当成访问它的根，容易把中序和后序都做成先序。",
        example="A 的左孩子是 B，右孩子是 C。先序是 A → B → C，中序是 B → A → C，后序是 B → C → A。",
        check="若一个根只有右孩子，中序和后序分别什么时候访问根？",
    ),
    "tree_trace": dict(
        title="子树处理与返回",
        key_point="对每棵子树执行同一套遍历规则。遇到空子树就结束这一层调用，回到父节点后继续父节点下一步。",
        common_error="从空子树返回时把整趟遍历也停掉，或返回父节点时再访问一次已经处理过的点。",
        example="A 的左孩子是 B，B 只有右孩子 D。中序先访问 B，再访问 D，左子树全部结束后才访问 A。",
        check="上例若给 A 再加一个右孩子 C，中序到 A 之后从哪里继续？",
    ),
}

_HUFFMAN_STUDY_POINTS = {
    "huffman_edges": dict(
        title="逐边读取 0 和 1",
        key_point="每个字符都从根重新出发，按图上的边标记依次记位。本课程用左 0、右 1。",
        common_error="把左右边的位写反，或从叶子往回读，导致编码顺序翻转。",
        example="从根先向左，再向右到达字符 B。按经过的顺序记位，B 的编码是 01。",
        check="若从根到 C 的路径依次是右、左、右，编码怎样写？",
    ),
    "huffman_leaf": dict(
        title="走到目标叶子再停",
        key_point="编码包含从根到目标叶子经过的每一条边。内部节点处仍需继续，到写有目标字符的叶子时停止。",
        common_error="走到内部节点就停，漏掉最后一段。到叶子后继续附加位也会改变编码。",
        example="从根先向右到一个内部节点，再向左到字符 D。只抄 1 会漏掉末尾的 0，完整编码是 10。",
        check="若已经写了 10，但当前节点还有两个孩子，怎样确认编码能否结束？",
    ),
}

_STUDY_POINTS = {
    "bfs": _BFS_STUDY_POINTS,
    "tree": _TREE_STUDY_POINTS,
    "huffman": _HUFFMAN_STUDY_POINTS,
}

_STUDY_SOURCES = {
    "tree": ("OpenDSA：二叉树遍历",
             "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/BinaryTreeTraversal.html"),
    "huffman": ("OpenDSA：哈夫曼编码树", "https://github.com/OpenDSA/OpenDSA/blob/master/RST/en/Binary/Huffman.rst"),
}


def study_track(capability: str, method: str) -> str | None:
    if capability == "section.6.3" and method == "bfs":
        return "bfs"
    if capability == "section.5.3" and method in ("", "preorder", "inorder", "postorder"):
        return "tree"
    if capability == "tree.huffman_wpl" and method == "huffman_code":
        return "huffman"
    return None


def study_points(track: str, preferred: str | None) -> list[dict]:
    points = []
    for topic, point in _STUDY_POINTS[track].items():
        source_title, url = BFS_READING[topic][:2] if track == "bfs" else _STUDY_SOURCES[track]
        points.append(dict(id=topic, **point, source_title=source_title, url=url, recommended=topic == preferred))
    return sorted(points, key=lambda point: not point["recommended"])


def _bfs_review_topic(exercise: dict, selected: str) -> str:
    vertices = selected.replace("→", " ").split()
    includes_seen = set(vertices).intersection(exercise["visited"])
    repeats = len(vertices) != len(set(vertices))
    return "discovery" if includes_seen or repeats else "queue"


def huffman_review_topic(question: dict, answer: str) -> str | None:
    expected = question["question_answer"].split(",")
    for chosen, reference in zip(answer.split(","), expected):
        if chosen != reference:
            extends_path = chosen.startswith(reference) or reference.startswith(chosen)
            return "huffman_leaf" if extends_path else "huffman_edges"
    return None


def study_review_point(points: list[dict], question: dict, answer: str, displayed: str) -> dict | None:
    """用已提交的操作匹配相关规则，不从一次作答推断思考过程。"""
    if not points:
        return None
    instance = question.get("source", {}).get("instance", {})
    if exercise := question.get("external_exercise"):
        topic = _bfs_review_topic(exercise, displayed)
    elif instance.get("method") == "huffman_code":
        topic = huffman_review_topic(question, answer)
    elif (mode := instance.get("mode")) in ("pre", "in", "post") and instance.get("pre") and instance.get(mode):
        root = str(instance["pre"][0])
        selected = displayed.split()
        root_matches = root in selected and selected.index(root) == instance[mode].index(instance["pre"][0])
        topic = "tree_trace" if root_matches else "tree_order"
    else:
        return None
    return next((point for point in points if point["id"] == topic), None)
