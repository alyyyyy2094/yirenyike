"""知识点的原创讲解与公开教材出处。"""
from app.services.learning_external_exercises import queue_deviation
from app.services.learning_focus_rules import FOREST_CAPABILITY, SHORTEST_CAPABILITY
from app.services.learning_reference_search import discoverable_link, published_bfs_reading
from app.services.learning_source_review import LEGACY_SOURCE_URLS, link_allowed, public_link_review


_FOCUS_GUIDES = {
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
        url=LEGACY_SOURCE_URLS["mit-shortest-recitation"],
    ),
}


def focus_guide(focus_id: str | None) -> dict | None:
    guide = _FOCUS_GUIDES.get(focus_id)
    if not guide:
        return None
    source = "opendsa-general-tree" if focus_id == FOREST_CAPABILITY else "mit-shortest-recitation"
    return guide if link_allowed(source) else {**guide, "source_title": "", "url": ""}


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

_BRACKET_STUDY_POINTS = {
    "bracket_close": dict(
        title="遇到右括号先看栈",
        key_point="从左向右扫描，左括号入栈。遇到右括号时，先检查栈里是否还有未匹配的左括号，有就弹出最近的一个。",
        common_error="只比较左右括号总数，漏掉某个右括号出现时栈已经空了。",
        example="序列 )( 的左右括号各有一个。扫到第 1 个字符时栈为空，这个右括号没有可匹配的左括号。",
        check="从左往右扫描 ())(，第几个字符第一次遇到空栈却要弹出？",
    ),
    "bracket_end": dict(
        title="扫描结束再检查余栈",
        key_point="每个右括号都配上以后，还要检查扫描结束时的栈。剩下几个左括号，就有几个左括号未闭合。",
        common_error="看到每个右括号都能弹栈就判断合法，漏掉末尾还在栈里的左括号。",
        example="扫描序列 (()，最后一个右括号配掉第 2 个左括号，栈里还剩第 1 个左括号。",
        check="扫描 (()(() 时，每个右括号都能匹配。最后栈里还剩几个左括号？",
    ),
}

_CIRCULAR_QUEUE_STUDY_POINTS = {
    "circular_count": dict(
        title="只给成功的入队和出队计数",
        key_point="容量为 M 的计数器方案中，count 等于 0 表示空，等于 M 表示满。成功入队加 1，成功出队减 1。",
        common_error="队满时仍加 1、队空时仍减 1，或看到 front 和 rear 相等就判断为空。",
        example="容量为 3，当前 count 为 3。先尝试入队，再出队，最后入队。第一次入队被跳过，count 依次是 3、2、3。",
        check="空队列执行出队、入队 7、出队，三步之后的 count 各是多少？",
    ),
    "circular_index": dict(
        title="从队头取模读出有效元素",
        key_point="非空时，front 指向队头。rear 指向下一次入队的写入位置。移动下标时对容量取模，从 front 起读取 count 个元素。",
        common_error="从数组下标 0 开始读，或把 rear 所指的槽位当成队尾元素。",
        example="容量为 4，front 为 3，count 为 2。下标 3 存 7，下标 0 存 8，队列顺序是 7 → 8。",
        check="上例再成功入队 9 后，front 和 rear 各指向哪里？",
    ),
}

_KMP_STUDY_POINTS = {
    "kmp_border": dict(
        title="只找失配位置之前的最长相等前后缀",
        key_point="求 next[j] 时先截出 P[1..j-1]。找这个串最长的相等前缀与后缀，前后缀长度都必须小于截出的串长，允许重叠。",
        common_error="把第 j 个字符算进去，或把整段自身当成前缀和后缀。",
        example="模式串 ABABA，求 next[5] 时先取 ABAB。最长的相等前后缀是 AB，长度为 2。",
        check="求 ABABA 的 next[4] 时，应比较哪一段？最长的相等前后缀有多长？",
    ),
    "kmp_index": dict(
        title="把前后缀长度换成教材的 next 值",
        key_point="本课用 1 起始下标，规定 next[1]=0。对 j>1，将 P[1..j-1] 的最长相等前后缀长度加 1，得到 next[j]。",
        common_error="直接把前后缀长度写进 next[j]，特别是没有相等前后缀时误写 0。",
        example="模式串 ABABA 的 next[5] 对应长度为 2，教材的 next[5] 是 3。next[3] 对应 AB，长度为 0，所以填 1。",
        check="求得失配前一段的最长相等前后缀长度为 3，按本课口径 next[j] 应填几？",
    ),
}

_STUDY_POINTS = {
    "bfs": _BFS_STUDY_POINTS,
    "tree": _TREE_STUDY_POINTS,
    "huffman": _HUFFMAN_STUDY_POINTS,
    "brackets": _BRACKET_STUDY_POINTS,
    "circular_queue": _CIRCULAR_QUEUE_STUDY_POINTS,
    "kmp": _KMP_STUDY_POINTS,
}

_STUDY_SOURCES = {
    "tree": ("OpenDSA：二叉树遍历",
             "opendsa-tree-traversal"),
    "huffman": ("OpenDSA：哈夫曼编码树", "opendsa-huffman-rst"),
    "brackets": ("Runestone：括号匹配",
                 "runestone-brackets"),
    "circular_queue": ("JMU CS240：循环数组与计数器", "jmu-circular-queue"),
    "kmp": ("UBC CPSC 445：KMP 前缀函数", "ubc-kmp"),
}

STUDY_ATTEMPT_RULES = {
    "brackets": "section.3.2.bracket_match.v1",
    "circular_queue": "queue.circular_counter.v1",
    "kmp": "section.4.1.v1",
}

def study_track(capability: str, method: str) -> str | None:
    if capability == "section.6.3" and method == "bfs":
        return "bfs"
    if capability == "section.5.3" and method in ("", "preorder", "inorder", "postorder"):
        return "tree"
    if capability == "tree.huffman_wpl" and method == "huffman_code":
        return "huffman"
    if capability == "section.3.2" and method == "bracket_match":
        return "brackets"
    if capability == "queue.circular_counter" and not method:
        return "circular_queue"
    if capability == "section.4.1" and not method:
        return "kmp"
    return None


def _study_reading(track: str, topic: str) -> tuple[str, str]:
    if track == "bfs":
        reading = published_bfs_reading(topic)
        return reading[:2] if reading else ("", "")
    title, source_id = _STUDY_SOURCES[track]
    review = public_link_review(source_id)
    return (title, review.alternate_url or LEGACY_SOURCE_URLS[source_id]) if review else ("", "")


def current_study_links(points: list[dict]) -> list[dict]:
    """恢复旧任务时按当前准入决定展示引用，保留原学习内容。"""
    return [point if not point.get("url") or discoverable_link(point["url"])
            else {**point, "url": "", "source_title": ""} for point in points]


def study_points(track: str, preferred: str | None) -> list[dict]:
    points = []
    for topic, point in _STUDY_POINTS[track].items():
        source_title, url = _study_reading(track, topic)
        points.append(dict(id=topic, **point, source_title=source_title, url=url, recommended=topic == preferred))
    return sorted(points, key=lambda point: not point["recommended"])


def _bfs_review_topic(exercise: dict, selected: str) -> str:
    vertices = selected.replace("→", " ").split()
    includes_seen = set(vertices).intersection(exercise["visited"])
    repeats = len(vertices) != len(set(vertices))
    return "discovery" if includes_seen or repeats else "queue"


def _huffman_review_topic(question: dict, answer: str) -> str | None:
    expected = question["question_answer"].split(",")
    for chosen, reference in zip(answer.split(","), expected):
        if chosen != reference:
            extends_path = chosen.startswith(reference) or reference.startswith(chosen)
            return "huffman_leaf" if extends_path else "huffman_edges"
    return None


def study_review_topic(question: dict, answer: str) -> str | None:
    """用已提交的操作匹配相关规则，不从一次作答推断思考过程。"""
    source = question.get("source") or {}
    instance = source.get("instance") or {}
    displayed = (question.get("question_options") or {}).get(answer, answer)
    exercise = question.get("external_exercise") or {}
    if "graph" in exercise:
        return _bfs_review_topic(exercise, displayed)
    if exercise.get("form") == "circular_trace":
        deviation = queue_deviation(question, answer)
        if deviation:
            return "circular_count" if deviation[0].endswith(" count") else "circular_index"
    if instance.get("method") == "huffman_code":
        return _huffman_review_topic(question, answer)
    if (mode := instance.get("mode")) in ("pre", "in", "post") and instance.get("pre") and instance.get(mode):
        root = str(instance["pre"][0])
        selected = answer.split(",") if exercise.get("form") == "tree_order" else displayed.split()
        root_matches = root in selected and selected.index(root) == instance[mode].index(instance["pre"][0])
        return "tree_trace" if root_matches else "tree_order"
    rule_id = source.get("rule_id")
    if rule_id == STUDY_ATTEMPT_RULES["brackets"]:
        kind = instance["kind"]
        missed_empty_stack = kind == "extra_close" or (kind == "valid" and "右括号多余" in displayed)
        return "bracket_close" if missed_empty_stack else "bracket_end"
    if rule_id == STUDY_ATTEMPT_RULES["circular_queue"]:
        return "circular_count" if instance["ask"] == "count" else "circular_index"
    if rule_id == STUDY_ATTEMPT_RULES["kmp"]:
        if instance.get("ask") == "entry":
            return "kmp_index"
        lengths = [0] + [value - 1 for value in instance["next"][1:]]
        without_offset = " ".join(str(value) for value in lengths)
        return "kmp_index" if displayed == without_offset else "kmp_border"
    return None


def study_review_point(points: list[dict], question: dict, answer: str) -> dict | None:
    if not points:
        return None
    topic = study_review_topic(question, answer)
    return next((point for point in points if point["id"] == topic), None)
