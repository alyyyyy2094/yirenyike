"""公开教材检索：口语留出、相邻课程知识点与无关问题。"""
import pytest

from app.services.learning_tool_service import ReferenceInput, find_reference


@pytest.mark.parametrize(("query", "first_page"), [
    ("图里一层一层往外走，应该怎么排队？", "GraphTraversal.html"),
    ("在图中先把离起点近的顶点扫完，再去访问远一点的", "GraphTraversal.html"),
    ("从一个顶点出发，先访问所有直接相连的点，再往外找", "GraphTraversal.html"),
    ("在图上沿一条路走到尽头再退回来，顶点怎么记？", "GraphTraversal.html"),
    ("6.3 这一节有英文教材吗？", "GraphTraversal.html"),
    ("breadth-first search 怎么排队？", "GraphTraversal.html"),
    ("字符出现的次数不同，老是把两个最小的数合起来，这样怎么给字符编成 0 和 1？", "Huffman.html"),
    ("带权路径长度 WPL 怎么算？", "Huffman.html"),
    ("为什么给字符编码时要反复合并最小的两个频率？", "HuffProof.html"),
    ("图里面的点和线各叫什么？", "GraphIntro.html"),
    ("从顶点出发，先找走一步能到的，再找两步能到的", "GraphTraversal.html"),
    ("5.6 有什么可以看的？", "Huffman.html"),
    ("6.1 术语表有吗？", "GraphIntro.html"),
])
def test_reference_search_retrieves_the_matching_chapter(query, first_page):
    result = find_reference(ReferenceInput(query=query))
    assert result["sources"][0]["url"].endswith(f"/{first_page}")
    assert "clarification" not in result


@pytest.mark.parametrize("query", [
    "普通文件怎么解码？",
    "最小的两个数怎么合并？",
    "图书馆排队借书",
    "怎么画一个柱状图来找最小值？",
    "地图上排队等公交",
    "TCP 拥塞控制",
    "debug graphviz labels",
    "介绍 ABFSX",
    "16.3 章节",
    "6.30 章节",
    "show me how to draw a bar graph",
])
def test_reference_search_does_not_confuse_related_or_unrelated_topics(query):
    assert find_reference(ReferenceInput(query=query)) == {"sources": []}


@pytest.mark.parametrize("query", ["一层层走怎么排队？", "图里怎么走？"])
def test_reference_search_asks_for_context_when_evidence_is_weak(query):
    result = find_reference(ReferenceInput(query=query))
    assert result["sources"] == []
    assert "？" in result["clarification"]


@pytest.mark.parametrize(("query", "source_id"), [
    ("循环队列入队出队后怎么数元素？", "hello-stacks-queues"),
    ("二叉树一层一层访问，左孩子和右孩子哪个先出队？", "hello-tree"),
    ("从无向图的顶点找带权最短路径，每轮怎么选最小值？", "oi-shortest-path"),
    ("找个中文资料讲讲 B+ 树", "oi-bplus"),
    ("KMP 模式匹配的 next 表", "oi-kmp"),
    ("最小生成树为什么每次选权值最小的边？", "oi-mst"),
    ("拓扑排序时入度为 0 的顶点什么时候入队？", "oi-topology"),
])
def test_reference_search_returns_specific_link_only_materials(query, source_id):
    source = find_reference(ReferenceInput(query=query))["sources"][0]
    assert source["id"] == source_id
    assert source["use"] == "link_only"
    assert source["license_url"].startswith("https://")
