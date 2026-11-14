"""自由目标范围判定：单节 / 章节 / 整门课。

只使用显式范围词、课程图稳定 UID 与现有目标解析；不调用模型、不创建任务。
裸主题词不自动扩成整章或整门课，避免把一个小节目标静默放大。
"""
from __future__ import annotations

import re

from app.schemas.learning_goal import GoalRecall, GoalScope, GoalScopeOption, GoalSummary
from app.schemas.learning_target import ResolveTarget
from app.services.learning_chapter_service import _chapter_rows, resolve_chapter, sections_for_chapter
from app.services.learning_target_service import GraphIndex, explicit_section_titles, match_target

SECTION_CODE = re.compile(
    r"(?<!\d)(\d+)\.(\d+)(?!\d)(?!\s*(?:小时|分钟|天|周|年|版本|倍|分|秒|%))"
)
CHAPTER_NUMBER = re.compile(r"第\s*(\d+)\s*章")
CHAPTER_MARKERS = ("这一章", "这章", "那一章", "那章", "本章", "整章", "全章")
SEQUENCE_SPLIT = re.compile(
    r"(?:^|[，,；;。])\s*先(?!修|级|前)\s*"
    r"|[，,；;。]?\s*(?:再|然后|接着|之后|最后)\s*"
    r"(?=复习|学习|学|练习|练|看|做|手推|推演|理解|比较|分析|掌握|计算|用|讲|第|\d)"
)
INVALID_RANGE = frozenset({"section_not_in_outline", "chapter_missing"})
COURSE_MARKERS = (
    "整本", "全书", "全部章节", "所有章节", "整门课", "整门课程",
    "整个课程", "整门数据结构课程",
)
SPECIFIC_ACTION = re.compile(
    r"算|计算|求|推|写|画|判断|匹配|编码|查找|插入|删除|遍历|排序|构建|构造|证明|比较|分析"
)


def _options(rows: list[dict], kind: str) -> list[GoalScopeOption]:
    result = []
    seen = set()
    for row in rows:
        uid = str(row.get("uid") or "").strip()
        name = str(row.get("name") or "").strip()
        if not uid or not name or (kind, uid) in seen:
            continue
        seen.add((kind, uid))
        result.append(GoalScopeOption(kind=kind, uid=uid, name=name))
    return result


def _section_by_code(index: GraphIndex, code: str) -> dict | None:
    pattern = re.compile(rf"^{re.escape(code)}\s+")
    for name, node in index.sections.items():
        if pattern.match(name):
            return node
    return None


def _section_codes(index: GraphIndex, text: str) -> tuple[list[dict], list[str]]:
    """返回图中找到的小节节点与文本中出现但图内没有的编号。"""
    nodes: list[dict] = []
    missing: list[str] = []
    seen: set[str] = set()
    for found in SECTION_CODE.finditer(text or ""):
        code = f"{found.group(1)}.{found.group(2)}"
        if code in seen:
            continue
        seen.add(code)
        node = _section_by_code(index, code)
        if node is None:
            missing.append(code)
        else:
            nodes.append(node)
    return nodes, missing


def _chapters_for_numbers(index: GraphIndex, numbers: set[int]) -> list[dict]:
    return [row[2] for row in _chapter_rows(index) if row[0] in numbers]


def _sequence_clauses(text: str) -> list[str]:
    if not any(marker in text for marker in ("先", "再", "然后", "接着", "之后", "最后")):
        return []
    parts = [part.strip(" ，,；;。") for part in SEQUENCE_SPLIT.split(text)]
    parts = [part for part in parts if part]
    return parts if len(parts) >= 2 else []


def _missing_section_scope(codes: list[str]) -> GoalScope:
    return GoalScope(
        status="unsupported", kind="unknown", reason="section_not_in_outline",
        message=f"本课程没有小节 {'、'.join(code[:24] for code in codes[:8])}。请改正编号，或用知识点名称描述目标。",
    )


def _resolve_sequence_clause(index: GraphIndex, course_id: int, clause: str,
                             summary: GoalSummary) -> tuple[str, dict] | None:
    sections, missing = _section_codes(index, clause)
    if missing or len(sections) > 1:
        return None
    if len(sections) == 1:
        return "section", sections[0]
    numbers = {int(value) for value in CHAPTER_NUMBER.findall(clause)}
    if numbers:
        chapters = _chapters_for_numbers(index, numbers)
        if len(numbers) == 1 and len(chapters) == 1:
            return "chapter", chapters[0]
        return None
    if any(marker in clause for marker in CHAPTER_MARKERS):
        chapter, _, _ = resolve_chapter(index, clause)
        return ("chapter", chapter) if chapter is not None else None
    titles = explicit_section_titles(index, clause)
    if titles:
        return ("section", titles[0]) if len(titles) == 1 else None
    match = match_target(index, ResolveTarget(
        course_id=course_id, goal=clause[:400], action=summary.action,
        constraints=[item.text for item in summary.constraints][:8],
    ))
    if match.status == "resolved" and match.section is not None:
        return "section", match.section
    return None


def _sequence_scope(index: GraphIndex, course_id: int, text: str,
                    summary: GoalSummary) -> GoalScope | None:
    clauses = _sequence_clauses(text)
    if len(clauses) < 2:
        return None
    resolved: list[tuple[str, dict]] = []
    missing = 0
    for clause in clauses:
        target = _resolve_sequence_clause(index, course_id, clause, summary)
        if target is None:
            missing += 1
            continue
        resolved.append(target)
    if not resolved:
        return GoalScope(
            status="unsupported", kind="unknown", reason="sequence_ambiguous",
            message="顺序目标中有歧义；请分别学习，或写明章节/小节编号。",
        )
    if missing:
        return GoalScope(
            status="unsupported", kind="unknown", reason="sequence_ambiguous",
            message="顺序目标中有歧义；请分别学习，或写明章节/小节编号。",
        )
    kinds = {kind for kind, _ in resolved}
    if len(kinds) != 1:
        return GoalScope(
            status="unsupported", kind="unknown", reason="sequence_mixed",
            message="顺序目标请统一使用章节或小节，暂不支持章节与小节混排。",
        )
    if "chapter" in kinds:
        chapters = [node for _, node in resolved]
        names = " → ".join(str(node.get("name") or "") for node in chapters)
        return GoalScope(
            status="resolved", kind="chapters", options=_options(chapters, "chapter"),
            reason="sequence", message=f"已识别为顺序章节目标：{names}。",
        )
    sections = [node for _, node in resolved]
    names = " → ".join(str(node.get("name") or "") for node in sections)
    return GoalScope(
        status="resolved", kind="sections", options=_options(sections, "section"),
        reason="sequence", message=f"已识别为顺序小节目标：{names}。",
    )


def _section_scope(node: dict, reason: str) -> GoalScope:
    name = str(node.get("name") or "").strip()
    return GoalScope(
        status="resolved", kind="section",
        section_uid=str(node.get("uid") or "").strip() or None,
        section_name=name or None,
        reason=reason, message=f"已识别到 {name}。" if name else "已识别到具体小节。",
    )


def _chapter_scope(node: dict, reason: str) -> GoalScope:
    name = str(node.get("name") or "").strip()
    return GoalScope(
        status="resolved", kind="chapter",
        chapter_uid=str(node.get("uid") or "").strip() or None,
        chapter_name=name or None,
        reason=reason, message=f"已识别为整章目标：{name}。" if name else "已识别为整章目标。",
    )


def _ambiguous_chapters(chapters: list[dict], reason: str, message: str) -> GoalScope:
    return GoalScope(
        status="needs_clarification", kind="chapter",
        options=_options(chapters, "chapter"), reason=reason, message=message,
    )


def _multi_chapters(chapters: list[dict]) -> GoalScope:
    names = "、".join(str(row.get("name") or "") for row in chapters)
    return GoalScope(
        status="resolved", kind="chapters", options=_options(chapters, "chapter"),
        reason="chapter_marker", message=f"已识别为多章目标：{names}。",
    )


def target_request(course_id: int, text: str, summary: GoalSummary, action: str) -> ResolveTarget:
    """泛化的课程名摘要不能盖过原话中的具体目标。"""
    object_name = summary.object
    if object_name in ("数据结构", "数据结构课程") and object_name not in text:
        object_name = ""
    return ResolveTarget(
        course_id=course_id, goal=text[:400], object=object_name, action=action,
        constraints=[item.text for item in summary.constraints][:8],
    )


def _classify_original_scope(
    index: GraphIndex, course_id: int, text: str, summary: GoalSummary, *, allow_sequence: bool,
) -> GoalScope:
    """按显式范围词判定目标范围；无范围词时复用现有目标解析。"""
    text = text or ""

    # 显式越界编号不能被有效编号、图谱命中或模型扩写覆盖。
    sections, missing_codes = _section_codes(index, text)
    if missing_codes:
        return _missing_section_scope(missing_codes)

    # 0. 明确的“先…再…”顺序目标；歧义或混排不猜。
    sequence = _sequence_scope(index, course_id, text, summary) if allow_sequence else None
    if sequence is not None:
        return sequence

    # 1. 小节编号优先：第6章 6.5 仍按 6.5 处理。
    if len(sections) == 1:
        return _section_scope(sections[0], "section_code")
    if len(sections) > 1:
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(sections, "section"), reason="section_ambiguous",
            message="目标对应多个小节，请选择一个。",
        )

    # 2. 显式章节标记。
    numbers = {int(value) for value in CHAPTER_NUMBER.findall(text)}
    if numbers:
        chapters = _chapters_for_numbers(index, numbers)
        if len(numbers) == 1 and len(chapters) == 1:
            return _chapter_scope(chapters[0], "chapter_marker")
        if chapters:
            if len(chapters) == len(numbers):
                return _multi_chapters(chapters)
            return _ambiguous_chapters(
                chapters, "chapter_ambiguous", "部分章节未找到，请选择要学习的章节。",
            )
        return GoalScope(
            status="unsupported", kind="unknown", reason="chapter_missing",
            message="课程中没有找到该章节。",
        )

    if any(marker in text for marker in CHAPTER_MARKERS):
        chapter, candidates, reason = resolve_chapter(index, text)
        if chapter is None and reason == "chapter_missing" and summary.object.strip():
            chapter, candidates, reason = resolve_chapter(index, summary.object)
        if chapter is not None:
            return _chapter_scope(chapter, "chapter_marker")
        rows = [row[2] for row in candidates] if candidates else [row[2] for row in _chapter_rows(index)]
        if rows:
            return _ambiguous_chapters(rows, "chapter_ambiguous", "请选择要学习的章节。")
        return GoalScope(
            status="unsupported", kind="unknown", reason="chapter_missing",
            message="课程中没有找到可安排的章节。",
        )

    # 3. 课程范围词。显式小节/章节已在上方优先处理。
    if any(marker in text for marker in COURSE_MARKERS):
        return GoalScope(
            status="resolved", kind="course", reason="course_marker",
            message="已识别为整门课目标。",
        )

    # 4. 原话中的完整节名优先于模型摘要和相邻知识点别名。
    titles = explicit_section_titles(index, text)
    if len(titles) == 1:
        return _section_scope(titles[0], "section_title")
    if titles:
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(titles, "section"), reason="section_title_ambiguous",
            message="原目标提到多个小节，请选择一个，或说明学习顺序。",
        )

    # 5. 没有显式范围词：沿用现有节点/能力/小节解析。
    match = match_target(index, target_request(course_id, text, summary, summary.action))
    if match.node is not None and match.reasons == ["section_not_in_outline"]:
        return GoalScope(
            status="needs_clarification", kind="unknown", reason="section_unlocated",
            message="已在课程图谱找到这个知识点，但还没定位到可学习的小节。请补充想学的内容或小节编号。",
        )
    if match.status == "resolved" and match.section is not None:
        return _section_scope(match.section, "section_match")
    if (match.section is not None and match.capability is not None
            and match.status in ("needs_clarification", "unsupported_capability")):
        # 宽泛动作（如“复习哈夫曼树”）不再直接判死：保留已定位的小节，
        # 由计划层列出该节可审核安排，学生选择后再确认。
        section = match.section
        candidates = match.section_options
        message = match.message
        if not candidates and match.reasons == ["action_required"] and "这一小节" in text:
            candidates = [section]
            message = "请确认是否按该小节的复习要求安排。"
        return GoalScope(
            status="needs_clarification", kind="section",
            section_uid=str(section.get("uid") or "").strip() or None,
            section_name=str(section.get("name") or "").strip() or None,
            options=_options(candidates, "section"),
            reason=(match.reasons[0] if match.reasons else "action_required"),
            message=message,
        )
    if match.status == "needs_clarification":
        candidates = match.section_options
        message = match.message
        if not candidates and match.section and match.reasons == ["action_required"] and "这一小节" in text:
            candidates = [match.section]
            message = "请确认是否按该小节的复习要求安排。"
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(candidates, "section"),
            reason=match.reasons[0] if match.reasons else "section_ambiguous", message=message,
        )
    section = match.section
    return GoalScope(
        status="unsupported",
        kind="section" if section is not None else "unknown",
        section_uid=(str(section.get("uid") or "").strip() or None) if section else None,
        section_name=(str(section.get("name") or "").strip() or None) if section else None,
        reason=(match.reasons[0] if match.reasons else "unsupported"),
        message=match.message,
    )


def _scope_labels(scope: GoalScope) -> list[str]:
    if scope.section_name:
        return [scope.section_name]
    if scope.chapter_name:
        return [scope.chapter_name]
    return [item.name for item in scope.options if item.name]


def _recall(source: str, terms: list[str], used: list[str], rejected: list[str],
            before: list[str], after: list[str]) -> GoalRecall:
    return GoalRecall(source=source, terms=terms, used_terms=used,
                      rejected_terms=rejected, before=before, after=after)


def classify_goal_scope_with_recall(
    index: GraphIndex, course_id: int, text: str, summary: GoalSummary,
    excluded_uids: set[str] | None = None,
    *, allow_sequence: bool = True,
) -> tuple[GoalScope, GoalRecall]:
    """原话优先；仅在模糊/口语目标上使用 search_terms 做确定性召回。"""
    from app.services.learning_goal_recall import sanitize_search_terms

    original = _classify_original_scope(index, course_id, text, summary, allow_sequence=allow_sequence)
    terms = sanitize_search_terms(summary.search_terms)
    before = _scope_labels(original)
    if not terms:
        return original, _recall("none", [], [], [], before, before)
    if original.status == "resolved" and original.kind == "section":
        return original, _recall("original", terms, [], [], before, before)

    specific = bool(SPECIFIC_ACTION.search(summary.action or "") or SPECIFIC_ACTION.search(text or ""))
    chapter_scope = original.status == "resolved" and original.kind in ("chapter", "chapters", "course")
    soft = original.status == "needs_clarification" and original.reason in (
        "object_missing", "action_required", "method_required", "method_mismatch",
        "section_ambiguous", "object_ambiguous", "chapter_ambiguous", "expanded_recall",
        "section_unlocated",
    )
    unsupported = original.status == "unsupported" and original.reason == "capability_not_reviewed"
    if not ((chapter_scope and specific) or soft or unsupported):
        # 清晰范围（如“复习第5章”）或显式越界编号不因扩写改变。
        return original, _recall("original", terms, [], terms, before, before)

    sections: list[dict] = []
    used: list[str] = []
    rejected: list[str] = []
    seen: set[str] = set()
    excluded = excluded_uids or set()
    allowed: set[str] | None = None
    if original.reason == "section_unlocated":
        # 有章级包含证据时，不允许扩写把课内概念跳接到其他章。
        original_match = match_target(index, target_request(course_id, text, summary, summary.action))
        parents = index.parents.get(str((original_match.node or {}).get("name") or ""), [])
        anchored = [row for _, _, row in _chapter_rows(index) if row in parents]
        if anchored:
            allowed = {str(section.get("uid") or "")
                       for chapter in anchored for section in sections_for_chapter(index, chapter)}
    for term in terms:
        match = match_target(index, ResolveTarget(
            course_id=course_id, goal=term, action=summary.action, constraints=[],
        ))
        section = match.section
        uid = str(section.get("uid") or "").strip() if section else ""
        if (section is None or match.status in ("rejected", "needs_resources")
                 or not uid or uid in excluded or (allowed is not None and uid not in allowed)):
            rejected.append(term)
            continue
        if uid not in seen:
            sections.append(section)
            seen.add(uid)
        if term not in used:
            used.append(term)
    after = [str(section.get("name") or "") for section in sections]
    if not sections:
        return original, _recall("original", terms, [], terms, before, before)
    if chapter_scope:
        # 整章/整门课不静默缩小：给出小节候选，由学生确认。
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(sections, "section"), reason="expanded_recall",
            message="根据相近说法找到这些可能小节，请选择；如果要整章/整门课，请直接说明。",
        ), _recall("expanded", terms, used, rejected, before, after)
    if len(sections) == 1 and (original.reason != "section_unlocated" or allowed is not None):
        scope = _section_scope(sections[0], "expanded_recall")
        return scope.model_copy(update={
            "message": f"根据相近说法召回 {scope.section_name}；请确认范围，原话和条件不变。",
        }), _recall("expanded", terms, used, rejected, before, after)
    return GoalScope(
        status="needs_clarification", kind="section",
        options=_options(sections, "section"), reason="expanded_recall",
        message="根据相近说法找到多个可能小节，请选择；原话和条件不变。",
    ), _recall("expanded", terms, used, rejected, before, after)


def classify_goal_scope(
    index: GraphIndex, course_id: int, text: str, summary: GoalSummary,
) -> GoalScope:
    """兼容旧调用：只返回范围，不返回召回审计。"""
    return classify_goal_scope_with_recall(index, course_id, text, summary)[0]
