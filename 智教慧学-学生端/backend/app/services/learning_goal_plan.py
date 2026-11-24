"""把目标会话收敛为可核对的安排依据；原话按轮次处理。"""
from __future__ import annotations

import re

from app.schemas.learning_goal import (
    GoalActionOption, GoalClause, GoalMethodOption, GoalPlan, GoalRecall, GoalScope, GoalScopeOption, GoalSummary,
)
from app.services.learning_capabilities import capability_for_section
from app.services.learning_goal_focus import (
    FOCUSED_TARGETS, METHOD_NAMES, READING_ONLY_METHODS, doubly_method, focus_gap_message, known_focus_gaps,
)
from app.services.learning_goal_scope import (
    CHAPTER_MARKERS, CHAPTER_NUMBER, COURSE_MARKERS, INVALID_RANGE, _chapter_rows,
    _missing_section_scope, _options, _section_by_code, _section_codes, _sequence_clauses,
    classify_goal_scope_with_recall, target_request,
)
from app.services.learning_target_service import direct_sections, explicit_section_titles, match_target
from app.services.learning_verification_rules import has_verification_rule, method_rule_id

METHODS = {
    "bfs": re.compile(r"(?<![a-z0-9])BFS(?![a-z0-9])|广度优先(?:搜索|遍历)?", re.I),
    "dfs": re.compile(r"(?<![a-z0-9])DFS(?![a-z0-9])|深度优先(?:搜索|遍历)?", re.I),
    "floyd": re.compile(r"Floyd|弗洛伊德", re.I),
    "floyd_each": re.compile(
        r"(?:Floyd|弗洛伊德).{0,30}(?:每轮|每一轮|逐轮|各轮|每个中间|每一趟)"
        r"|(?:每轮|每一轮|逐轮|各轮|每个中间|每一趟).{0,30}(?:Floyd|弗洛伊德)", re.I),
    "dijkstra": re.compile(r"Dijkstra|迪杰斯特拉", re.I),
    "preorder": re.compile(r"(?:先序|前序)(?:的)?遍历"),
    "inorder": re.compile(r"中序(?:的)?遍历"),
    "postorder": re.compile(r"后序(?:的)?遍历"),
    "levelorder": re.compile(r"层次(?:的)?遍历|层序(?:的)?遍历|按层遍历"),
    "bracket_match": re.compile(r"括号(?:的)?匹配|括号(?:是否)?配对"),
    "binary_number": re.compile(
        r"(?:二叉树|[结节]点|父亲|双亲|孩子).{0,20}编号|编号.{0,15}(?:[结节]点|二叉树)"),
    "quick_partition": re.compile(r"快速排序|快排"),
    "prim": re.compile(r"(?<![a-z0-9])Prim(?![a-z0-9])|普里姆", re.I),
    "shell_sort": re.compile(r"希尔排序"),
    "binary_insert": re.compile(r"折半插入排序"),
    "heap_sort": re.compile(r"堆排序"),
    "expression_eval": re.compile(
        r"(?:后缀|逆波兰)(?:表达式)?(?:的)?(?:求值|计算)|表达式求值"),
    "number_base_out": re.compile(
        r"数制转换|进制转换|十进制.{0,12}(?:转|转换|化为|变成).{0,6}(?:二进制|八进制|十六进制)"
        r"|十进制.{0,12}(?:二进制|八进制|十六进制)"),
    "number_base_in": re.compile(
        r"(?:二进制|八进制|十六进制).{0,12}(?:转|转换|化为|变成).{0,6}十进制"
        r"|(?:二进制|八进制|十六进制)数.{0,12}十进制"),
    "hash_chain": re.compile(r"链地址法|拉链法|链式散列"),
    "hash_quadratic": re.compile(r"二次探测|平方探测"),
    "hash_double": re.compile(r"双重散列|双散列"),
    "hash_rehash": re.compile(r"再散列|重新散列"),
    "inorder_iterative": re.compile(
        r"(?:非递归|迭代).{0,8}(?:中序|中根)|(?:中序|中根).{0,8}(?:非递归|迭代)"),
    "preorder_iterative": re.compile(
        r"(?:非递归|迭代).{0,8}(?:先序|前序|先根)|(?:先序|前序|先根).{0,8}(?:非递归|迭代)"),
    "huffman_decode": re.compile(
        r"哈夫曼.{0,8}(?:解码|译码)|(?:解码|译码).{0,8}哈夫曼|前缀(?:码|编码).{0,8}(?:解码|译码)"),
    "merge_sort_full": re.compile(
        r"(?:完整|全部|多趟|各趟).{0,8}归并|归并排序.{0,8}(?:每一趟|各趟|完整|多趟|二路|两路)"),
    "radix_sort_full": re.compile(
        r"基数排序.{0,10}(?:完整|全部|多趟|各趟|第二趟|第三趟)|(?:完整|多趟).{0,6}基数排序"),
    "traversal_space": re.compile(
        r"(?:遍历|广度优先|深度优先|(?<![a-z0-9])(?:BFS|DFS)(?![a-z0-9])).{0,12}(?:辅助)?空间复杂度"
        r"|(?:辅助)?空间复杂度.{0,12}(?:遍历|广度优先|深度优先|(?<![a-z0-9])(?:BFS|DFS)(?![a-z0-9]))",
        re.I),
    "sparse_triple": re.compile(r"三元组|稀疏矩阵.{0,8}(?:存储|表示|转置)"),
    "sparse_cross": re.compile(r"十字链表"),
    "threaded_inorder": re.compile(r"(?:中序|中根).{0,8}线索|线索.{0,8}(?:中序|中根)"),
    "postorder_iterative": re.compile(
        r"(?:非递归|迭代).{0,8}(?:后序|后根)|(?:后序|后根).{0,8}(?:非递归|迭代)"),
    "huffman_optimality": re.compile(r"哈夫曼.{0,10}(?:最优|最小\s*WPL|WPL\s*最小)|最优.{0,6}哈夫曼"),
    "critical_path": re.compile(r"关键路径|AOE|AOV.{0,6}关键"),
    "avl_rotate": re.compile(r"AVL|平衡二叉树.{0,8}(?:旋转|失衡|调整)", re.I),
    "btree_order": re.compile(r"(?<![A-Za-z])B\s*树|B-树"),
    "bplus_order": re.compile(r"B\+|B＋"),
    "multiway_merge": re.compile(r"多路归并|[kK]\s*路归并|外部排序.{0,8}归并"),
    "replacement_selection": re.compile(r"置换.{0,2}选择"),
    "loser_tree": re.compile(r"败者树"),
    "huffman_code": re.compile(
        r"(?:哈夫曼编码|前缀(?:码|编码)).{0,12}(?:怎么|如何|生成|写|求|验证|编码)"
        r"|(?:生成|写|求|验证|练|推).{0,12}(?:哈夫曼编码|前缀(?:码|编码))"),
}
METHOD_SECTION = {**dict.fromkeys(("bfs", "dfs"), "6.3"),
                  **dict.fromkeys(("floyd", "floyd_each", "dijkstra"), "6.5"),
                  **dict.fromkeys(("preorder", "inorder", "postorder", "levelorder"), "5.3"),
                  "stack": "3.1",
                  **dict.fromkeys(("bracket_match",), "3.2"),
                  **dict.fromkeys(("topological", "critical_path"), "6.6"),
                  **dict.fromkeys(("binary_number",), "5.2"),
                  **dict.fromkeys(("quick_partition",), "8.3"),
                  **dict.fromkeys(("prim",), "6.4"),
                  **dict.fromkeys(("shell_sort", "binary_insert"), "8.2"),
                  **dict.fromkeys(("heap_sort",), "8.4"),
                  **dict.fromkeys(("expression_eval", "number_base_out", "number_base_in"), "3.2"),
                  **dict.fromkeys(("hash_chain", "hash_quadratic", "hash_double", "hash_rehash"), "7.4"),
                  **dict.fromkeys(("inorder_iterative", "preorder_iterative"), "5.3"),
                  **dict.fromkeys(("huffman_decode",), "5.6"),
                  **dict.fromkeys(("merge_sort_full",), "8.5"),
                  **dict.fromkeys(("radix_sort_full",), "8.6"),
                  **dict.fromkeys(("traversal_space",), "1.5"),
                  **dict.fromkeys(("sparse_triple", "sparse_cross"), "4.2"),
                  **dict.fromkeys(("threaded_inorder", "postorder_iterative"), "5.3"),
                  **dict.fromkeys(("huffman_optimality",), "5.6"),
                  **dict.fromkeys(("critical_path",), "6.6"),
                  **dict.fromkeys(("avl_rotate", "btree_order", "bplus_order"), "7.3"),
                  **dict.fromkeys(("multiway_merge",), "8.5"),
                  **dict.fromkeys(("replacement_selection", "loser_tree"), "8.7"),
                  **dict.fromkeys(("huffman_code",), "5.6"),
                  **dict.fromkeys(("doubly_insert", "doubly_delete", "doubly_links"), "2.4")}
TIME = re.compile(
    r"(?:(?:控制在|安排|限时|不超过|不能超过|不多于|不低于|不少于|至少|最多|仅有|只有|"
    r"只用|用时|还剩|大约|大概|改成|改为|有|用)\s*)*"
    r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)\s*(?:分钟|个?小时)"
    r"\s*(?:之内|以内|以上|以下|左右|内)?"
)
TIME_REVISION = re.compile(r"改成|改为|缩到|缩成|只有|仅有|最多|还剩|不超过|现在|今晚")
TIME_FILLER = re.compile(r"(?:这次|本次|今天|今晚|现在|暂时|我|可用|时间|时长|改成|改为|缩到|缩成|控制在|"
                         r"想|最好|希望|就好|即可|复习完|完成|[:：\s])*")
ACTION = re.compile(r"手推|推演|实现|编程|编写|复习|练习|练|学习|理解|计算|算")
CLAUSE_ACTION = re.compile(r"手推|推演|实现|编程|编写|复习|练习|练|学习|理解|计算|分析|比较|阅读|学|看|做|讲|算")
STEP_REVISION = re.compile(r"第\s*(\d{1,3})\s*步\s*(改(?:成|为)|补充)\s*(.+)")
WORKFLOW = re.compile(
    r"(?:请)?(?:让我|给我|我想)?(?:独立)?(?:做|答|练|出)"
    r"(?:[一二两三四五六七八九十\d]+\s*道)?(?:不同的?|没做过的?|未见的?)?(?:新题|验证题|独立验证题|题|练习)"
)
NEG = re.compile(r"不(?:要|学|看|做|练|复习|用|包括|包含|涉及)(?!\s*跳过)|排除|(?<!别)(?<!不)(?<!不要)跳过|去掉")
REINTRODUCE = re.compile(r"(?:重新|也|仍然|还是|保留)(?:要|学|练|复习|包含|加上)|(?:加回|恢复)")
HARD_DETAIL = re.compile(
    r"必须|不能|不得|一律|截止|明天|后天|每周|每天|降序|逆序|有向图|非连通|"
    r"邻接矩阵|从(?:顶点|节点|结点)|初始状态|(?:\d+|[一二两三四五六七八九十]+)道"
    r"|只(?:想|要)?(?:阅读|看|读)|(?:只|必须).*?(?:定义|概念)(?:$|即可)"
)
LEARNER_BACKGROUND = re.compile(
    r"(?:我(?:的)?|本人)?(?:对.{1,30}的)?(?:基础|底子|入门水平)(?:比较|很|有点|还|太)*"
    r"(?:不(?:太|怎么|够)?(?:好|牢|扎实)|一般|较?弱|差|薄弱|扎实|好|零基础)"
    r"|(?:我(?:是|属于|还)?|本人)?(?:零基础|新手|初学者|刚入门|刚开始学)"
)
LESSON_PREFERENCE = re.compile(
    r"(?:能不能|可以|请|最好|希望)?(?:先)?(?:给我|带我|帮我|用|拿)?"
    r"(?:讲|讲解|举|看|做|演示|画)(?:一下|个|一个|一遍)?(?:小)?(?:例题|例子|示例|图解|图)(?:再练习|再做题)?"
)
STANDARD_CHECK_REQUEST = re.compile(
    r"(?:然后|再|最后)?(?:请)?(?:让我|给我|我想)?(?:独立)?(?:做|答|练|出)"
    r"(?:两|二|2)\s*道(?:不同的?|没做过的?|未见的?)?(?:新题|验证题|独立验证题)"
)


def _refs(index, text: str) -> list[GoalScopeOption]:
    numbers = {int(value) for value in CHAPTER_NUMBER.findall(text)}
    chapters = [row for number, _, row in _chapter_rows(index) if number in numbers]
    sections, _ = _section_codes(index, text)
    if not sections and not chapters and not any(word in text for word in (*CHAPTER_MARKERS, *COURSE_MARKERS)):
        sections = explicit_section_titles(index, text)
    return [*_options(chapters, "chapter"), *_options(sections, "section")]


def scope_refs(scope: GoalScope) -> list[GoalScopeOption]:
    if scope.kind == "section" and scope.section_uid and scope.section_name:
        return [GoalScopeOption(kind="section", uid=scope.section_uid, name=scope.section_name)]
    if scope.kind == "chapter" and scope.chapter_uid and scope.chapter_name:
        return [GoalScopeOption(kind="chapter", uid=scope.chapter_uid, name=scope.chapter_name)]
    return scope.options


def _parts(text: str) -> list[str]:
    return [piece.strip() for piece in re.split(
        r"[，,。；;！？!？\n]+|(?:却|但)(?=不)|(?<=章)(?=(?:不(?:要|学|练|复习)|跳过)\s*第)", text,
    ) if piece.strip()]


def _doubly_scope(scope: GoalScope) -> bool:
    return scope.kind == "section" and (scope.section_name or "").startswith("2.4 ")


def historical_focus_gap(plan: GoalPlan) -> str:
    """旧确认版本不能把通用双链表序列题当成指针验证。"""
    text = "，".join(part for quote in plan.quotes for part in _parts(quote) if not NEG.search(part))
    if _doubly_scope(plan.scope) and not plan.method and doubly_method(text):
        return "该确认版本未绑定双链表指针验证；请补充确认后开始。"
    if plan.verification_gap is not None:
        return plan.verification_gap
    return focus_gap_message(known_focus_gaps(text, broad=plan.scope.kind not in ("section", "unknown")))


def _capability_node(index, capability, section_name: str):
    """找到能力在当前小节下的稳定节点；节点名必须直接挂在该小节。"""
    for name in capability.node_names:
        node = index.nodes_by_name.get(name)
        if node is None or not (node.get("uid") or "").strip():
            continue
        if any((row.get("name") or "").strip() == section_name for row in direct_sections(index, node)):
            return node
    return None


def _section_action_options(index, scope: GoalScope, evidence: str,
                            focus_text: str = "") -> tuple[list[GoalActionOption], str]:
    """为宽泛目标生成已审核安排；只展示现有规则能支持的目标/方法。"""
    section_name = (scope.section_name or "").strip()
    if not section_name:
        return [], ""
    capability = capability_for_section(section_name)
    if capability is None:
        return [], ""
    node = _capability_node(index, capability, section_name)
    if node is None:
        return [], ""
    node_name = str(node.get("name") or "").strip()
    code = section_name.split(" ", 1)[0]
    preferred = ""
    if scope.reason in ("action_required", "action_mismatch", "method_mismatch", "method_required"):
        for method in sorted(METHOD_SECTION):
            name = METHOD_NAMES.get(method, "")
            if METHOD_SECTION[method] != code or not name:
                continue
            if name in focus_text or METHODS[method].search(focus_text):
                if method_rule_id(capability.capability_id, method):
                    preferred = method
                break
    base_verify = has_verification_rule(capability.capability_id)
    options = [GoalActionOption(
        option_id=capability.capability_id,
        name=capability.action,
        action=capability.action,
        method="",
        node_uid=None,
        node_name=node_name,
        section_uid=scope.section_uid,
        section_name=section_name,
        can_verify=base_verify,
        recommended=not preferred,
        reason=("本节推荐目标；已审核并接入独立验证" if base_verify
                else "本节推荐目标；当前可安排阅读/练习"),
        evidence=evidence,
    )]
    for method in sorted(METHOD_SECTION):
        if METHOD_SECTION[method] != code:
            continue
        rule = method_rule_id(capability.capability_id, method)
        if not rule:
            continue
        name = METHOD_NAMES.get(method, method)
        options.append(GoalActionOption(
            option_id=f"{capability.capability_id}:{method}",
            name=name,
            action=name,
            method=method,
            node_uid=None,
            node_name=node_name,
            section_uid=scope.section_uid,
            section_name=section_name,
            can_verify=True,
            recommended=method == preferred,
            reason=("本节明确方法；已审核并接入独立验证" if method == preferred
                    else "本节可选方法；已审核并接入独立验证"),
            evidence=f"完成阅读及两道未受助的{name}题",
        ))
    if not options:
        return [], ""
    question = ("这一节有以下可审核安排，请选择本次目标；确认后才会生成任务。"
                if len(options) > 1 else
                "这一节当前可安排以下目标，请确认后生成任务。")
    return options, question


def _excluded_section_uids(index, excluded: dict[str, GoalScopeOption]) -> set[str]:
    from app.services.learning_chapter_service import sections_for_chapter
    result: set[str] = set()
    for ref in excluded.values():
        if ref.kind == "section":
            result.add(ref.uid)
        elif ref.kind == "chapter":
            chapter = index.nodes_by_uid.get(ref.uid) or index.nodes_by_name.get(ref.name)
            if chapter is not None:
                result.update(str(row.get("uid") or "") for row in sections_for_chapter(index, chapter))
    return {uid for uid in result if uid}


def _sequence_parts(text: str) -> list[str]:
    clauses = _sequence_clauses(text)
    if len(clauses) == 2 and WORKFLOW.fullmatch(clauses[1]):
        # “复习栈，再做两道新题”仍是一个知识目标；题量交给原来的条件校验。
        return []
    return clauses


def _plan_sequence(index, course_id: int, parts: list[str], summary: GoalSummary,
                   excluded_uids: set[str], capability_mode: str) -> tuple[GoalScope, list[GoalClause], str]:
    clauses = []
    for part in parts:
        action = CLAUSE_ACTION.search(part)
        action = action.group() if action else "学习"
        # 整句摘要和扩写不能替某一步选定内容。
        sub_summary = summary.model_copy(update={
            "object": "", "action": action, "search_terms": [],
            "constraints": [item for item in summary.constraints if item.quote in part],
        })
        draft = build_goal_plan(index, course_id, [part], sub_summary, _split_sequence=False,
                                capability_mode=capability_mode)
        eligible = [ref for ref in scope_refs(draft.scope) if ref.uid not in excluded_uids]
        scope = draft.scope
        if scope.status == "resolved" and any(ref.uid in excluded_uids for ref in scope_refs(scope)):
            scope = GoalScope(status="needs_clarification", kind="unknown", reason="sequence_excluded",
                              message="这一步与排除范围冲突，请核对。")
        if scope.status != "resolved":
            scope = scope.model_copy(update={"options": eligible})
        method_blockers = [draft.method_question] if draft.method_options else []
        clauses.append(GoalClause(quote=part, action=action, method=draft.method, scope=scope,
                                  verification_gap=draft.verification_gap or "", focus_capability=draft.focus_capability,
                                  blockers=[*draft.blockers, *method_blockers]))
    for number, clause in enumerate(clauses, 1):
        scope = clause.scope
        if scope.reason in INVALID_RANGE:
            return scope.model_copy(update={"message": f"第 {number} 步：{scope.message}"}), clauses, ""
    for number, clause in enumerate(clauses, 1):
        scope = clause.scope
        if scope.status != "resolved":
            return GoalScope(status="needs_clarification", kind="unknown", reason="sequence_ambiguous",
                             message=f"请补充第 {number} 步想学的内容或小节编号；其他步骤会保留。"), clauses, ""
        if clause.blockers:
            return GoalScope(status="unsupported", kind="unknown", reason="sequence_conflict",
                             message=f"第 {number} 步有条件需要核对。请单独修改这一步。"), clauses, ""
        if clause.verification_gap:
            return GoalScope(status="unsupported", kind="unknown", reason="sequence_gap",
                             message=f"第 {number} 步的独立验证暂未开放。"), clauses, clause.verification_gap
    kinds = {clause.scope.kind for clause in clauses}
    refs = [ref for clause in clauses for ref in scope_refs(clause.scope)]
    modern = capability_mode == "course" and kinds == {"section"}
    distinct = {(clause.scope.section_uid, clause.method, clause.focus_capability) for clause in clauses}
    if len(refs) > 50:
        return GoalScope(status="unsupported", kind="unknown", reason="sequence_too_long",
                         message="本次顺序目标最多安排 50 步，请拆成几次确认。"), clauses, ""
    if (len(kinds) != 1 or not kinds <= {"chapter", "section"}
            or (len(distinct) != len(clauses) if modern else len(refs) != len({ref.uid for ref in refs}))):
        return GoalScope(status="unsupported", kind="unknown", reason="sequence_mixed",
                         message="暂不能按原顺序执行章、节混排或同一小节的重复步骤。"), clauses, ""
    if any(clause.method for clause in clauses) and not modern:
        return GoalScope(status="unsupported", kind="unknown", reason="sequence_methods",
                         message="两步以上的目标已保留。逐步指定算法的路线暂未开放；如需现在开始，可分别提交。"), clauses, ""
    return GoalScope(
        status="resolved", kind="chapters" if kinds == {"chapter"} else "sections",
        options=refs, reason="sequence", message="已按原目标保留学习顺序。",
    ), clauses, ""


def build_goal_plan(index, course_id: int, texts: list[str], summary: GoalSummary,
                    *, _split_sequence: bool = True, capability_mode: str = "off") -> GoalPlan:
    scope_text = ""
    action = summary.action
    methods: set[str] = set()
    excluded_methods: set[str] = set()
    excluded: dict[str, GoalScopeOption] = {}
    unhandled_exclusions: list[str] = []
    details: list[str] = []
    preferences: list[str] = []
    focus_text = ""
    sequence_parts: list[str] = []
    for turn_index, text in enumerate(texts):
        positive = []
        current_methods: set[str] = set()
        for part in _parts(text):
            if LEARNER_BACKGROUND.fullmatch(part) or LESSON_PREFERENCE.fullmatch(part):
                preferences.append(part)
                continue
            if TIME.search(part):
                original_part = part
                part = TIME.sub("", part).strip()
                if TIME_FILLER.fullmatch(part):
                    if TIME_REVISION.search(original_part):
                        preferences = [item for item in preferences if not TIME.search(item)]
                        preferences.append(original_part)
                    continue
            refs = _refs(index, part)
            tokens = {name for name, pattern in METHODS.items() if pattern.search(part)}
            if "floyd_each" in tokens:
                tokens.discard("floyd")
            if "inorder_iterative" in tokens:
                tokens.discard("inorder")
            if "preorder_iterative" in tokens:
                tokens.discard("preorder")
            if "postorder_iterative" in tokens:
                tokens.discard("postorder")
            if "threaded_inorder" in tokens:
                tokens.discard("inorder")
            if "traversal_space" in tokens:
                tokens.discard("bfs")
                tokens.discard("dfs")
            negation = NEG.search(part)
            if negation or part.endswith("除外"):
                # 对混合表达宁可追问，不能把被排除对象变成安排。
                if re.search(r"(?:但|而|只)(?:学|练|做|复习)", part):
                    unhandled_exclusions.append(part)
                    continue
                if negation and negation.start():
                    target = part[negation.end():]
                    target_refs = _refs(index, target)
                    target_methods = {name for name in tokens if METHODS[name].search(target)}
                    if target.strip(" ，,：:。"):
                        refs, tokens = target_refs, target_methods
                        prefix = part[:negation.start()].strip()
                        if not positive and not scope_text and CHAPTER_NUMBER.search(prefix):
                            positive.append(prefix)
                excluded.update((ref.uid, ref) for ref in refs)
                excluded_methods.update(tokens)
                if not refs and not tokens:
                    unhandled_exclusions.append(part)
                continue
            if REINTRODUCE.search(part):
                for ref in refs:
                    excluded.pop(ref.uid, None)
                excluded_methods.difference_update(tokens)
            if turn_index and re.search(r"改用|换成|改为", part):
                excluded_methods.difference_update(tokens)
            if HARD_DETAIL.search(part) and not re.fullmatch(r"必须(?:先|按)?\s*第\s*\d+\s*章", part):
                if not part.startswith(("最好", "希望", "如果可以")):
                    details.append(part)
            if part.startswith(("最好", "希望", "如果可以", "尽量")):
                preferences.append(part)
                continue
            positive.append(part)
            current_methods.update(tokens)
        effective = "，".join(positive)
        revision = STEP_REVISION.fullmatch(effective) if sequence_parts else None
        if revision:
            number = int(revision[1])
            if 1 <= number <= len(sequence_parts):
                old_step = sequence_parts[number - 1]
                answer = revision[3].strip()
                sequence_parts[number - 1] = f"{old_step}，{answer}" if revision[2] == "补充" else answer
            else:
                details.append(effective)
            continue
        new_sequence = _sequence_parts(effective) if _split_sequence else []
        explicit_scope = (CHAPTER_NUMBER.search(effective) or any(_section_codes(index, effective))
                          or explicit_section_titles(index, effective)
                          or any(word in effective for word in (*CHAPTER_MARKERS, *COURSE_MARKERS)))
        changes_focus = re.search(r"改(?:成|为|学|练|复习|用)|换(?:成|学|练|复习)", effective)
        if not turn_index or (changes_focus and (explicit_scope or current_methods or known_focus_gaps(effective))):
            focus_text = effective
        elif effective:
            focus_text = "，".join(filter(None, (focus_text, effective)))
        if not turn_index or explicit_scope or (current_methods and not scope_text):
            scope_text = effective
            sequence_parts = new_sequence
        elif current_methods and re.search(r"改|换|改用|只", effective):
            # 指定新方法可以替换方法；显式章/节范围仍保留，随后检查是否冲突。
            if not (_refs(index, scope_text) or any(word in scope_text for word in COURSE_MARKERS)):
                scope_text = effective
                sequence_parts = new_sequence
        elif re.search(r"(?:改|换)(?:学|练|复习)|(?:改成|改为|换成)?只(?:学|练|复习)", effective):
            scope_text = effective
            sequence_parts = new_sequence
        elif new_sequence:
            scope_text = effective
            sequence_parts = new_sequence
        elif sequence_parts and current_methods:
            details.append(effective)
        explicit_action = ACTION.search(effective)
        if explicit_action and (turn_index or not action):
            action = explicit_action.group()
        if current_methods:
            methods = current_methods

    methods.difference_update(excluded_methods)
    if re.search(r"实现|编写|编程|代码", action) and not re.search(r"实现|编写|编程|代码", focus_text):
        # 模型可能把“每次选最小的”概括成“实现”；原话没有代码要求时不据此阻断。
        action = "学习"
    blockers = [f"请明确如何处理排除要求：「{item}」。" for item in unhandled_exclusions]
    excluded_uids = _excluded_section_uids(index, excluded)
    goal_clauses: list[GoalClause] = []
    focus_capability = None
    gap = ""
    if sequence_parts:
        scope, goal_clauses, gap = _plan_sequence(index, course_id, sequence_parts, summary, excluded_uids, capability_mode)
        recall = GoalRecall()
        methods.clear()
    else:
        scope, recall = classify_goal_scope_with_recall(
            index, course_id, scope_text, summary, excluded_uids, allow_sequence=False,
        )
    if scope.reason in INVALID_RANGE:
        methods.clear()
    elif not goal_clauses:
        focused = [item for item in FOCUSED_TARGETS if item.pattern.search(focus_text)]
        refs = _refs(index, scope_text)
        if len(focused) == 1 and scope.kind not in ("chapter", "chapters", "sections", "course"):
            item = focused[0]
            section = _section_by_code(index, item.section)
            # 概念、分析和求最短路不能复用遍历手推的独立验证。
            if section and all(ref.uid == section.get("uid") for ref in refs):
                scope, recall = classify_goal_scope_with_recall(index, course_id, item.section, summary, excluded_uids)
                scope = scope.model_copy(update={"reason": "focused_target"})
                methods.clear()
                gap = focus_gap_message(focused)
                from app.services.learning_goal_capabilities import FOCUS_BY_SECTION
                if capability_mode != "off" and item.section in FOCUS_BY_SECTION:
                    focus_capability = FOCUS_BY_SECTION[item.section].capability_id
                    if capability_mode == "course":
                        gap = ""
                if item.section == "6.5" and (
                    not re.search(r"无权|不带权|等权|等长|边权相同|权值相同", focus_text)
                    or re.search(r"负权|非等权|不等权|权值不同|边权不同|各边权重不同|有向|所有点对", focus_text)
                ):
                    blockers.append("当前验证使用无权或等权无向图的单源最短路径，请核对图的条件。")
    if (len(methods) > 1 and not _refs(index, scope_text)
            and scope.kind not in ("chapter", "chapters", "course", "sections")):
        # 多方法待确认时，若它们同属一个小节，先把目标卡放回该小节，避免误显示 6.5 等相邻节点。
        shared_sections = {METHOD_SECTION[name] for name in methods}
        if len(shared_sections) == 1:
            scope, recall = classify_goal_scope_with_recall(
                index, course_id, next(iter(shared_sections)), summary, excluded_uids,
            )
        else:
            scope = GoalScope(
                status="needs_clarification", kind="unknown", reason="method_section_ambiguous",
                message="不同方法对应不同小节，请先选择本次使用的方法。",
            )
            recall = GoalRecall(source="none")
    linked = doubly_method(focus_text) if _doubly_scope(scope) else ""
    if linked:
        methods.add(linked)
    method = next(iter(methods)) if len(methods) == 1 else ""
    node_uid = None
    focus = [] if goal_clauses or scope.reason in INVALID_RANGE else known_focus_gaps(
        focus_text, broad=scope.kind not in ("section", "unknown"),
    )
    if focus and not method and len({gap.section for gap in focus}) == 1 and not (
            _refs(index, scope_text) or scope.kind in ("chapter", "chapters", "course", "sections")
            or scope.reason == "section_title_ambiguous"):
        # 具体方法所在的教材小节优先于图谱中仅提及它的其他章节。
        code = focus[0].section
        if _section_by_code(index, code):
            scope, recall = classify_goal_scope_with_recall(
                index, course_id, code, summary, excluded_uids,
            )
    gap = gap or focus_gap_message(focus)
    if method == "floyd" and re.search(r"(?:每|各)(?:一)?轮|逐轮|每个中间", focus_text):
        gap = "当前 Floyd 题核验指定一轮与最终矩阵，暂无逐轮提交并独立验证的题。"
    if linked and re.search(r"循环双链|哨兵|头结点|尾结点|表头|表尾|头部|尾部|空表", focus_text):
        gap = "当前双链表指针题核验中间结点，暂无该边界条件的独立验证题。"
    if excluded_methods and not method:
        blockers.append("请明确保留的算法；小节通用活动可能使用已排除的方法。")
    if method:
        section = _section_by_code(index, METHOD_SECTION[method])
        explicit = _refs(index, scope_text)
        if (section is None or (explicit and any(
                ref.kind != "section" or ref.uid != section.get("uid") for ref in explicit))
                or scope.kind == "course"):
            blockers.append("指定算法与章/节范围需要分开确认，当前不能安全地合并安排。")
        else:
            scope, recall = classify_goal_scope_with_recall(
                index, course_id, METHOD_SECTION[method], summary, excluded_uids,
            )
        if method in ("bfs", "dfs") and "最短路径" in scope_text:
            blockers.append("图遍历手推和最短路径是不同目标，请确认要做哪一种。")
        if re.search(r"实现|编写|编程|代码", focus_text):
            display = METHOD_NAMES[method].replace(" 手推", "")
            blockers.append(f"{display} 的代码实现暂无可核验活动；请确认是否改为手推。")
        if method == "dijkstra" and re.search(r"各点对|任意两点|负权", scope_text):
            blockers.append("现有 Dijkstra 教材只覆盖非负边权图的单源方法，请明确适用条件。")
    elif scope.kind == "section" and scope.reason == "section_match":
        match = match_target(index, target_request(course_id, scope_text, summary, action))
        if (match.node and match.section and match.status == "resolved"
                and match.section.get("uid") == scope.section_uid):
            node_uid = str(match.node.get("uid") or "") or None
    if not method and re.search(r"实现|编写|编程|代码", action):
        blockers.append("通用任务暂不能核验代码实现，请确认是否改为手推或概念学习。")
    evidence = (
        "当前无法核验指定细目标" if gap else
        "完成教材阅读，并独立答对两道不同的本目标验证题" if focus_capability else
        "两道结构不同且未受助的 BFS 新图推演题" if method == "bfs" else
        "两道不同且未受助的 Floyd 指定轮次与最终距离矩阵题" if method == "floyd" else
        "在两棵结构不同的树上，独立写出指定字符的编码" if method == "huffman_code" else
        "可核对阅读完成；该方法暂无独立验证" if method in READING_ONLY_METHODS else
        f"两道不同且未受助的{METHOD_NAMES[method]}题" if method else
        "完成阅读及两道未受助的哈夫曼树 WPL 题"
        if (scope.section_name or "").startswith("5.6 ") else
        "完成小节活动及未受助独立验证"
    )
    method_options = []
    method_question = ""
    if len(methods) > 1:
        if scope.kind in ("chapter", "chapters", "course", "sections"):
            blockers.append("章节/多节目标同时包含多个方法；请分开确认方法，或先选择单个小节。")
        else:
            for name in sorted(methods):
                section = _section_by_code(index, METHOD_SECTION[name])
                method_options.append(GoalMethodOption(
                    method=name, name=METHOD_NAMES[name],
                    section_uid=(section or {}).get("uid"),
                    section_name=(section or {}).get("name"),
                ))
            method_question = "请选择本次使用的算法；当前不能将不同方法混在同一个任务里。"
    action_options = []
    action_question = ""
    if not gap and not focus_capability and not method and not method_options and not node_uid and scope.kind == "section" and scope.section_name:
        action_options, action_question = _section_action_options(index, scope, evidence, focus_text)
    capability = capability_for_section(scope.section_name or "") if scope.kind == "section" else None
    has_standard_check = bool(capability and (method_rule_id(capability.capability_id, method)
                              if method else has_verification_rule(capability.capability_id))
                              and not method_options and not gap)
    for item in details:
        if has_standard_check and STANDARD_CHECK_REQUEST.fullmatch(item):
            continue  # 已由两道未受助验证覆盖；不能把更多题量或附加约束静默吞掉。
        blockers.append(f"当前不能核验条件「{item}」，请明确或调整后再安排。")
    return GoalPlan(
        scope=scope, excluded=list(excluded.values()), ordered=bool(goal_clauses) or scope.reason == "sequence",
        clauses=goal_clauses,
        capability_mode=capability_mode, focus_capability=focus_capability,
        reading_offer=bool(focus_capability and gap and not blockers),
        object=summary.object, action=action, method=method,
        action_options=action_options, action_question=action_question,
        method_options=method_options, method_question=method_question,
        excluded_methods=sorted(excluded_methods),
        node_uid=node_uid,
        conditions=list(dict.fromkeys(
            item.quote for item in summary.constraints
            if not (TIME.search(item.quote) and TIME_FILLER.fullmatch(TIME.sub("", item.quote)))
            and not (LEARNER_BACKGROUND.fullmatch(item.quote) or LESSON_PREFERENCE.fullmatch(item.quote))
        )),
        preferences=list(dict.fromkeys(preferences)), quotes=texts, blockers=blockers, verification_gap=gap, evidence=evidence,
        recall=recall,
    )
