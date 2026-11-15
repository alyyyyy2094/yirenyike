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


def bfs_study_points(preferred: str | None) -> list[dict]:
    points = []
    for topic, point in _BFS_STUDY_POINTS.items():
        source_title, url, _ = BFS_READING[topic]
        points.append(dict(id=topic, **point, source_title=source_title, url=url, recommended=topic == preferred))
    return sorted(points, key=lambda point: not point["recommended"])


def bfs_review_point(points: list[dict], question: dict, selected: str | None) -> dict | None:
    exercise = question.get("external_exercise")
    if not points or not exercise:
        return None
    vertices = (selected or "").replace("→", " ").split()
    includes_seen = set(vertices).intersection(exercise["visited"])
    repeats = len(vertices) != len(set(vertices))
    # 用已提交选项挑选相关规则，不从选择推断学生的思考过程。
    topic = "discovery" if includes_seen or repeats else "queue"
    return next((point for point in points if point["id"] == topic), None)
