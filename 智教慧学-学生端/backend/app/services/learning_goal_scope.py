"""自由目标范围判定：单节 / 章节 / 整门课。

只使用显式范围词、课程图稳定 UID 与现有目标解析；不调用模型、不创建任务。
裸主题词不自动扩成整章或整门课，避免把一个小节目标静默放大。
"""
from __future__ import annotations

import re

from app.schemas.learning_goal import GoalScope, GoalScopeOption, GoalSummary
from app.schemas.learning_target import ResolveTarget
from app.services.learning_chapter_service import _chapter_rows, resolve_chapter
from app.services.learning_target_service import GraphIndex, match_target

SECTION_CODE = re.compile(
    r"(?<!\d)(\d+)\.(\d+)(?!\d)(?!\s*(?:小时|分钟|天|周|年|版本|倍|分|秒|%))"
)
CHAPTER_NUMBER = re.compile(r"第\s*(\d+)\s*章")
CHAPTER_MARKERS = ("这一章", "本章", "整章", "全章")
COURSE_MARKERS = (
    "整本", "全书", "全部章节", "所有章节", "整门课", "整门课程",
    "整个课程", "从头复习", "系统复习",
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


def classify_goal_scope(
    index: GraphIndex, course_id: int, text: str, summary: GoalSummary,
) -> GoalScope:
    """按显式范围词判定目标范围；无范围词时复用现有目标解析。"""
    text = text or ""

    # 1. 小节编号优先：第6章 6.5 仍按 6.5 处理。
    sections, missing_codes = _section_codes(index, text)
    if len(sections) == 1:
        return _section_scope(sections[0], "section_code")
    if len(sections) > 1:
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(sections, "section"), reason="section_ambiguous",
            message="目标对应多个小节，请选择一个。",
        )
    if missing_codes:
        return GoalScope(
            status="unsupported", kind="unknown", reason="section_not_in_outline",
            message="目标小节不在八章 47 小节内，暂不能安排通用任务。",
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
        chapter, candidates, _ = resolve_chapter(index, text)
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

    # 4. 没有显式范围词：沿用现有节点/能力/小节解析。
    request = ResolveTarget(
        course_id=course_id, goal=text[:400], object=summary.object,
        action=summary.action,
        constraints=[item.text for item in summary.constraints][:8],
    )
    match = match_target(index, request)
    if match.status == "resolved" and match.section is not None:
        return _section_scope(match.section, "section_match")
    if match.status == "needs_clarification":
        return GoalScope(
            status="needs_clarification", kind="section",
            options=_options(match.section_options, "section"),
            reason="section_ambiguous", message=match.message,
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
