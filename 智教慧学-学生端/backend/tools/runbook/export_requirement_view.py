# -*- coding: utf-8 -*-
"""导出 P6/A601 课程需求与先修视图。

只读 p6b5 覆盖清单和仓库静态定义，不连接数据库、不调用模型、不写业务表。
为 47 个小节和 45 个方法/细目标逐项给出：
必修/只读、先修、适用条件、来源、责任人、审校状态和维度状态。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
DEFAULT_OUTPUT = REPO_ROOT / "docs/engineering/coverage/requirement-view-2026-11-21.json"
OWNER = "实施 AI Agent"
REVIEW_STATUS = "manual_review"

SECTION_PREREQS: dict[str, list[str]] = {
    "1.1": [],
    "1.2": ["1.1"],
    "1.3": ["1.1"],
    "1.4": ["1.2"],
    "1.5": ["1.2", "1.4"],
    "2.1": ["1.1"],
    "2.2": ["2.1"],
    "2.3": ["2.1", "2.2"],
    "2.4": ["2.3"],
    "2.5": ["2.3"],
    "2.6": ["2.1", "2.2"],
    "2.7": ["2.2", "2.3"],
    "2.8": ["2.2", "2.3"],
    "3.1": ["2.1", "2.2"],
    "3.2": ["3.1"],
    "3.3": ["2.1", "2.2"],
    "3.4": ["3.1", "3.3"],
    "3.5": ["3.1", "3.3"],
    "4.1": ["1.1"],
    "4.2": ["1.1", "1.4"],
    "4.3": ["4.1"],
    "5.1": ["1.1", "2.3"],
    "5.2": ["5.1"],
    "5.3": ["5.2"],
    "5.4": ["5.3"],
    "5.5": ["5.2", "5.3"],
    "5.6": ["5.2", "5.3"],
    "5.7": ["5.1", "2.2"],
    "6.1": ["5.1", "2.3"],
    "6.2": ["6.1", "4.2"],
    "6.3": ["6.2", "3.1", "3.3"],
    "6.4": ["6.3"],
    "6.5": ["6.3", "6.4"],
    "6.6": ["6.2", "6.3"],
    "7.1": ["1.4", "2.7"],
    "7.2": ["7.1", "2.2"],
    "7.3": ["5.2", "5.3", "7.1"],
    "7.4": ["7.1", "4.2"],
    "7.5": ["7.1", "7.2", "7.3", "7.4"],
    "8.1": ["1.4", "2.2"],
    "8.2": ["8.1", "2.2"],
    "8.3": ["8.1", "2.2"],
    "8.4": ["8.1", "2.2", "5.2"],
    "8.5": ["8.1", "2.8"],
    "8.6": ["8.1", "3.3"],
    "8.7": ["8.5", "8.6"],
    "8.8": ["8.1", "8.2", "8.3", "8.4", "8.5", "8.6", "8.7"],
}

SECTION_CONDITIONS: dict[str, str] = {
    "3.5": "规则使用无向图 BFS/DFS，教学上应先具备 6.1～6.3 的图概念；当前课程顺序在此处存在先修倒置风险。",
    "5.6": "编码/解码要求前缀码；最优性为事实卡核验，形式证明仍需人工审阅。",
    "8.7": "外部排序口径为初始段数、归并趟数、置换—选择和败者树；具体内存/路数由题面给出。",
}

DEFAULT_METHOD_CONDITION = "在冻结小节和对应规则题面约定内；先修见 prerequisites。"

METHOD_PREREQS: dict[str, list[str]] = {
    "traversal_space": ["1.4", "5.3", "6.3"],
    "sparse_triple": ["4.1", "4.2"],
    "sparse_cross": ["4.1", "4.2"],
    "threaded_inorder": ["5.3", "5.4"],
    "postorder_iterative": ["3.1", "5.3"],
    "huffman_code": ["5.2", "5.3"],
    "huffman_decode": ["5.2", "5.3"],
    "huffman_optimality": ["5.2", "5.3"],
    "critical_path": ["6.3", "6.6"],
    "avl_rotate": ["5.2", "7.3"],
    "btree_order": ["5.2", "7.3"],
    "bplus_order": ["5.2", "7.3"],
    "hash_chain": ["4.2", "7.4"],
    "hash_quadratic": ["4.2", "7.4"],
    "hash_double": ["4.2", "7.4"],
    "hash_rehash": ["4.2", "7.4"],
    "heap_sort": ["5.2", "8.4"],
    "merge_sort_full": ["2.8", "8.5"],
    "multiway_merge": ["2.8", "8.5"],
    "radix_sort_full": ["3.3", "8.6"],
    "replacement_selection": ["8.5", "8.6", "8.7"],
    "loser_tree": ["8.5", "8.7"],
    "forest": ["5.1", "5.3"],
    "unweighted_shortest_path": ["6.3", "6.5"],
}

METHOD_CONDITIONS: dict[str, str] = {
    "heap_sort": "序列元素互异；建堆从最后一个非叶结点向下调整；第一趟取堆顶后调整剩余堆。",
    "expression_eval": "后缀表达式，操作数为个位整数，运算符 +、-、*，结果非负。",
    "number_base_out": "十进制非负整数转二/八/十六进制；十六进制字母大写。",
    "number_base_in": "二/八/十六进制非负整数转十进制。",
    "hash_chain": "表长 7/11/13，H(key)=key mod m，新结点头插。",
    "hash_quadratic": "表长为素数，H_i(key)=(H(key)+i²) mod m，i=0,1,2,...。",
    "hash_double": "H1(key)=key mod m，H2(key)=1+key mod (m-1)，H_i=(H1+i·H2) mod m。",
    "hash_rehash": "装填因子阈值 0.7；新表长取大于 2m 的最小素数；按原顺序线性探测重插。",
    "inorder_iterative": "显式栈；左子树优先，弹出访问后转向右子树；核验第 k 次访问后的栈。",
    "preorder_iterative": "显式栈；访问后先压右孩子、再压左孩子；核验第 k 次访问后的栈。",
    "postorder_iterative": "显式栈；左右根顺序，右子树访问完后再弹出根；核验第 k 次访问后的栈。",
    "threaded_inorder": "中序线索化；空左指针指向前驱、空右指针指向后继。",
    "huffman_code": "哈夫曼树左 0 右 1；从根到叶子读编码。",
    "huffman_decode": "哈夫曼前缀码；从编码串开头逐位匹配完整码字。",
    "huffman_optimality": "事实卡核验最小 WPL、非唯一性和前缀码；形式证明不在自动通过范围。",
    "merge_sort_full": "自底向上二路归并；第 1 趟长度 1，第 2 趟长度 2，依此类推。",
    "radix_sort_full": "低位优先、稳定分配—收集；三位十进制数，核验第 2/3 趟。",
    "sparse_triple": "三元组按行优先排序；转置后行列互换再按行优先排序。",
    "sparse_cross": "每个非零元同时属于第 i 行链和第 j 列链。",
    "traversal_space": "只计辅助空间，不计输入结构；递归栈按最大深度，BFS/DFS 按 visited 和队列/栈。",
    "critical_path": "AOE 单源单汇、边权非负；源点 ve=0，汇点 vl=工程总工期。",
    "avl_rotate": "插入三个关键字触发最低失衡；按 LL/RR/LR/RL 判定旋转。",
    "btree_order": "m≥3；区分根/非根的关键字数和孩子数范围。",
    "bplus_order": "事实卡核验 B+ 树叶子/索引结构；具体实现细节仍需教师确认。",
    "multiway_merge": "各有序表非空；每轮取各表当前最小元素。",
    "replacement_selection": "随机输入；平均初始段长约为内存容量的 2 倍。",
    "loser_tree": "k 为 2 的幂；更新沿冠军路径，比较次数为 log2 k。",
    "dfs": "课程只要求阅读/理解，不进入独立验证。",
    "dijkstra": "课程只要求阅读/理解，不进入独立验证。",
}

METHOD_NOTES: dict[str, str] = {
    "dfs": "verify=not_applicable；可讲解/阅读，不能记作独立验证通过。",
    "dijkstra": "verify=not_applicable；可讲解/阅读，不能记作独立验证通过。",
    "huffman_optimality": "自动规则只核验最优性事实；证明题需人工量表审阅。",
    "bplus_order": "自动规则只核验结构事实；B+ 树具体操作仍需教师审阅。",
    "replacement_selection": "只核验平均段长口径；真实置换—选择过程仍需步骤工具或人工演示。",
    "loser_tree": "只核验更新比较次数；树结构和完整更新过程仍需步骤工具或人工演示。",
    "threaded_inorder": "只核验中序后继；完整线索化过程仍需步骤工具或人工演示。",
    "sparse_cross": "只核验行/列链归属；完整十字链表插入/删除仍需步骤工具或人工演示。",
}


def build(coverage_path: Path) -> dict:
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    items = coverage["items"]
    if len(items) != 47:
        raise ValueError(f"覆盖清单应有 47 小节，实际 {len(items)}")
    sections = []
    methods = []
    for item in items:
        code = item["section_code"]
        if code not in SECTION_PREREQS:
            raise ValueError(f"缺少小节先修定义：{code}")
        sections.append({
            "knowledge_id": item["knowledge_id"],
            "section_code": code,
            "title": item["section_title"],
            "graph_uid": item["graph_uid"],
            "scope": "required",
            "prerequisites": SECTION_PREREQS[code],
            "conditions": SECTION_CONDITIONS.get(code, DEFAULT_METHOD_CONDITION),
            "sources": [
                f"corpus/数据结构教材.md#{code}",
                "backend/app/services/learning_capabilities.py",
                "backend/app/services/learning_section_rules.py",
            ],
            "owner": OWNER,
            "review_status": REVIEW_STATUS,
            "dimensions": {
                name: value["status"] for name, value in item["dimension_status"].items()
            },
        })
        for method in item["method_items"]:
            name = method["method"]
            prereqs = [code] + [value for value in METHOD_PREREQS.get(name, []) if value != code]
            methods.append({
                "knowledge_id": method["knowledge_id"],
                "section_code": code,
                "method": name,
                "kind": method["kind"],
                "label": method["label"],
                "capability_id": method["capability_id"],
                "rule_id": method["rule_id"],
                "scope": "required_read_only" if method["reading_only"] else "required",
                "prerequisites": list(dict.fromkeys(prereqs)),
                "conditions": METHOD_CONDITIONS.get(name, DEFAULT_METHOD_CONDITION),
                "sources": [
                    f"corpus/数据结构教材.md#{code}",
                    "backend/app/services/learning_section_rules.py",
                    "backend/tests/test_learning_method_rules.py",
                    "backend/tests/test_learning_goal_phase_a.py",
                ],
                "owner": OWNER,
                "review_status": REVIEW_STATUS,
                "verification": {
                    "status": method["verify_status"],
                    "rule_id": method["rule_id"],
                    "reading_only": method["reading_only"],
                    "reason": method["verify_reason"],
                },
                "note": METHOD_NOTES.get(name, ""),
            })
    if len(methods) != 47:
        raise ValueError(f"覆盖清单应有 47 方法/细目标行，实际 {len(methods)}")
    less_than_three = coverage["summary"]["sections_with_less_than_3_live_questions"]
    without_question = coverage["summary"]["sections_without_live_question"]
    return {
        "schema_version": "requirement-view/1.0.0",
        "coverage_version": coverage["coverage_version"],
        "generated_from": coverage_path.relative_to(REPO_ROOT).as_posix(),
        "scope": {
            "course": "数据结构",
            "sections": 47,
            "methods": 45,
            "focus_items": 2,
            "method_rows": 47,
            "required": 47,
            "required_read_only": 2,
        },
        "owner": OWNER,
        "review_status": REVIEW_STATUS,
        "risks": [
            "3.5 规则使用无向图 BFS/DFS，但课程顺序在 6.1～6.3 之前；先修倒置需教师确认或调整顺序。",
            ("5.7 已由 A603 审核题库补 4 道可见题；教师审校 pending。" if not without_question
             else f"{', '.join(without_question)} 目前没有可见题，practice=missing。"),
            (f"{len(less_than_three)} 个小节可见题少于 3 道：{', '.join(less_than_three)}；方法级题源和未见题仍未补齐。"
             if less_than_three else "47 小节均有至少 3 道可见题；方法级题源和教师审校仍未完成。"),
            "tutor/verify/review 仍为 manual_review/partial；本视图不能替代教师签核。",
            "5.6 最优性、B+ 树、置换—选择、败者树等事实卡/边界规则仍需人工演示或审阅。",
        ],
        "sections": sections,
        "methods": methods,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", type=Path, default=DEFAULT_COVERAGE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    data = build(args.coverage)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已导出 {len(data['sections'])} 小节、{len(data['methods'])} 方法/细目标的先修视图 -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
