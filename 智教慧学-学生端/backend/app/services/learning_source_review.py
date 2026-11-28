"""公开资料条目准入。目录发布和题库授权使用同一份逐条决策。"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class SourceReview:
    license_label: str
    policy_url: str
    decision: str = "link_only"
    version: str = "2026-11-24"
    allowed_uses: tuple[str, ...] = ("link",)
    alternate_url: str = ""


_OI = SourceReview("项目声明 CC BY-SA 4.0，适用项目附加署名说明", "https://github.com/OI-wiki/OI-wiki")
_HELLO = SourceReview("项目声明文字与插图为 CC BY-NC-SA 4.0", "https://github.com/krahets/hello-algo")
_ODS = SourceReview("作者站点的在线版采用 CC BY 2.5 加拿大版", "https://opendatastructures.org/")
_OPEN_DSA = SourceReview("项目仓库列出 MIT 许可，具体题目、素材及依赖的复用条件分别核对",
                        "https://github.com/OpenDSA/OpenDSA/blob/master/MIT-license.txt")
_MIT_OCW = SourceReview("MIT OCW 通用条款为 CC BY-NC-SA 4.0，个别材料有例外",
                       "https://ocw.mit.edu/pages/privacy-and-terms-of-use/")
_MOOC_PKU = SourceReview("官方课程页面可公开查看，页面材料的站内复用许可待核",
                         "https://www.icourse163.org/course/PKU-1002534001")
_MOOC_ZJU = SourceReview("官方课程页面可公开查看，课程内容和题库许可分别核对",
                         "https://www.icourse163.org/course/ZJU-93001")
_CS61B = SourceReview("官方课表可公开查看，各项作业与答案的复用许可待核", "https://fa26.datastructur.es/")

# 每个 ID 独立准入。暂停个别页面时将该 ID 的 decision 改为 withdrawn。
def _hello(path: str, *, page: bool = False) -> SourceReview:
    location = "blob" if page else "tree"
    return replace(_HELLO, alternate_url=f"https://github.com/krahets/hello-algo/{location}/main/docs/{path}")


LEGACY_SOURCE_URLS = {
    "opendsa-tree-traversal": "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/BinaryTreeTraversal.html",
    "opendsa-huffman-rst": "https://github.com/OpenDSA/OpenDSA/blob/master/RST/en/Binary/Huffman.rst",
    "runestone-brackets": "https://runestone.academy/ns/books/published/pythonds3/BasicDS/SimpleBalancedParentheses.html",
    "jmu-circular-queue": "https://w3.cs.jmu.edu/spragunr/CS240_F12/ConciseNotes.pdf#page=33",
    "ubc-kmp": "https://www.cs.ubc.ca/labs/algorithms/Courses/CPSC445-08/Handouts/kmp.pdf",
    "mit-shortest-recitation": ("https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/"
                                "6afd7e9a85d7d36e204533569f9fccf6_MIT6_006S20_r09.pdf"),
    "princeton-stacks": "https://algs4.cs.princeton.edu/13stacks/",
    "princeton-bst": "https://algs4.cs.princeton.edu/32bst/",
}


SOURCE_REVIEWS = {
    "hello-quick-sort": _hello("chapter_sorting/quick_sort.md", page=True),
    "oi-quick-sort": replace(_OI, alternate_url="https://github.com/OI-wiki/OI-wiki/blob/master/docs/basic/quick-sort.md"),
    "princeton-quicksort": SourceReview("作者网页可公开查看，站内读取与复用许可待核",
                                       "https://algs4.cs.princeton.edu/23quicksort/"),
    "opendsa-quicksort": _OPEN_DSA,
    "oi-bplus": _OI,
    "oi-kmp": _OI,
    "oi-shortest-path": _OI,
    "oi-dsu": _OI,
    "oi-mst": _OI,
    "oi-topology": _OI,
    "oi-bst": _OI,
    "opendsa-external-sort": _OPEN_DSA,
    "opendsa-general-tree": _OPEN_DSA,
    "opendsa-huffman": _OPEN_DSA,
    "opendsa-huff-proof": _OPEN_DSA,
    "opendsa-graph-traversal": _OPEN_DSA,
    "opendsa-graph-intro": _OPEN_DSA,
    "hello-complexity": _hello("chapter_computational_complexity"),
    "hello-lists": _hello("chapter_array_and_linkedlist"),
    "hello-stacks-queues": _hello("chapter_stack_and_queue"),
    "hello-hash": _hello("chapter_hashing"),
    "hello-tree": _hello("chapter_tree"),
    "hello-graphs": _hello("chapter_graph"),
    "hello-graph-traversal": _hello("chapter_graph/graph_traversal.md", page=True),
    "hello-search": _hello("chapter_searching"),
    "hello-sort": _hello("chapter_sorting"),
    "ods-intro": _ODS,
    "ods-array": _ODS,
    "ods-linked": _ODS,
    "ods-hash": _ODS,
    "ods-trees": _ODS,
    "ods-graphs": _ODS,
    "ods-external": _ODS,
    "ods-sorting": _ODS,
    "pku-course": _MOOC_PKU,
    "zju-course": _MOOC_ZJU,
    "mit-notes": _MIT_OCW,
    "mit-practice": _MIT_OCW,
    "berkeley-labs": _CS61B,
    "zju-practice": _MOOC_ZJU,
    "opendsa.bfs-trace.v1": _OPEN_DSA,
    "opendsa.circular-queue-trace.v1": _OPEN_DSA,
    "mit-6006.bfs-ps5.v1": replace(_MIT_OCW, version="2026-11-29"),
    "chalmers.bfs-a1d.v1": SourceReview(
        "课程公开练习，含来自教材的题材，站内复用条件待核",
        "https://chalmersgu-data-structure-courses.github.io/general-course-information/exercises/6-graphs.html",
        version="2026-11-29",
    ),
    "toronto-esc190.circular-queue-q5.v1": SourceReview(
        "课程公开试卷，站内复用许可待核", "https://www.cs.toronto.edu/~guerzhoy/190/", version="2026-11-29",
    ),
    "leetcode.circular-queue-622.v1": SourceReview(
        "平台公开题页，站内复用许可待核", "https://leetcode.com/terms/", version="2026-11-29",
    ),
    "ods.graph-connectivity-12-4.v1": replace(
        _ODS, policy_url="https://creativecommons.org/licenses/by/2.5/ca/",
        decision="approved", allowed_uses=("link", "inline_practice"), version="2026-11-29",
    ),
    "ods.arrayqueue-2-3.v1": replace(
        _ODS, policy_url="https://creativecommons.org/licenses/by/2.5/ca/",
        decision="approved", allowed_uses=("link", "inline_practice"), version="2026-11-29",
    ),
    "opendsa.tree-preorder.v1": _OPEN_DSA,
    "opendsa.tree-inorder.v1": _OPEN_DSA,
    "opendsa.tree-postorder.v1": _OPEN_DSA,
    "opendsa-tree-traversal": _OPEN_DSA,
    "opendsa-huffman-rst": _OPEN_DSA,
    "mit-shortest-recitation": _MIT_OCW,
    "runestone-brackets": SourceReview(
        "在线教材声明 CC BY-NC-SA 4.0",
        "https://runestone.academy/ns/books/published/pythonds3/index.html",
        alternate_url="https://github.com/RunestoneInteractive/pythonds/blob/master/_sources/BasicDS/SimpleBalancedParentheses.rst",
    ),
    "jmu-circular-queue": SourceReview("校方课程讲义可公开查看，站内复用许可待核",
                                      LEGACY_SOURCE_URLS["jmu-circular-queue"]),
    "ubc-kmp": SourceReview("校方课程讲义可公开查看，站内复用许可待核", LEGACY_SOURCE_URLS["ubc-kmp"]),
    "princeton-stacks": SourceReview("作者网页可公开查看，站内读取与复用许可待核",
                                     LEGACY_SOURCE_URLS["princeton-stacks"]),
    "princeton-bst": SourceReview("作者网页可公开查看，站内读取与复用许可待核",
                                  LEGACY_SOURCE_URLS["princeton-bst"]),
}


def source_use_allowed(source_id: str | None, use: str) -> bool:
    review = SOURCE_REVIEWS.get(source_id) if source_id else None
    if review is None or review.decision not in {"link_only", "approved"}:
        return False
    return use in review.allowed_uses and (use == "link" or review.decision == "approved")


def public_link_review(source_id: str | None) -> SourceReview | None:
    return SOURCE_REVIEWS[source_id] if source_use_allowed(source_id, "link") else None


def link_allowed(source_id: str | None) -> bool:
    return public_link_review(source_id) is not None


def reviewed_link(item: dict) -> dict | None:
    review = public_link_review(item["id"])
    if review is None:
        return None
    return {
        **item,
        "license_url": review.policy_url,
        "license_label": review.license_label,
        "review_status": "catalogued",
        "review_version": review.version,
        "allowed_uses": ["link"],
        **({"alternate_url": review.alternate_url} if review.alternate_url else {}),
    }
