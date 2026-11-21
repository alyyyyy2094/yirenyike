# -*- coding: utf-8 -*-
"""P6/A604 概念、推理、证明与编程类评价方式登记。

边界：
- 只有单选/填空等客观题可以自动判对错；
- 概念量表与证明量表只做机器预检，最终通过必须人工审阅；
- 编程题只做静态要点检查，不执行学生代码，不宣称运行正确。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EvaluationMethod:
    mode: str
    label: str
    executor: str
    executor_version: str
    auto_judgement: str
    requires_manual_review: bool
    accepted_response: str
    boundaries: tuple[str, ...]


@dataclass(frozen=True)
class Rubric:
    rubric_id: str
    section_code: str
    method: str
    mode: str
    claims: tuple[tuple[str, tuple[str, ...]], ...]
    min_matched: int
    note: str


METHODS = {
    "single_choice": EvaluationMethod(
        "single_choice", "单选客观题", "practice_service.objective", "v1", "full", False,
        "A/B/C/D 选项", ("只判定选项；不解释、不推断学生掌握度。",),
    ),
    "concept_rubric": EvaluationMethod(
        "concept_rubric", "概念量表", "evaluation_methods.concept", "v1", "precheck_only", True,
        "自然语言要点", ("按关键词命中做预检；同义表达可能漏判，必须人工复核。",),
    ),
    "proof_rubric": EvaluationMethod(
        "proof_rubric", "证明量表", "evaluation_methods.proof", "v1", "precheck_only", True,
        "分点论证", ("只检查关键论点是否出现；不判定证明严谨性，不能自动通过。",),
    ),
    "programming_static": EvaluationMethod(
        "programming_static", "编程静态检查", "evaluation_methods.programming_static", "v1", "precheck_only", True,
        "代码文本", ("不执行代码、不建沙箱；只检查必需/禁止要点，运行正确性必须人工复验。",),
    ),
    "manual_review": EvaluationMethod(
        "manual_review", "人工审阅", "evaluation_methods.manual", "v1", "none", True,
        "任意文本或代码", ("没有自动判定；审阅人、日期和结论必须单独记录。",),
    ),
}

RUBRICS = {
    "huffman_optimality": Rubric(
        "rubric.huffman_optimality.v1", "5.6", "huffman_optimality", "proof_rubric",
        (
            ("每次合并最小两棵", ("最小", "两棵", "合并")),
            ("前缀码", ("前缀码", "前缀编码", "无二义")),
            ("WPL 最小", ("WPL", "带权路径", "最小")),
            ("结构非唯一", ("不唯一", "非唯一", "多棵")),
        ),
        3, "事实卡之外，要求至少覆盖合并策略、前缀码、WPL 与非唯一性。",
    ),
    "bplus_order": Rubric(
        "rubric.bplus_order.v1", "7.3", "bplus_order", "concept_rubric",
        (
            ("关键字在叶子", ("叶子", "所有关键字")),
            ("叶子链表", ("链表", "链接", "顺序遍历")),
            ("叶子同层", ("同一层", "同层", "等高")),
            ("非叶只作索引", ("索引", "不存记录", "不保存数据")),
        ),
        3, "B+ 树结构事实；完整插入/删除仍不在自动判定范围。",
    ),
    "avl_rotate": Rubric(
        "rubric.avl_rotate.v1", "7.3", "avl_rotate", "concept_rubric",
        (
            ("平衡因子", ("平衡因子", "高度差", "BF")),
            ("LL/RR", ("LL", "RR", "左左", "右右")),
            ("LR/RL", ("LR", "RL", "左右", "右左")),
            ("旋转恢复平衡", ("旋转", "恢复", "平衡")),
        ),
        3, "要求说清失衡类型与旋转方向；完整 AVL 树操作另由页面演示。",
    ),
    "replacement_selection": Rubric(
        "rubric.replacement_selection.v1", "8.7", "replacement_selection", "concept_rubric",
        (
            ("内存工作区", ("内存", "工作区", "缓冲区")),
            ("当前归并段", ("当前", "归并段", "run")),
            ("暂存下一段", ("下一段", "暂存", "冻结")),
            ("平均段长 2M", ("2M", "两倍", "平均段长")),
        ),
        3, "置换—选择的过程与平均段长要分开；平均段长不是每个输入的精确值。",
    ),
    "loser_tree": Rubric(
        "rubric.loser_tree.v1", "8.7", "loser_tree", "concept_rubric",
        (
            ("败者留在内部结点", ("败者", "内部结点", "loser")),
            ("胜者继续上送", ("胜者", "上送", "winner")),
            ("比较 log2 k", ("log2", "log", "比较次数")),
            ("更新沿路径", ("路径", "更新", "叶子")),
        ),
        3, "败者树比较次数与更新路径；完整更新过程另由页面演示。",
    ),
    "union_find": Rubric(
        "rubric.union_find.v1", "5.7", "union_find", "concept_rubric",
        (
            ("父指针", ("parent", "父指针", "父结点")),
            ("路径压缩", ("路径压缩", "压缩")),
            ("按秩合并", ("按秩", "秩", "rank")),
            ("Kruskal 判环", ("Kruskal", "判环", "连通分量")),
        ),
        3, "并查集概念与优化；5.7 的题目资源由 A603 审核题库补齐。",
    ),
    "expression_eval": Rubric(
        "rubric.expression_eval.v1", "3.2", "expression_eval", "concept_rubric",
        (
            ("操作数入栈", ("操作数", "入栈", "push")),
            ("运算符弹两个", ("运算符", "弹出", "两个")),
            ("先右后左", ("右", "左", "顺序")),
            ("结果回栈", ("结果", "回栈", "push")),
        ),
        3, "后缀表达式求值的栈顺序；具体数值仍由确定性规则复算。",
    ),
    "critical_path": Rubric(
        "rubric.critical_path.v1", "6.6", "critical_path", "concept_rubric",
        (
            ("ve 正向", ("ve", "最早", "正向")),
            ("vl 逆向", ("vl", "最迟", "逆向")),
            ("关键活动", ("关键活动", "关键路径", "时差")),
            ("总工期", ("工期", "汇点", "最大值")),
        ),
        3, "AOE 关键路径的 ve/vl 口径；具体数值由确定性规则复算。",
    ),
    "programming_bfs": Rubric(
        "rubric.programming_bfs.v1", "6.3", "bfs", "programming_static",
        (
            ("队列", ("queue", "队列", "deque")),
            ("访问标记", ("visited", "标记", "set")),
            ("循环", ("while", "for", "循环")),
            ("入队时标记", ("入队", "标记", "enqueue")),
        ),
        3, "BFS 代码静态要点；不执行代码，运行正确性人工复验。",
    ),
    "programming_avl": Rubric(
        "rubric.programming_avl.v1", "7.3", "avl_rotate", "programming_static",
        (
            ("高度", ("height", "高度")),
            ("平衡因子", ("balance", "平衡因子")),
            ("旋转函数", ("rotate", "旋转")),
            ("更新高度", ("update", "更新", "height")),
        ),
        3, "AVL 代码静态要点；不执行代码，运行正确性人工复验。",
    ),
}


_RUBRIC_BY_ID = {rubric.rubric_id: rubric for rubric in RUBRICS.values()}


def modes_for(section_code: str, method: str = "") -> list[str]:
    result = ["single_choice"]
    for rubric in RUBRICS.values():
        if rubric.section_code != section_code:
            continue
        if method and rubric.method != method:
            continue
        if rubric.mode not in result:
            result.append(rubric.mode)
    return result


def rubric_for(section_code: str, method: str = "") -> Rubric | None:
    for rubric in RUBRICS.values():
        if rubric.section_code == section_code and (not method or rubric.method == method):
            return rubric
    return None


def _matches(response: str, keywords: tuple[str, ...]) -> bool:
    text = response.casefold()
    return any(keyword.casefold() in text for keyword in keywords)


def evaluate(mode: str, response: str, *, rubric_id: str | None = None,
             correct_answer: str | None = None) -> dict:
    """返回机器预检结果；任何 ``requires_manual_review=True`` 都不能当最终通过。"""
    method = METHODS.get(mode)
    if method is None:
        raise ValueError(f"未登记的评价方式：{mode}")
    text = (response or "").strip()
    base = {
        "mode": mode,
        "executor": method.executor,
        "executor_version": method.executor_version,
        "auto_judgement": method.auto_judgement,
        "requires_manual_review": method.requires_manual_review,
        "boundaries": list(method.boundaries),
    }
    if mode == "single_choice":
        if not text:
            return {**base, "status": "fail", "score": 0, "matched": [], "missing": [], "detail": "答案为空"}
        if correct_answer is None:
            raise ValueError("单选评价必须提供 correct_answer")
        return {**base, "status": "pass" if text == correct_answer else "fail",
                "score": 1 if text == correct_answer else 0,
                "matched": [], "missing": [], "detail": f"选择 {text}"}
    if mode == "manual_review":
        return {**base, "status": "pending", "score": None, "matched": [], "missing": [],
                "detail": "等待人工审阅"}
    rubric = _RUBRIC_BY_ID.get(rubric_id or "")
    if rubric is None and rubric_id:
        raise ValueError(f"未登记的评分量表：{rubric_id}")
    if rubric is None:
        return {**base, "status": "pending", "score": None, "matched": [], "missing": [],
                "detail": "未指定量表，转人工审阅"}
    if not text:
        return {**base, "status": "fail", "score": 0, "matched": [],
                "missing": [claim for claim, _ in rubric.claims], "detail": "回答为空"}
    matched = [claim for claim, keywords in rubric.claims if _matches(text, keywords)]
    missing = [claim for claim, _ in rubric.claims if claim not in matched]
    score = len(matched) / len(rubric.claims)
    status = "pass" if len(matched) >= rubric.min_matched else "needs_review" if matched else "fail"
    detail = f"命中 {len(matched)}/{len(rubric.claims)} 个论点；量表 {rubric.rubric_id}"
    if mode == "programming_static" and missing:
        status = "static_fail"
    return {
        **base,
        "status": status,
        "score": round(score, 3),
        "matched": matched,
        "missing": missing,
        "detail": detail,
        "rubric_id": rubric.rubric_id,
        "rubric_note": rubric.note,
    }
