"""数据结构公开阅读与练习入口。初始发布只登记原站链接及自写使用说明。"""
from __future__ import annotations

from dataclasses import dataclass
import re

from app.services.learning_source_review import reviewed_link


@dataclass(frozen=True)
class Publisher:
    name: str
    language: str
    terms_url: str


_HELLO = Publisher("Hello 算法", "中文", "https://github.com/krahets/hello-algo")
_OI = Publisher("OI Wiki", "中文", "https://github.com/OI-wiki/OI-wiki")
_ODS = Publisher("Open Data Structures · Pat Morin", "英文", "https://opendatastructures.org/")
_OPENDSA = Publisher("OpenDSA · Virginia Tech", "英文", "https://github.com/OpenDSA/OpenDSA")
_PKU = Publisher("北京大学", "中文", "https://www.icourse163.org/course/PKU-1002534001")
_ZJU = Publisher("浙江大学", "中文", "https://www.icourse163.org/course/ZJU-93001")
_MIT = Publisher("MIT OpenCourseWare", "英文", "https://ocw.mit.edu/pages/privacy-and-terms-of-use/")
_BERKELEY = Publisher("UC Berkeley", "英文", "https://fa26.datastructur.es/")
_PRINCETON = Publisher("Algorithms, 4th Edition · Princeton", "英文", "https://algs4.cs.princeton.edu/")


@dataclass(frozen=True)
class Resource:
    id: str
    title: str
    publisher: Publisher
    url: str
    section_codes: tuple[str, ...]
    terms: tuple[str, ...]
    guide: str
    kind: str = "topic"

    def public(self) -> dict | None:
        return reviewed_link({
            "id": self.id, "title": self.title, "original_title": self.title, "url": self.url,
            "publisher": self.publisher.name, "language": self.publisher.language,
            "license_url": self.publisher.terms_url, "guide": self.guide,
            "use": "link_only", "kind": self.kind, "version": "2026-11-24",
        })


_HELLO_URL = "https://www.hello-algo.com/"
_ODS_URL = "https://opendatastructures.org/ods-python/"
_MIT_URL = "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/pages/"
_FOCUS_SOURCES = {
    "hello-quick-sort": re.compile(r"交换法|双指针|哨兵划分|two.pointer", re.I),
    "princeton-quicksort": re.compile(r"交换法|双指针|hoare|two.pointer|相等元素", re.I),
    "oi-quick-sort": re.compile(r"三路|three.way|重复元素|等值", re.I),
    "opendsa-quicksort": re.compile(r"复杂度|complexity|平均|最坏", re.I),
}

RESOURCES = (
    Resource("hello-quick-sort", "快速排序：哨兵划分与递归", _HELLO,
             _HELLO_URL + "chapter_sorting/quick_sort/",
             ("8.3",), ("快速排序", "快排", "quicksort", "quick sort"),
             "看首元素作枢轴、右指针先扫、两端交换，以及划分后怎样继续递归。"),
    Resource("oi-quick-sort", "快速排序：划分与三路快排", _OI, "https://oi-wiki.org/basic/quick-sort/",
             ("8.3",), ("快速排序", "快排", "quicksort", "quick sort"),
             "对照普通划分、三路划分和相等元素较多时的处理。"),
    Resource("princeton-quicksort", "Quicksort：双向扫描、交换与代码", _PRINCETON,
             "https://algs4.cs.princeton.edu/23quicksort/",
             ("8.3",), ("快速排序", "快排", "quicksort", "quick sort"),
             "查看双向扫描与交换的图解、Java 实现和等值元素讨论。指针停止条件需与题目约定对照。"),
    Resource("opendsa-quicksort", "Quicksort：交互式划分与复杂度", _OPENDSA,
             "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/Quicksort.html",
             ("8.3",), ("快速排序", "快排", "quicksort", "quick sort"),
             "动手观察一趟划分，然后查看递归及复杂度分析。"),
    Resource("oi-bplus", "B+ 树", _OI, "https://next.oi-wiki.org/ds/bplus-tree/",
             ("7.3", "7.5"), ("b+树", "b+ 树", "b plus tree", "b+ tree"),
             "对照叶节点组织与范围查询，先核对题目对阶的定义。"),
    Resource("oi-kmp", "前缀函数与 KMP 算法", _OI, "https://oi-wiki.org/string/kmp/",
             ("4.1",), ("kmp", "前缀函数", "模式匹配"),
             "对照前缀函数与教材的 next 数组，注意下标和起始值约定。"),
    Resource("oi-shortest-path", "最短路", _OI, "https://oi-wiki.org/graph/shortest-path/",
             ("6.5",), ("最短路", "dijkstra", "floyd", "松弛"),
             "先确认是否有负权和要解的是单源问题还是全源问题。"),
    Resource("oi-dsu", "并查集", _OI, "https://oi-wiki.org/ds/dsu/",
             ("5.7",), ("并查集", "路径压缩", "按秩合并"), "练习查找代表元和合并时的父节点变化。"),
    Resource("oi-mst", "最小生成树", _OI, "https://oi-wiki.org/graph/mst/",
             ("6.4",), ("最小生成树", "kruskal", "prim算法"), "区分按顶点扩张和按边选取的方法，先确认图连通。"),
    Resource("oi-topology", "拓扑排序", _OI, "https://oi-wiki.org/graph/topo/",
             ("6.6",), ("拓扑排序", "拓扑序"), "对照入度更新与环检测。关键路径还需边权和活动定义。"),
    Resource("oi-bst", "二叉搜索树与平衡树", _OI, "https://oi-wiki.org/ds/bst/",
             ("7.3", "7.5"), ("搜索树", "排序树", "平衡树", "bst"),
             "看搜索树的有序约束和搜索路径，区分不同的平衡条件。"),
    Resource("opendsa-external-sort", "External Sorting", _OPENDSA,
             "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/ExternalSort.html",
             ("8.7",), ("外部排序", "归并段", "多路归并"), "按可用缓冲区和归并路数分析读写成本。"),
    Resource("opendsa-general-tree", "General Tree Implementations", _OPENDSA,
             "https://opendsa-server.cs.vt.edu/ODSA/StandaloneModules/help/20221201151914/html/GenTreeImplement.html",
             ("5.5",), ("孩子兄弟", "树和森林", "树与森林"), "核对第一个孩子和下一个兄弟怎样表示。"),
    Resource("opendsa-huffman", "Huffman Coding Trees", _OPENDSA,
             "https://opendsa-server.cs.vt.edu/ODSA/Books/CS3/html/Huffman.html",
             ("5.6",), ("哈夫曼编码", "huffman"), "看每轮合并规则与前缀码。相同权值时先确认约定。"),
    Resource("hello-complexity", "复杂度分析", _HELLO, _HELLO_URL + "chapter_computational_complexity/",
             ("1.3", "1.4", "1.5"), ("时间复杂度", "空间复杂度", "渐近"),
             "从循环次数、递归栈和额外存储看复杂度，便于给代码例子标注。"),
    Resource("hello-lists", "数组与链表", _HELLO, _HELLO_URL + "chapter_array_and_linkedlist/",
             ("2.*",), ("线性表", "顺序表", "链表", "数组"),
             "对比分配、访问与插入删除，和题目的位置编号约定一起阅读。"),
    Resource("hello-stacks-queues", "栈与队列", _HELLO, _HELLO_URL + "chapter_stack_and_queue/",
             ("3.*",), ("循环队列", "顺序队列", "出栈", "入栈", "栈与队列", "队列实现"),
             "对照栈顶和队头队尾位置，区分循环队列的满空约定。"),
    Resource("hello-hash", "哈希表", _HELLO, _HELLO_URL + "chapter_hashing/",
             ("7.4", "7.5"), ("散列", "哈希", "链地址", "开放定址"),
             "对照扩容与冲突处理，各探测规则以题目给定的公式为准。"),
    Resource("hello-tree", "树", _HELLO, _HELLO_URL + "chapter_tree/",
             ("5.1", "5.2", "5.3", "7.3"), ("二叉树", "树的遍历", "avl"),
             "看树形表示和遍历图解，线索和哈夫曼专题需另查。"),
    Resource("hello-graphs", "图", _HELLO, _HELLO_URL + "chapter_graph/",
             ("6.1", "6.2", "6.3"), ("邻接表", "邻接矩阵", "图的遍历", "bfs", "dfs"),
             "用动画看邻接表示和访问过程，先确认邻点访问次序。"),
    Resource("hello-search", "搜索", _HELLO, _HELLO_URL + "chapter_searching/",
             ("7.1", "7.2"), ("折半查找", "二分查找", "binary search"),
             "读不同二分边界及应用，注意教材的区间端点约定。"),
    Resource("hello-sort", "排序", _HELLO, _HELLO_URL + "chapter_sorting/",
             ("8.1", "8.2", "8.3", "8.4", "8.5", "8.6", "8.8"),
             ("内部排序", "排序稳定性", "排序算法", "快排", "枢轴", "堆排序", "基数排序"),
             "比较内部排序的稳定性、时间、额外空间和适用输入。"),
    Resource("ods-intro", "Introduction", _ODS, _ODS_URL + "1_Introduction.html",
             ("1.*",), (), "查抽象接口、模型与渐近分析的阅读背景。"),
    Resource("ods-array", "Array-Based Lists", _ODS, _ODS_URL + "2_Array_Based_Lists.html",
             ("2.1", "2.2", "2.7", "3.3", "4.2"), (), "看连续存储及数组实现的表和队列。"),
    Resource("ods-linked", "Linked Lists", _ODS, _ODS_URL + "3_Linked_Lists.html",
             ("2.3", "2.4", "2.5", "2.6", "2.7", "3.1", "3.3"), (),
             "对照单链、双链及边界节点的做法，静态链表需另查。"),
    Resource("ods-hash", "Hash Tables", _ODS, _ODS_URL + "5_Hash_Tables.html",
             ("7.4", "7.5"), (), "比较散列冲突处理实现与复杂度。"),
    Resource("ods-trees", "Binary Trees", _ODS, _ODS_URL + "6_Binary_Trees.html",
             ("5.1", "5.2", "5.3", "7.3"), (), "查二叉树结构、遍历过程及搜索树约定。"),
    Resource("ods-graphs", "Graphs", _ODS, _ODS_URL + "12_Graphs.html",
             ("6.1", "6.2", "6.3"), (), "查图的表示以及 BFS、DFS 的伪代码。"),
    Resource("ods-external", "External Memory Searching", _ODS, _ODS_URL + "14_External_Memory_Searchin.html",
             ("7.3", "7.5"), ("外存查找", "b树", "b-tree"), "对照外存代价模型和 B 树。"),
    Resource("ods-sorting", "Sorting Algorithms", _ODS, _ODS_URL + "11_Sorting_Algorithms.html",
             ("2.8", "8.1", "8.3", "8.4", "8.5", "8.6", "8.8"), (),
             "用伪代码核对归并、快速、堆、计数和基数排序。"),
    Resource("pku-course", "数据结构与算法", _PKU, _PKU.terms_url,
             ("1.*", "2.*", "3.*", "4.*", "5.*", "6.*", "7.*", "8.*"),
             (), "中文课程入口。具体内容以课程大纲和开放状态为准。", "course"),
    Resource("zju-course", "数据结构", _ZJU, _ZJU.terms_url,
             ("1.*", "2.*", "3.*", "5.*", "6.*", "7.*", "8.*"),
             (), "中文课程入口，公开页面提供课程大纲和练习平台入口。", "course"),
    Resource("mit-notes", "6.006 Introduction to Algorithms 讲义", _MIT, _MIT_URL + "lecture-notes/",
             ("1.*", "2.*", "5.*", "6.*", "7.*", "8.*"),
             (), "按讲义目录查找实现和复杂度证明。", "course"),
)

EXERCISE_COLLECTIONS = (
    Resource("mit-practice", "MIT 6.006 练习题目录", _MIT, _MIT_URL + "practice-problems/",
             ("1.*", "2.*", "5.*", "6.*", "7.*", "8.*"), (),
             "原站目录含公开解答，适合自主练习。", "exercise_collection"),
    Resource("berkeley-labs", "UC Berkeley CS 61B 课程与作业", _BERKELEY, _BERKELEY.terms_url,
             ("2.*", "3.*", "5.*", "6.*", "7.*", "8.*"), (),
             "按课表找相应讨论题或作业。有些提交入口需要课程权限。", "exercise_collection"),
    Resource("zju-practice", "浙江大学数据结构课程的练习入口", _ZJU, _ZJU.terms_url,
             ("1.*", "2.*", "3.*", "5.*", "6.*", "7.*", "8.*"), (),
             "从官方课程的课程资源进入编程练习平台。", "exercise_collection"),
)


def _section_match(resource: Resource, section_code: str) -> bool:
    return bool(section_code) and (
        section_code in resource.section_codes or f"{section_code.split('.')[0]}.*" in resource.section_codes
    )


def public_references(query: str, section_code: str = "") -> list[dict]:
    matched = []
    chinese = "中文" in query or "汉语" in query
    for entry in RESOURCES:
        if chinese and entry.publisher.language != "中文":
            continue
        relevance = max((len(term) for term in entry.terms if (
            term in query if not term.isascii() else re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", query)
        )), default=0)
        exact = section_code in entry.section_codes
        if relevance or _section_match(entry, section_code):
            focus = _FOCUS_SOURCES.get(entry.id)
            matched.append((entry.kind == "topic", bool(focus and focus.search(query)), relevance, exact, entry))
    matched.sort(key=lambda item: item[:4], reverse=True)
    return [link for _, _, _, _, entry in matched if (link := entry.public()) is not None][:5]


def public_exercise_collections(section_code: str) -> list[dict]:
    return [link for entry in EXERCISE_COLLECTIONS
            if _section_match(entry, section_code) and (link := entry.public()) is not None]
