"""两项证据独立验证的通用规则。

快排保留「完整推演 / 相等元素停位」两个专门形式；BFS 保留
「队列状态 / 完整访问顺序」。其他知识点按方法族从现有变式的
`source.instance` 元数据中识别两种不同问题形状；生成器只有单一
形式时显式回退为两个结构不同的变式，并记录回退原因。
"""
from __future__ import annotations

from app.services.learning_quick_partition_checks import FORMS as QUICK_FORMS
from app.services.learning_quick_partition_checks import review_after_miss as quick_review_after_miss

QUICK_METHOD = "quick_partition"

# 方法族 → 两项证据的显示名。第二项是否真正换问题形状由 form_key 决定。
FAMILY_LABELS = {
    "process": ("完整推演", "关键结果迁移"),
    "operation": ("操作结果", "状态变化迁移"),
    "concept": ("结论判断", "结论迁移"),
    "pattern": ("规则推导", "规则迁移"),
}

PROCESS_METHODS = {
    "bfs", "dfs", "floyd", "floyd_each", "prim", "critical_path", "heap_sort",
    "shell_sort", "binary_insert", "merge_sort_full", "radix_sort_full",
    "multiway_merge", "replacement_selection", "loser_tree", "quick_partition",
    "preorder", "inorder", "postorder", "levelorder", "preorder_iterative",
    "inorder_iterative", "postorder_iterative",
}
OPERATION_METHODS = {
    "doubly_insert", "doubly_delete", "doubly_links", "sparse_triple",
    "sparse_cross", "hash_chain", "hash_quadratic", "hash_double",
    "hash_rehash", "threaded_inorder", "avl_rotate",
}
CONCEPT_METHODS = {"binary_number", "traversal_space", "huffman_optimality", "btree_order", "bplus_order"}
PATTERN_METHODS = {
    "bracket_match", "expression_eval", "number_base_out", "number_base_in",
    "huffman_code", "huffman_decode",
}

SECTION_FAMILY = {
    "section.1.1": "concept", "section.1.2": "concept", "section.1.3": "concept",
    "section.1.4": "concept", "section.1.5": "concept",
    "section.2.1": "operation", "section.2.2": "operation", "section.2.3": "operation",
    "section.2.4": "operation", "section.2.5": "operation", "section.2.6": "operation",
    "section.2.7": "concept", "section.2.8": "process",
    "section.3.1": "operation", "section.3.2": "pattern", "section.3.4": "concept",
    "section.3.5": "process",
    "section.4.1": "pattern", "section.4.2": "operation", "section.4.3": "pattern",
    "section.5.1": "concept", "section.5.2": "pattern", "section.5.3": "process",
    "section.5.4": "operation", "section.5.5": "process", "section.5.7": "operation",
    "section.6.1": "process", "section.6.2": "process", "section.6.3": "process",
    "section.6.4": "process", "section.6.5": "process", "section.6.6": "process",
    "section.7.1": "process", "section.7.2": "process", "section.7.3": "operation",
    "section.7.4": "operation", "section.7.5": "concept",
    "section.8.1": "concept", "section.8.2": "process", "section.8.3": "process",
    "section.8.4": "process", "section.8.5": "process", "section.8.6": "process",
    "section.8.7": "process", "section.8.8": "process",
    "queue.circular_counter": "operation", "search.binary_exit": "process",
    "tree.huffman_wpl": "pattern",
}


def evidence_family(capability_id: str, method: str = "") -> str:
    if method in PROCESS_METHODS:
        return "process"
    if method in OPERATION_METHODS:
        return "operation"
    if method in CONCEPT_METHODS:
        return "concept"
    if method in PATTERN_METHODS:
        return "pattern"
    return SECTION_FAMILY.get(capability_id, "process")


def forms_for(capability_id: str, method: str = "") -> list[tuple[str, str]]:
    """返回两项证据的默认形式与展示名；具体形式键由 plan_forms 计算。"""
    if method == QUICK_METHOD:
        return list(QUICK_FORMS.items())
    if method == "bfs":
        return [("queue_state", "队列状态"), ("visit_order", "完整访问顺序")]
    labels = FAMILY_LABELS[evidence_family(capability_id, method)]
    return [("primary", labels[0]), ("secondary", labels[1])]


def form_key(instance, family: str) -> str | None:
    """从生成器已有元数据识别问题形状；没有可用元数据时返回 None。"""
    data = ((instance.source or {}).get("instance") or {})
    if family == "process":
        names = ("ask", "mode", "kind", "form", "operation", "method")
    elif family == "operation":
        names = ("operation", "ask", "kind", "form")
    elif family == "concept":
        names = ("ask", "kind", "form")
    else:
        names = ("ask", "mode", "kind", "form")
    for name in names:
        value = data.get(name)
        if isinstance(value, (str, int, bool)) and str(value):
            return f"{name}:{value}"
    return None


def plan_forms(instances, capability_id: str, method: str = "") -> tuple[list[dict], list[tuple[str, str]], str]:
    """为一批变式安排两项证据，返回形式、每个实例的形式与回退原因。"""
    if method in (QUICK_METHOD, "bfs"):
        forms = forms_for(capability_id, method)
        assignments = [forms[index % len(forms)] for index in range(len(instances))]
        return ([{"form": form, "label": label, "slot": index}
                 for index, (form, label) in enumerate(forms)], assignments, "")
    family = evidence_family(capability_id, method)
    labels = FAMILY_LABELS[family]
    keys = [form_key(instance, family) for instance in instances]
    distinct = []
    for key in keys:
        if key and key not in distinct:
            distinct.append(key)
    if len(distinct) >= 2:
        # 让“完整推演/完整序列”优先落在证据一，局部状态或迁移落在证据二；
        # 生成器顺序不稳定时不因抽到局部形式而把两类证据的展示名对调。
        def form_rank(key: str) -> tuple[int, str]:
            value = key.lower()
            full = any(token in value for token in
                       ("full", "sequence", "first_final", "all_rounds", "edges_total"))
            return (0 if full else 1, value)

        distinct.sort(key=form_rank)
        selected = distinct[:2]
        forms = [{"form": key, "label": labels[index], "slot": index}
                 for index, key in enumerate(selected)]
        assignments = []
        for index, key in enumerate(keys):
            if key == selected[0]:
                assignments.append((selected[0], labels[0]))
            elif key == selected[1]:
                assignments.append((selected[1], labels[1]))
            else:
                # 生成器可能出现第三种形状；两项证据只保留已选的两个槽位，
                # 未选形状按顺序归入槽位，避免 evidence_form 与 forms 不一致。
                slot = index % len(selected)
                assignments.append((selected[slot], labels[slot]))
        return forms, assignments, ""
    if len(instances) < 2:
        return [], [], "insufficient_variants"
    forms = [{"form": "primary", "label": labels[0], "slot": 0},
             {"form": "secondary", "label": labels[1], "slot": 1}]
    assignments = [("primary" if index % 2 == 0 else "secondary", labels[index % 2])
                   for index in range(len(instances))]
    return forms, assignments, "single_form_generator"


def evidence_of(content: dict | None) -> dict | None:
    return (content or {}).get("verification_evidence")


def check_forms(planning: dict | None) -> list[dict]:
    value = (planning or {}).get("verification_checks") or {}
    return list(value.get("forms") or [])


def _generic_practice(content: dict, correct: str, chosen: str, question: str) -> dict | None:
    options = content.get("question_options") or {}
    choices = [correct]
    if chosen and chosen != correct:
        choices.append(chosen)
    elif isinstance(options, dict):
        other = next((value for value in options.values() if value != correct), None)
        if other:
            choices.append(other)
    if len(choices) < 2:
        choices.append("以上都不对")
    return {
        "question": question,
        "options": choices[:2],
        "correct": correct,
        "explanation": content.get("question_explanation") or "",
    }


def review_after_miss(content: dict, answer: str | None) -> dict:
    """返回首个不一致项和可做的一步自测；快排沿用已有的补练小题。"""
    if content.get("quick_partition_verification"):
        return quick_review_after_miss(content, answer)
    fields = content.get("answer_fields") or []
    expected = content.get("question_answer") or ""
    if fields:
        wanted = expected.split(",")
        chosen = (answer or "").split(",")
        for index, label in enumerate(fields):
            actual = chosen[index] if index < len(chosen) else ""
            target = wanted[index] if index < len(wanted) else ""
            if actual != target:
                return {
                    "missing": label,
                    "chosen": actual,
                    "expected": target,
                    "practice": _generic_practice(content, target, actual,
                                                  f"本题「{label}」的正确值是哪一项？"),
                }
    evidence = evidence_of(content) or {}
    options = content.get("question_options") or {}
    chosen = options.get(answer or "", answer or "") if isinstance(options, dict) else (answer or "")
    wanted = options.get(expected, expected) if isinstance(options, dict) else expected
    return {
        "missing": evidence.get("label") or "本题",
        "chosen": chosen,
        "expected": wanted,
        "practice": _generic_practice(content, str(wanted), str(chosen), "本题的正确结论是哪一项？"),
    }
