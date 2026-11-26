"""课程学情首屏的优先处理与一句话结论。

只读派生：把整课章节证据压缩为最多 5 条可执行条目，服务端排序和去重，
不创建任务、不写掌握度，也不改变原有 `suggestions`/`next_step` 合同。
"""
from __future__ import annotations

from app.schemas.learning_course_status import (
    ChapterStatus,
    CourseAttentionItem,
    CourseStatusLearner,
    MethodProgress,
    SectionStatus,
)

ATTENTION_LIMIT = 5
KIND_PRIORITY = {
    "continue_task": 100,
    "review_due": 90,
    "weak": 80,
    "verify": 70,
    "start": 60,
}
KIND_LABELS = {
    "continue_task": "继续任务",
    "review_due": "去复习",
    "weak": "去处理",
    "verify": "去验证",
    "start": "开始学习",
}


def _method_for(section: SectionStatus) -> MethodProgress | None:
    """优先带进行中任务的细方法，其次最近有任务的，最后取可验证方法。"""
    methods = section.methods or []
    for item in methods:
        if item.progress.status == "in_progress" and item.progress.run_id:
            return item
    for item in methods:
        if item.progress.run_id:
            return item
    for item in methods:
        if item.can_verify and item.progress.verification_status != "verified":
            return item
    return methods[0] if methods else None


def _tie_break(section: SectionStatus) -> int:
    recommendation = section.recommendation
    return int(round((recommendation.priority if recommendation else 0) * 100))


def _focus_reason(section: SectionStatus) -> str:
    evidence = section.evidence
    parts = []
    if evidence.wrong_total:
        parts.append(f"错题 {evidence.wrong_total}")
    if evidence.open_stuck:
        parts.append(f"卡点 {evidence.open_stuck}")
    if evidence.active_mistakes:
        parts.append(f"错题共性 {evidence.active_mistakes}")
    if evidence.review_due:
        parts.append(f"到期复习 {evidence.review_due}")
    if parts:
        return "本人" + "、".join(parts) + "，优先处理这些。"
    recommendation = section.recommendation
    return (recommendation.reason_text if recommendation else "按当前证据优先处理。")


def _section_item(kind: str, section: SectionStatus) -> CourseAttentionItem:
    method = _method_for(section)
    title = section.section_name or "未命名小节"
    if method is not None:
        title = f"{title} · {method.label}"
    recommendation = section.recommendation
    if kind == "continue_task":
        reason = (recommendation.reason_text if recommendation
                  else "有一个进行中的任务，先继续当前小节，避免多线切换。")
        if section.evidence.review_due:
            reason = f"{reason} 另有 {section.evidence.review_due} 项到期复习。"
    elif kind == "weak":
        reason = _focus_reason(section)
    elif kind == "verify":
        reason = (recommendation.reason_text if recommendation
                  else "已有学习记录，但还没有完成独立验证。")
    else:
        reason = "尚无记录；按章节顺序从这里开始。"
    run_id = section.progress.run_id
    if method is not None and method.progress.run_id:
        run_id = method.progress.run_id
    minutes = recommendation.estimated_minutes if recommendation else 15
    return CourseAttentionItem(
        kind=kind,
        priority=KIND_PRIORITY[kind],
        title=title[:300],
        section_uid=section.section_uid or None,
        chapter_uid=section.chapter_uid or None,
        capability_id=(method.capability_id if method is not None else section.capability_id),
        method=(method.method if method is not None else None),
        reason=reason[:300],
        action_label=KIND_LABELS[kind],
        target="workbench",
        run_id=run_id,
        minutes=minutes,
        evidence_refs=list(section.evidence.refs[:8]),
        sample_size=max(
            section.evidence.answered,
            section.evidence.wrong_total,
            section.evidence.review_due,
        ),
    )


def _review_item(learner: CourseStatusLearner) -> CourseAttentionItem:
    count = learner.review_due
    return CourseAttentionItem(
        kind="review_due",
        priority=KIND_PRIORITY["review_due"],
        title=f"{count} 项到期复习",
        reason="先用短时复习巩固；完成后回到路线下一步。",
        action_label=KIND_LABELS["review_due"],
        target="review",
        minutes=min(30, max(10, count * 3)),
        sample_size=count,
    )


def _section_kind(section: SectionStatus) -> str | None:
    if section.status == "verified":
        return None
    if section.status == "in_progress":
        return "continue_task"
    if section.status == "observed_difficulty":
        return "weak"
    if section.status == "pending_verification":
        return "verify"
    return None


def _headline(learner: CourseStatusLearner, items: list[CourseAttentionItem]) -> str:
    total = learner.total
    verified = learner.verified
    if not learner.has_records:
        return "还没有学习记录；先完成一次阅读或练习，或从学习路线开始。"
    if total and verified >= total:
        return f"你已经独立通过全部 {total} 个小节；可以复习巩固或挑战综合题。"
    if items:
        top = items[0]
        if top.kind == "continue_task":
            return f"你已独立通过 {verified}/{total} 节；先收尾进行中的任务，再安排新内容。"
        if top.kind == "review_due":
            return f"你已独立通过 {verified}/{total} 节；今天有 {learner.review_due} 项到期复习，先复习再学新内容。"
        if top.kind == "weak":
            return f"你已独立通过 {verified}/{total} 节；当前最需要处理「{top.title}」的错题或卡点。"
        if top.kind == "verify":
            return f"你已独立通过 {verified}/{total} 节；还有 {learner.pending_verification} 节有记录但未独立验证。"
        if top.kind == "start":
            return f"你已独立通过 {verified}/{total} 节；先从「{top.title}」开始建立记录。"
    return f"你已独立通过 {verified}/{total} 节；当前没有需要优先处理的事项。"


def build_course_attention(
    learner: CourseStatusLearner,
    chapters: list[ChapterStatus],
) -> tuple[str, list[CourseAttentionItem]]:
    """返回整课一句话结论和最多 5 条优先处理；同节只保留最高优先级的一条。"""
    sections = [section for chapter in chapters for section in chapter.sections]
    candidates: list[tuple[int, int, int, CourseAttentionItem]] = []
    for index, section in enumerate(sections):
        kind = _section_kind(section)
        if kind is None:
            continue
        candidates.append((
            KIND_PRIORITY[kind],
            _tie_break(section),
            index,
            _section_item(kind, section),
        ))
    if learner.review_due:
        candidates.append((
            KIND_PRIORITY["review_due"],
            0,
            len(sections),
            _review_item(learner),
        ))
    candidates.sort(key=lambda row: (-row[0], -row[1], row[2]))
    items: list[CourseAttentionItem] = []
    seen: set[str] = set()
    for _, _, _, item in candidates:
        if item.section_uid:
            if item.section_uid in seen:
                continue
            seen.add(item.section_uid)
        items.append(item)
        if len(items) >= ATTENTION_LIMIT:
            break
    if not items and learner.unevaluated:
        first = next((section for section in sections if section.status == "unevaluated"), None)
        if first is not None:
            items = [_section_item("start", first)]
    return _headline(learner, items), items
