"""先用课程术语和口语线索识别主题，再查公开章节白名单。"""
import re
import unicodedata
from urllib.parse import urlsplit

from app.services.learning_public_resources import EXERCISE_COLLECTIONS, RESOURCES, public_references
from app.services.learning_external_exercises import EXTERNAL_EXERCISES
from app.services.learning_source_review import LEGACY_SOURCE_URLS, SOURCE_REVIEWS, link_allowed, reviewed_link

from app.services.learning_capabilities import CAPABILITY_BY_ID


# 只保存章节元数据与自写导读。查询不读业务库，也不发给站外。
_REFERENCES = {
    "huffman": ("哈夫曼编码树", "Huffman Coding Trees",
                "https://opendsa-server.cs.vt.edu/ODSA/Books/CS3/html/Huffman.html",
                "从合并最小权值开始，分步演示如何建树、给边标 0/1、读编码和解码。"),
    "proof": ("哈夫曼编码的最优性", "Proof of Optimality for Huffman Coding",
              "https://opendsa-server.cs.vt.edu/ODSA/Books/CS3/html/HuffProof.html",
              "适合在会建树后阅读：为什么可以让最小的两个权值成为兄弟节点，以及如何逐层归约。"),
    "traversal": ("图的遍历", "Graph Traversals",
                  "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/GraphTraversal.html",
                  "对照广度优先搜索（BFS）和深度优先搜索（DFS）的动画，观察队列逐层访问与沿一条路深入的区别。"),
    "graph": ("图的基本概念", "Graphs Chapter Introduction",
              "https://opendsa-server.cs.vt.edu/ODSA/Books/CS3/html/GraphIntro.html",
              "回顾顶点、边、有向图和无向图，再进入遍历算法。"),
}
_REFERENCE_IDS = {
    "huffman": "opendsa-huffman", "proof": "opendsa-huff-proof",
    "traversal": "opendsa-graph-traversal", "graph": "opendsa-graph-intro",
}
_REFERENCE_SECTIONS = {
    "huffman": ("5.6",), "proof": ("5.6",), "traversal": ("6.3",), "graph": ("6.1",),
}
_BFS_READING_IDS = {
    "queue": "hello-graph-traversal", "discovery": "opendsa-graph-traversal",
}


# 公开出处与自写导读分别保存。主题检索和辅导共用 OpenDSA 的原文地址。
BFS_READING = {
    "queue": (
        "Hello 算法：图的遍历 · 广度优先遍历",
        "https://www.hello-algo.com/chapter_graph/graph_traversal/",
        "用先进先出队列，是为了让先发现的一层先处理。假设 A 先发现 B、C，B 又发现 D。处理 B 后，"
        "队列是［C，D］：同层的 C 先出队，再轮到下一层的 D。若总是先取最新放入的点，D 就可能抢在 C 前面。"
        "按层指从起点经过的边数；同层内的先后还取决于枚举邻点的顺序。",
    ),
    "discovery": (
        "OpenDSA：图的遍历 · 广度优先搜索",
        _REFERENCES["traversal"][2],
        "入队时标记的意思是「已经发现」，不等于「已经出队处理」。设 A 连着 B、C，B、C 都连着 D。"
        "按 B、C 的顺序出队，B 先把 D 入队并标记；C 再遇到 D 就会跳过。若只在出队时标记，"
        "又不另外记录哪些点已在队列里，那么 C 看见的 D 还没被标记，就会再入队一次，队列变成［D，D］。"
        "即便出队时跳过重复项，也已经多排了一次队。",
    ),
}


def catalogued_reference_rows() -> list[dict]:
    """返回已登记阅读入口的逐节投影；供外部资源矩阵与审计脚本只读消费。"""
    rows: list[dict] = []
    for key, (title, original, url, guide) in _REFERENCES.items():
        rows.append({
            "id": _REFERENCE_IDS[key], "title": title, "original_title": original,
            "publisher": "OpenDSA · Virginia Tech", "language": "英文", "url": url,
            "section_codes": _REFERENCE_SECTIONS.get(key, ()), "guide": guide, "kind": "topic",
        })
    for key, (title, url, guide) in BFS_READING.items():
        rows.append({
            "id": _BFS_READING_IDS[key], "title": title, "original_title": title,
            "publisher": "Hello 算法" if key == "queue" else "OpenDSA · Virginia Tech",
            "language": "中文" if key == "queue" else "英文", "url": url,
            "section_codes": ("6.3",), "guide": guide, "kind": "topic",
        })
    return rows


_LEGACY_SECTIONS = {
    "opendsa-tree-traversal": ("5.3",),
    "opendsa-huffman-rst": ("5.6",),
    "runestone-brackets": ("3.2",),
    "jmu-circular-queue": ("3.3",),
    "ubc-kmp": ("4.1",),
    "mit-shortest-recitation": ("6.5",),
    "princeton-stacks": ("3.1",),
    "princeton-bst": ("7.3",),
}
_LEGACY_TITLES = {
    "opendsa-tree-traversal": "OpenDSA：二叉树遍历",
    "opendsa-huffman-rst": "OpenDSA：Huffman 讲义源文件",
    "runestone-brackets": "Runestone：括号匹配",
    "jmu-circular-queue": "JMU：循环队列讲义",
    "ubc-kmp": "UBC：KMP 讲义",
    "mit-shortest-recitation": "MIT 6.006：最短路复习课",
    "princeton-stacks": "Princeton：栈与队列",
    "princeton-bst": "Princeton：二叉搜索树",
}
_LEGACY_PUBLISHERS = {
    "opendsa-tree-traversal": ("OpenDSA · Virginia Tech", "英文"),
    "opendsa-huffman-rst": ("OpenDSA · Virginia Tech", "英文"),
    "runestone-brackets": ("Runestone Academy", "英文"),
    "jmu-circular-queue": ("James Madison University", "英文"),
    "ubc-kmp": ("University of British Columbia", "英文"),
    "mit-shortest-recitation": ("MIT OpenCourseWare", "英文"),
    "princeton-stacks": ("Princeton University", "英文"),
    "princeton-bst": ("Princeton University", "英文"),
}


def catalogued_legacy_rows() -> list[dict]:
    """旧入口的逐节投影；只用于阅读覆盖，不增加练习或站内授权。"""
    rows = []
    for source_id, sections in _LEGACY_SECTIONS.items():
        review = SOURCE_REVIEWS.get(source_id)
        if review is None or review.decision not in {"link_only", "approved"}:
            continue
        publisher, language = _LEGACY_PUBLISHERS[source_id]
        rows.append({
            "id": source_id, "title": _LEGACY_TITLES[source_id],
            "original_title": _LEGACY_TITLES[source_id], "publisher": publisher,
            "language": language, "url": review.alternate_url or LEGACY_SOURCE_URLS[source_id],
            "section_codes": sections, "kind": "topic", "guide": "历史登记入口，仅保留原站链接。",
        })
    return rows


def published_bfs_reading(topic: str) -> tuple[str, str, str] | None:
    key = {"queue": "hello-graph-traversal", "discovery": "opendsa-graph-traversal"}.get(topic)
    return BFS_READING.get(topic) if link_allowed(key) else None


def _link_key(url: str) -> tuple:
    parts = urlsplit(url)
    # OI Wiki 的 next. 预览域与主域共享同一套许可；撤回源不能从预览域重新出现。
    hostname = (parts.hostname or "").casefold()
    if hostname.startswith("next."):
        hostname = hostname.removeprefix("next.")
    return (hostname, parts.path.rstrip("/"), parts.query)


def discoverable_link(url: str) -> bool:
    """已撤下的入口不能经由在线结果重新出现，包括同页的锚点。"""
    key = _link_key(url)
    registered = [(entry.id, entry.url) for entry in (*RESOURCES, *EXERCISE_COLLECTIONS)]
    registered.extend((_REFERENCE_IDS[key], row[2]) for key, row in _REFERENCES.items())
    registered.extend((row["id"], row["url"]) for row in EXTERNAL_EXERCISES)
    registered.extend(LEGACY_SOURCE_URLS.items())
    registered.extend((source_id, review.alternate_url) for source_id, review in SOURCE_REVIEWS.items()
                      if review.alternate_url)
    registered.append(("hello-graph-traversal", BFS_READING["queue"][1]))
    return all(link_allowed(source_id) for source_id, address in registered if _link_key(address) == key)


def bfs_reading_topic(question: str) -> str | None:
    query = unicodedata.normalize("NFKC", question).casefold()
    if re.search(r"标记|去重|(?:重复|再(?:次)?|又)入队|重复(?:访问|排队)|同一个[点顶]|公共邻点|\bvisited\b|\bmark(?:ing)?\b", query):
        return "discovery"
    if re.search(r"队列|先进先出|排队|逐层|按层|一层一层|一层层|由近及远|从近到远|\bfifo\b|\bqueue\b", query):
        return "queue"
    return None


def _terms(*terms: str) -> re.Pattern:
    alternatives = []
    for term in dict.fromkeys(terms):
        pattern = re.escape(term.casefold()).replace(r"\ ", r"[\s-]+")
        # 英文缩写要按词匹配；小节号不能命中 16.3 或 6.30。
        if term[0].isdigit():
            pattern = r"(?<![a-z0-9.])" + pattern
        elif term[0].isascii():
            pattern = r"(?<![a-z0-9])" + pattern
        if term[-1].isascii():
            pattern += r"(?![a-z0-9]|\.\d)"
        alternatives.append(pattern)
    return re.compile("|".join(alternatives))


_HUFFMAN = CAPABILITY_BY_ID["tree.huffman_wpl"]
_TRAVERSAL = CAPABILITY_BY_ID["section.6.3"]
_GRAPH = CAPABILITY_BY_ID["section.6.1"]

_HUFFMAN_TERMS = _terms(
    _HUFFMAN.section_names[0].split()[0], *_HUFFMAN.node_names,
    *(term for term in _HUFFMAN.action_keywords if term != "权值"),
    "哈夫曼", "霍夫曼", "huffman", "前缀编码", "前缀码",
)
_TRAVERSAL_TERMS = _terms(
    _TRAVERSAL.section_names[0].split()[0], *_TRAVERSAL.action_keywords,
    "图遍历", "广度优先", "宽度优先", "深度优先", "bfs", "dfs",
    "breadth first search", "depth first search", "breadth first traversal", "depth first traversal",
)
_GRAPH_TERMS = _terms(
    _GRAPH.section_names[0].split()[0], *(term for term in _GRAPH.action_keywords if len(term) > 1),
    "图的基本概念", "图论", "graph", "graphs",
)
_GRAPH_CONTEXT = re.compile(r"(?<![地视意插柱饼折条线])图(?:中|里|上|内)|顶点")
_QUEUE = re.compile(r"队列|入队|出队|先进先出")
_BY_LAYER = re.compile(r"一层一层|一层层|逐层|按层|每一?层|一圈圈|逐圈|从近到远|由近及远")
_BFS_CLUES = re.compile(
    r"起点近.{0,22}(?:远|再往外)|(?:直接相连|相邻|邻居).{0,18}(?:再|然后)(?:往外|访问下一层|找下一层)"
    r"|一步.{0,18}(?:再|然后).{0,8}(?:两|二)步"
)
_DFS_CLUES = re.compile(r"(?:一条路|沿着.{0,8}分支).{0,20}(?:到底|尽头|走不通).{0,12}(?:回|退)|回溯")
_GRAPH_BASICS = re.compile(r"(?:点和[边线]|点与[边线]).{0,12}(?:叫|是|区别|定义)")
_OTHER_GRAPH = _terms(
    "最短路", "最小生成树", "拓扑排序", "关键路径", "邻接矩阵", "邻接表",
    "dijkstra", "floyd", "kruskal", "bar graph", "line graph",
)
_OTHER_TRAVERSAL = re.compile(r"二叉树|层序遍历|层次遍历|左孩子|右孩子|循环队列|优先队列")
_COMBINE_MINIMUM = re.compile(
    r"(?:合并|合起|合在|并在|并成|凑成).{0,16}(?:最小|最少|最低)"
    r"|(?:最小|最少|最低).{0,16}(?:合并|合起|合在|并在|并成|凑成)"
)
_SYMBOL_WEIGHTS = re.compile(r"(?:字符|符号|字母).{0,10}(?:频[率次]|次数|权[值重])|字符出现|[频权][率值重]")
_ENCODING = re.compile(r"编码|编成|前缀码|压缩")
_PROOF = _terms("最优", "optimality")


def search_references(raw_query: str, section_code: str = "") -> dict:
    query = unicodedata.normalize("NFKC", raw_query).casefold()
    # 标点只隔开词，不把两段英文拼成新的缩写。
    graph_term = _GRAPH_TERMS.search(query)
    graph_context = graph_term or _GRAPH_CONTEXT.search(query)
    layer = _BY_LAYER.search(query)
    queue = _QUEUE.search(query)
    traversal = _TRAVERSAL_TERMS.search(query)
    other_graph = _OTHER_GRAPH.search(query)
    other_traversal = _OTHER_TRAVERSAL.search(query)
    if not traversal and graph_context and not (other_graph or other_traversal):
        traversal = (layer and (queue or re.search(r"排队|往外|访问|扩展", query))
                     or _BFS_CLUES.search(query) or _DFS_CLUES.search(query))

    huffman = _HUFFMAN_TERMS.search(query)
    combine_minimum = _COMBINE_MINIMUM.search(query)
    if not huffman:
        huffman = combine_minimum and _SYMBOL_WEIGHTS.search(query) and _ENCODING.search(query)
    proof = huffman and (_PROOF.search(query) or ("为什么" in query and combine_minimum))

    pages = []
    if proof:
        pages.append("proof")
    if huffman:
        pages.append("huffman")
    if traversal:
        pages.append("traversal")
    elif not (other_graph or other_traversal) and (
        graph_term or (graph_context and _GRAPH_BASICS.search(query))
    ):
        pages.append("graph")

    sources = [
        row
        for page in pages for title, original, url, guide in [_REFERENCES[page]]
        if (row := reviewed_link({
            "id": _REFERENCE_IDS[page], "title": title, "original_title": original, "url": url,
            "guide": guide, "publisher": "OpenDSA · Virginia Tech", "language": "英文",
        })) is not None
    ]
    chinese = "中文" in query or "汉语" in query
    if section_code or not sources or chinese:
        selected = public_references(query, section_code)
        if chinese and not selected:
            return {"sources": [], "clarification": "当前目录没有匹配的中文资料。可以补充小节名，或改查英文资料。"}
        sources = selected or sources
    if not sources and not (other_graph or other_traversal):
        if graph_context:
            return {"sources": [], "clarification": "你想了解图的基本概念，还是从一个顶点出发的访问顺序？"}
        if layer or queue:
            return {"sources": [], "clarification": "你是在图中从起点逐层访问，还是在问队列或二叉树本身？"}
    return {"sources": sources}
