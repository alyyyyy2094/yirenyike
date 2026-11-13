"""先用课程术语和口语线索识别主题，再查公开章节白名单。"""
import re
import unicodedata

from app.services.learning_capabilities import CAPABILITY_BY_ID


# 只保存章节元数据与自写导读。查询不读业务库，也不发给站外。
_REFERENCES = {
    "huffman": ("哈夫曼编码树", "Huffman Coding Trees",
                "https://opendsa.org/OpenDSA/Books/CS3/html/Huffman.html",
                "从合并最小权值开始，分步演示如何建树、给边标 0/1、读编码和解码。"),
    "proof": ("哈夫曼编码的最优性", "Proof of Optimality for Huffman Coding",
              "https://opendsa.org/OpenDSA/Books/CS3/html/HuffProof.html",
              "适合在会建树后阅读：为什么可以让最小的两个权值成为兄弟节点，以及如何逐层归约。"),
    "traversal": ("图的遍历", "Graph Traversals",
                  "https://opendsa.org/OpenDSA/Books/Catalog/html/GraphTraversal.html",
                  "对照广度优先搜索（BFS）和深度优先搜索（DFS）的动画，观察队列逐层访问与沿一条路深入的区别。"),
    "graph": ("图的基本概念", "Graphs Chapter Introduction",
              "https://opendsa.org/OpenDSA/Books/CS3/html/GraphIntro.html",
              "回顾顶点、边、有向图和无向图，再进入遍历算法。"),
}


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


def search_references(raw_query: str) -> dict:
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
        {"title": title, "original_title": original, "url": url, "guide": guide,
         "publisher": "OpenDSA · Virginia Tech", "language": "英文"}
        for page in pages for title, original, url, guide in [_REFERENCES[page]]
    ]
    if not sources and not (other_graph or other_traversal):
        if graph_context:
            return {"sources": [], "clarification": "你想了解图的基本概念，还是从一个顶点出发的访问顺序？"}
        if layer or queue:
            return {"sources": [], "clarification": "你是在图中从起点逐层访问，还是在问队列或二叉树本身？"}
    return {"sources": sources}
