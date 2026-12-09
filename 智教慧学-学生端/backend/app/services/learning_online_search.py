"""通过固定的公开检索端点找课程长尾出处。只发送登记过的公共术语。"""
from __future__ import annotations

import asyncio
from base64 import b64decode
from collections import OrderedDict
from html import unescape
import json
import re
from time import monotonic
import unicodedata
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from app.core.config import settings
from app.services.learning_capabilities import CAPABILITY_BY_SECTION
from app.services.learning_tool_topics import public_topic


_TOPICS = {
    "线索二叉树": "Threaded binary tree", "广义表": "Generalized list",
    "十字链表": "Sparse matrix orthogonal list", "稀疏矩阵": "Sparse matrix",
    "拓扑排序": "Topological sorting", "关键路径": "Critical path method",
    "置换选择": "Replacement selection sorting", "败者树": "Tournament tree",
    "折半查找": "Binary search", "二分查找": "Binary search", "循环队列": "Circular queue",
    "二叉树遍历": "Binary tree traversal", "二叉搜索树": "Binary search tree",
    "归并排序": "Merge sort", "快速排序": "Quicksort", "堆排序": "Heapsort",
    "希尔排序": "Shellsort", "折半插入排序": "Binary insertion sort",
    "冒泡排序": "Bubble sort", "直接插入排序": "Insertion sort", "插入排序": "Insertion sort",
    "选择排序": "Selection sort", "计数排序": "Counting sort", "基数排序": "Radix sort",
    "桶排序": "Bucket sort", "红黑树": "Red-black tree", "邻接表": "Adjacency list",
    "邻接矩阵": "Adjacency matrix", "深度优先遍历": "Depth-first search",
    "广度优先遍历": "Breadth-first search", "最短路": "Shortest path problem",
    "外部排序": "External sorting", "并查集": "Disjoint-set data structure",
    "最小生成树": "Minimum spanning tree", "最短路径": "Shortest path problem",
    "b+树": "B+ tree", "b树": "B-tree", "kmp": "Knuth–Morris–Pratt algorithm",
    "跳表": "Skip list", "散列": "Hash table", "哈希": "Hash table",
    "广度优先": "Breadth-first search", "深度优先": "Depth-first search",
    "bfs": "Breadth-first search", "dfs": "Depth-first search", "avl": "AVL tree",
    "哈夫曼编码": "Huffman coding", "复杂度": "Computational complexity",
    "字典树": "Trie", "二分图": "Bipartite graph", "Kruskal": "Kruskal",
    "栈": "Stack", "循环队列": "Circular queue",
}
_SECTION_TITLES = {name.split(" ", 1)[0]: name.split(" ", 1)[1]
                   for name in CAPABILITY_BY_SECTION if re.match(r"^\d+\.\d+ ", name)}
_TOPIC_ALIASES = {"Shell sort": "Shellsort", "Shell-sort": "Shellsort", "归并": "归并排序", "二路归并": "归并排序"}
_EQUIVALENT_TERMS = {
    "广度优先遍历": {"广度优先", "bfs", "breadth-first search"},
    "深度优先遍历": {"深度优先", "dfs", "depth-first search"},
    "二分查找": {"折半查找", "binary search"},
}
_QUICK_FOCUS = (
    (re.compile(r"三路|three[ -]way", re.I), "快速排序 三路划分", "Quicksort three-way partition"),
    (re.compile(r"lomuto", re.I), "快速排序 Lomuto 划分", "Quicksort Lomuto partition"),
    (re.compile(r"hoare", re.I), "快速排序 Hoare 划分", "Quicksort Hoare partition"),
    (re.compile(r"交换法|双指针|两个指针|左右指针|哨兵划分|two[ -]pointer", re.I), "快速排序 双指针交换", "Quicksort two-pointer partition"),
    (re.compile(r"挖坑法|填坑法"), "快速排序 挖坑法", "Quicksort hole partition"),
    (re.compile(r"重复元素|相等元素|等值|停位|duplicates?|equal keys", re.I), "快速排序 相等元素", "Quicksort equal keys"),
    (re.compile(r"复杂度|最坏|平均|complexity", re.I), "快速排序 复杂度", "Quicksort analysis"),
)
_QUICK_ENGLISH = {zh: en for _, zh, en in _QUICK_FOCUS}
_PRACTICE_TERMS = {
    "high_stop": ("快速排序 挖坑法 右指针停位", "Quicksort partition right pointer trace", "Quicksort"),
    "equal_scan": ("快速排序 相等元素 扫描停位", "Quicksort partition equal keys trace", "Quicksort"),
    "left_fill": ("快速排序 挖坑法 写回", "Quicksort hole partition trace", "Quicksort"),
    "pivot_index": ("快速排序 划分 枢轴归位", "Quicksort partition pivot position", "Quicksort"),
    "duplicate_enqueue": ("BFS 共同邻点 重复入队", "Breadth-first search duplicate enqueue", "Breadth-first search"),
    "next_vertex": ("BFS 下一次出队", "Breadth-first search next vertex", "Breadth-first search"),
    "visit_order": ("BFS 完整访问顺序", "Breadth-first search traversal order", "Breadth-first search"),
    "connectivity": ("BFS 连通性判断", "Breadth-first search graph connectivity", "Breadth-first search"),
    "full_rejection": ("循环队列 队满 入队", "Circular queue full enqueue", "Circular queue"),
    "wraparound": ("循环队列 下标回绕", "Circular queue wrap-around index", "Circular queue"),
    "empty_rejection": ("循环队列 队空 出队", "Circular queue empty dequeue", "Circular queue"),
    "insert_slot": ("循环队列 写入下标", "Circular queue insertion index", "Circular queue"),
}
_PRACTICE_QUERIES = {zh: (en, base) for zh, en, base in _PRACTICE_TERMS.values()}
_PRACTICE_QUERY_BY_TEXT = {zh.casefold(): zh for zh in _PRACTICE_QUERIES}
_TERMS = tuple(sorted(
    set(_TOPIC_ALIASES) | set(_TOPICS) | set(_TOPICS.values()) | set(_SECTION_TITLES.values()) | {
        name for spec in CAPABILITY_BY_SECTION.values() for name in spec.node_names
        if 3 <= len(name) <= 20 and not re.match(r"^\d+\.\d+", name)
    }, key=lambda word: (-len(word), word),
))
_PUBLIC_QUERIES = {*_TERMS, *_QUICK_ENGLISH, *_PRACTICE_QUERIES, "KMP"}
_SITES = {
    "www.hello-algo.com": "Hello 算法", "oi-wiki.org": "OI Wiki",
    "opendatastructures.org": "Open Data Structures", "opendsa-server.cs.vt.edu": "OpenDSA",
    "ocw.mit.edu": "MIT OpenCourseWare", "fa26.datastructur.es": "UC Berkeley CS 61B",
    "www.icourse163.org": "中国大学 MOOC",
    "algs4.cs.princeton.edu": "Algorithms, 4th Edition · Princeton",
}
_LIVE_GUIDE = "在线发现的原站入口，条目的复用许可和教学适用性待核。"
_OPENDSA_URL = "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/"
_OI_CATALOG = "https://api.github.com/repos/OI-wiki/OI-wiki/contents/mkdocs.yml"
_OI_PAGE = re.compile(r"^\s*-\s+([^:\n]{2,90}):\s+((?:basic|ds|graph|string)/[a-z0-9/-]+)\.md\s*$", re.M)
_OI_TERMS = {"Kruskal": "最小生成树", "广度优先遍历": "BFS", "深度优先遍历": "DFS", "KMP": "前缀函数与 KMP 算法"}
_WIKI_METHOD_TITLES = {
    "字典树": re.compile(r"(?:字典[树樹]|前[缀綴][树樹]|\btrie\b)", re.I),
    "二分图": re.compile(r"二分[图圖]|bipartite graph", re.I),
    "Kruskal": re.compile(r"(?:kruskal|克[鲁魯]斯(?:卡[尔爾]|克[尔爾])).{0,8}(?:算法|algorithm)", re.I),
}
_INDEX: tuple[float, dict] | None = None
_OI_INDEX: tuple[float, list[tuple[str, str]]] | None = None
_EXERCISE_HEADING = re.compile(r"\b(?:exercises?|quizzes?|practice|proficiency)\b", re.I)
_CACHE: OrderedDict[tuple, tuple[float, list[dict]]] = OrderedDict()
_SLOTS = asyncio.Semaphore(2)
_INDEX_LOCK = asyncio.Lock()
_OI_LOCK = asyncio.Lock()


def practice_search_term(focus: str, default: str) -> str:
    return _PRACTICE_TERMS[focus][0] if focus in _PRACTICE_TERMS else default


def public_query(message: str, section: str | None) -> str:
    """返回登记值本身，禁止把原始句子、附件或标识拼到搜索请求。"""
    normalized = unicodedata.normalize("NFKC", message).casefold().replace("–", "-")
    if normalized in _PRACTICE_QUERY_BY_TEXT:
        return _PRACTICE_QUERY_BY_TEXT[normalized]
    topic = public_topic(message)
    inferred = _TOPIC_ALIASES.get(topic, topic)
    if inferred == "快速排序" or section == "8.3" and re.search(
        r"交换法|哨兵划分|挖坑法|填坑法|\b(?:hoare|lomuto)\b", normalized,
    ):
        return next((zh for pattern, zh, _ in _QUICK_FOCUS if pattern.search(normalized)), "快速排序")
    # 明确英文等值表达保留旧行为。更长的口语描述走共用主题识别。
    if inferred in {"Kruskal", "二分图", "字典树"}:
        return inferred
    equivalents = _EQUIVALENT_TERMS.get(inferred, set())
    for term in _TERMS:
        key = term.casefold().replace("–", "-")
        if inferred and key != inferred.casefold() and key not in equivalents:
            continue
        if key.isascii():
            found = re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", normalized)
        elif len(key) > 1 and key != "二分":
            found = key in normalized or key.replace("+", "+ ") in normalized
        else:
            found = key == normalized.strip()
        if found:
            return _TOPIC_ALIASES.get(term, term)
    return inferred or _SECTION_TITLES.get(section or "", "")


async def _body(client: httpx.AsyncClient, url: str, limit: int, **kwargs) -> bytes:
    async with client.stream("GET", url, **kwargs) as response:
        response.raise_for_status()
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > limit:
                raise ValueError("在线目录响应超过限制")
    return bytes(body)


async def _json(client: httpx.AsyncClient, url: str, **kwargs) -> dict:
    data = json.loads(await _body(client, url, 160_000, **kwargs))
    if not isinstance(data, dict):
        raise ValueError("在线目录响应不符合预期")
    return data


def _link(title: str, url: str, publisher: str, language: str, *, kind: str, source_id: str = "") -> dict:
    return {
        "id": source_id, "title": title, "original_title": title, "url": url, "guide": _LIVE_GUIDE,
        "publisher": publisher, "language": language, "kind": kind, "use": "link_only",
        "allowed_uses": ["link"], "review_status": "discovered",
    }


def _oi_links(query: str, entries: list[tuple[str, str]]) -> list[dict]:
    """本地匹配可信站点标题；查询文本不参与外部 HTTP 请求。"""
    normalized = unicodedata.normalize("NFKC", query).casefold()
    ranked = []
    for raw_title, path in entries:
        title = raw_title.strip("'\"")
        terms = re.split(r"[（）()]", unicodedata.normalize("NFKC", title).casefold())
        found = max((len(term) for term in map(str.strip, terms) if len(term) >= 2 and (
            re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", normalized) if term.isascii()
            else term in normalized
        )), default=0)
        if found:
            ranked.append((-found, len(title), title, path))
    ranked.sort()
    top = ranked[0][0] if ranked else 0
    return [_link(title, f"https://oi-wiki.org/{path}/", "OI Wiki", "中文", kind="reading")
            for score, _, title, path in ranked[:3] if score == top]


async def _oi_search(client: httpx.AsyncClient, query: str) -> list[dict]:
    global _OI_INDEX
    async with _OI_LOCK:
        if _OI_INDEX is None or monotonic() - _OI_INDEX[0] >= 3600:
            data = await _json(client, _OI_CATALOG)
            if data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
                raise ValueError("公开目录格式变化")
            nav = b64decode(data["content"]).decode("utf-8")
            entries = _OI_PAGE.findall(nav)
            if not entries:
                raise ValueError("公开目录没有可读章节")
            _OI_INDEX = (monotonic(), entries)
        return _oi_links(query, _OI_INDEX[1])


async def discover_by_public_title(query: str) -> tuple[list[dict], str]:
    """课程词未覆盖时，仍可用原站自动更新的标题发现资料。"""
    try:
        async with asyncio.timeout(4), httpx.AsyncClient(timeout=3.5, follow_redirects=False) as client:
            links = await _oi_search(client, query)
    except _SEARCH_ERRORS:
        return [], "unavailable"
    return links, "searched" if links else "no_topic"


async def _wiki_search(client: httpx.AsyncClient, topic: str, language: str) -> list[dict]:
    hosts = {"中文": "zh.wikipedia.org", "英文": "en.wikipedia.org"}
    host = hosts[language]
    base = "快速排序" if topic in _QUICK_ENGLISH else topic
    query = _TOPICS.get(base, base) if language == "英文" else base
    result = await _json(client, f"https://{host}/w/api.php", params={
        "action": "query", "format": "json", "list": "search", "srnamespace": 0,
        "srsearch": query, "srlimit": 4, "srprop": "", "maxlag": 3,
    })
    if "error" in result:
        raise ValueError("维基百科检索未完成")
    items = (result.get("query") or {}).get("search") or []
    links = [_link(row["title"][:140], f"https://{host}/?curid={row['pageid']}", "维基百科",
                  language, kind="topic", source_id=f"{host}:{row['pageid']}")
            for row in items[:4] if isinstance(row, dict) and type(row.get("pageid")) is int
            and isinstance(row.get("title"), str) and row["title"].strip()]
    if rule := _WIKI_METHOD_TITLES.get(topic):
        return [row for row in links if rule.search(row["title"])]
    if language == "中文":
        exact = [row for row in links if query in row["title"]]
        return exact or links
    return links


async def _brave_search(client: httpx.AsyncClient, topic: str, language: str, kind: str, key: str) -> list[dict]:
    english = _PRACTICE_QUERIES.get(topic, ("", ""))[0] or _QUICK_ENGLISH.get(topic, _TOPICS.get(topic, topic))
    query = english if language == "英文" else topic
    suffix = (" exercises" if language == "英文" else " 练习") if kind == "exercise" else ""
    site_filter = " OR ".join("site:" + site for site in _SITES)
    result = await _json(client, "https://api.search.brave.com/res/v1/web/search",
                         params={"q": f"{query}{suffix} ({site_filter})", "count": 8,
                                 "search_lang": "zh-hans" if language == "中文" else "en"},
                         headers={"X-Subscription-Token": key})
    links = []
    for item in (result.get("web") or {}).get("results") or []:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        try:
            parts = urlsplit(item["url"])
            if (parts.scheme != "https" or parts.hostname not in _SITES or parts.username is not None
                    or parts.port not in (None, 443)):
                continue
        except ValueError:
            continue
        title = item.get("title")
        if isinstance(title, str) and title.strip():
            url = urlunsplit(("https", parts.hostname, parts.path, "", parts.fragment))
            links.append(_link(unescape(title)[:140], url, _SITES[parts.hostname], language, kind=kind))
    return links


def _title_words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold().replace("+", " plus ")))


def _opendsa_links(index: dict, english_topic: str, kind: str) -> list[dict]:
    term = _title_words(english_topic).removesuffix(" algorithm")
    if term == "replacement selection sorting":
        term = "replacement selection"
    if not _title_words(english_topic):
        return []
    # 搜索只使用原站的标题、模块名和锚点，练习结果要求存在单独的练习标题。
    match = re.compile(rf"\b{re.escape(term)}s?\b" + (r"(?! tree)" if term == "binary search" else ""))
    names = index["docnames"]
    titles = {position: heading for heading, locations in index["alltitles"].items()
              for position, anchor in locations if anchor is None}
    ranked = []
    for heading, locations in index["alltitles"].items():
        if kind == "exercise" and not _EXERCISE_HEADING.search(heading):
            continue
        direct = bool(match.search(_title_words(heading)))
        for position, anchor in locations:
            if type(position) is not int or not 0 <= position < len(names):
                continue
            parent = titles.get(position, "")
            if not (direct or kind == "exercise" and match.search(_title_words(parent))):
                continue
            name = names[position]
            if not re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", name):
                continue
            url = _OPENDSA_URL + name + ".html"
            if anchor:
                url += "#" + quote(anchor, safe="")
            ranked.append((not direct, heading != parent, heading, url))
    seen = set()
    links = []
    for _, _, heading, url in sorted(ranked):
        if url not in seen:
            links.append(_link(heading[:140], url, "OpenDSA · Virginia Tech", "英文", kind=kind))
            seen.add(url)
    return links[:4]


async def _load_opendsa_index(client: httpx.AsyncClient) -> dict:
    marker = re.compile(rb',"docnames"\s*:\s*\[[^\]]*\]')
    signature = b"Search.setIndex("
    body = bytearray()
    async with client.stream("GET", _OPENDSA_URL + "searchindex.js") as response:
        response.raise_for_status()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > 1_500_000:
                raise ValueError("OpenDSA 索引响应超过限制")
            # 当前 Sphinx 索引把两份标题表放在最前。收到它们即可停止下载，不需要词频等数据。
            if body.startswith(signature + b'{"alltitles":') and (end := marker.search(body)):
                return json.loads(body[len(signature):end.end()] + b"}")
    text = body.decode().strip().removesuffix(";")
    if not text.startswith(signature.decode()) or not text.endswith(")"):
        raise ValueError("OpenDSA 索引格式变化")
    data = json.loads(text[len(signature):-1])
    return {key: data[key] for key in ("alltitles", "docnames")}


async def _opendsa_search(client: httpx.AsyncClient, topic: str, kind: str) -> list[dict]:
    global _INDEX
    targeted, base = _PRACTICE_QUERIES.get(topic, ("", ""))
    english = targeted or _QUICK_ENGLISH.get(topic, _TOPICS.get(topic, topic))
    if not _title_words(english):
        return []
    async with _INDEX_LOCK:
        if not _INDEX or monotonic() - _INDEX[0] >= 3600:
            _INDEX = (monotonic(), await _load_opendsa_index(client))
        index = _INDEX[1]
    matches = _opendsa_links(index, english, kind)
    if not matches and (base or topic in _QUICK_ENGLISH):
        return _opendsa_links(index, base or "Quicksort", kind)
    return matches


_SEARCH_ERRORS = (OSError, httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError, IndexError)


async def discover(topic: str, language: str, kind: str, *, allow_other_language: bool = True) -> tuple[list[dict], str]:
    if topic not in _PUBLIC_QUERIES:
        return [], "empty"
    key = settings.TEACHING_RUNTIME_BRAVE_SEARCH_KEY.get_secret_value()
    cache_key = (topic, language, kind, bool(key), allow_other_language)
    cached = _CACHE.get(cache_key)
    if cached and monotonic() - cached[0] < 1800:
        _CACHE.move_to_end(cache_key)
        return cached[1], "searched" if cached[1] else "empty"

    async def request() -> list[dict]:
        headers = {"User-Agent": "OneStudentOneLesson/1.0 (data structures course link discovery)"}
        async with _SLOTS, httpx.AsyncClient(timeout=5.8, follow_redirects=False, headers=headers) as public_client:
            async with httpx.AsyncClient(timeout=5.8, follow_redirects=False, trust_env=False, headers=headers) as keyed_client:
                calls = []
                if key:
                    calls.append(_brave_search(keyed_client, topic, language, kind, key))
                if language == "英文" or allow_other_language:
                    calls.append(_opendsa_search(public_client, topic, kind))
                if kind == "reading":
                    if language == "中文" or allow_other_language:
                        calls.append(_oi_search(public_client, _OI_TERMS.get(topic, "快速排序" if topic in _QUICK_ENGLISH else topic)))
                    calls.append(_wiki_search(public_client, topic, language))
                results = await asyncio.gather(*(
                    asyncio.wait_for(call, timeout=6.2) for call in calls
                ), return_exceptions=True)
        if results and all(isinstance(result, Exception) for result in results):
            raise ValueError("在线检索暂不可用")
        rows = [row for result in results if isinstance(result, list) for row in result]
        if language == "中文":
            rows.sort(key=lambda row: row["language"] != language)
        return rows

    try:
        rows = await asyncio.wait_for(request(), timeout=7.3)
    except _SEARCH_ERRORS:
        return [], "unavailable"
    _CACHE[cache_key] = (monotonic(), rows)
    if len(_CACHE) > 128:
        _CACHE.popitem(last=False)
    return rows, "searched" if rows else "empty"
