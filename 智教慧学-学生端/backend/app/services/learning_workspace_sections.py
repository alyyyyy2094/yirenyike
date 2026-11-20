"""开放讲解使用当前课程图、可见教材与已审核的小节规则。"""
import re
from dataclasses import dataclass
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.document_chunk import DocumentChunkRow
from app.models.learning_run import LearningActivity, LearningResource, LearningRun
from app.schemas.learning_target import ResolveTarget
from app.services import course_scope
from app.services.learning_capabilities import capability_for_section, descriptors_for_text
from app.services.learning_chapter_service import ACTIVE_RUN_STATUSES
from app.services.learning_general_resources import _clean_textbook_body, exposed_rule_variants, textbook_rows
from app.services.learning_goal_focus import FOCUSED_TARGETS, METHOD_NAMES, READING_ONLY_METHODS, known_focus_gaps
from app.services.learning_goal_plan import METHODS, METHOD_SECTION
from app.services.learning_goal_scope import _section_codes
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_target_service import build_index, explicit_section_titles, match_target
from app.services.learning_verification_rules import generate_variants, has_verification_rule, method_rule_id


@dataclass(frozen=True)
class DiscussionSection:
    uid: str
    name: str
    method: str = ""
    focus: str = ""

    @property
    def capability(self):
        return capability_for_section(self.name)

    @property
    def can_practice(self):
        if self.focus or self.method in READING_ONLY_METHODS:
            return False
        capability = self.capability
        return (bool(method_rule_id(capability.capability_id, self.method)) if self.method
                else has_verification_rule(capability.capability_id))

    def snapshot(self):
        return {"uid": self.uid, "name": self.name, "method": self.method, "focus": self.focus,
                "can_practice": self.can_practice}


async def course_index(db, course_id):
    try:
        _, graph, _ = await course_scope.load_scope(db, course_id)
    except (RuntimeError, ValueError):
        raise HTTPException(503, "课程目录暂不可用，请稍后重试。") from None
    return build_index(graph)


def _available(index, node):
    capability = capability_for_section(node["name"])
    return bool(node.get("uid") and index.nodes_by_uid.get(node["uid"]) is node
                and capability and capability.reviewed)


def section_directory(index):
    return [{"uid": node["uid"], "name": name} for name, node in sorted(index.sections.items())
            if _available(index, node)]


def resolve_section(index, course_id, text):
    codes, missing = _section_codes(index, text)
    if missing:
        return None, "课程目录里没有 " + "、".join(missing) + "，请从课程目录选择小节。"
    titles = explicit_section_titles(index, text)
    # “树的遍历”等别称可以指向邻近小节，显式编号优先；不同的完整节名仍需澄清。
    if codes:
        titles = [node for node in titles if node["name"].split(maxsplit=1)[-1] in text]
    sections = {node["id"]: node for node in [*codes, *titles]}
    subject = text
    for node in sections.values():
        subject = subject.replace(node["name"].split(maxsplit=1)[-1], "")
    methods = {name for name, pattern in METHODS.items() if pattern.search(subject)}
    if "floyd_each" in methods:
        methods.discard("floyd")
    gaps = [gap for gap in (*known_focus_gaps(subject), *FOCUSED_TARGETS) if gap.pattern.search(subject)]
    if not sections and (methods or gaps):
        method_codes = {METHOD_SECTION[method] for method in methods} | {gap.section for gap in gaps}
        sections = {node["id"]: node for name, node in index.sections.items()
                    if name.split(maxsplit=1)[0] in method_codes}
    if len(sections) > 1 or (len(methods) > 1 and not gaps):
        names = "、".join(node["name"] for node in sections.values())
        return None, f"这条消息提到了多个小节或方法。请先选一个具体对象。{names}"
    if not sections and descriptors_for_text(text):
        match = match_target(index, ResolveTarget(course_id=course_id, goal=text[:400]))
        if match.section and match.capability and match.capability.reviewed:
            sections[match.section["id"]] = match.section
        elif match.section_options:
            return None, "请先选一个小节：" + "、".join(node["name"] for node in match.section_options) + "。"
    node = next(iter(sections.values()), None)
    if not node or not _available(index, node):
        return None, None
    code = node["name"].split(maxsplit=1)[0]
    focus = next((gap.title for gap in gaps if gap.section == code), "")
    method = next(iter(methods), "") if len(methods) == 1 and not focus else ""
    if method and METHOD_SECTION[method] != code or gaps and not focus:
        return None, "指定的方法与小节不一致，请核对小节编号或方法名。"
    return DiscussionSection(node["uid"], node["name"], method, focus), None


async def readable_section(db, course, student, section):
    chunks = await textbook_rows(db, course, student, section.name, section.method)
    # 教材路径按层存放。精确核对末级锚点，避免相近标题或另外一节的切片进入讲解。
    chunks = [(chunk, material) for chunk, body in chunks
              if ((chunk.chunk_metadata or {}).get("chapter_path") or "").split(" > ")[-1] == section.name
              and (material := _clean_textbook_body(body, section.name))]
    if not chunks:
        return None
    chunk, body = chunks[0]
    quote = body
    if len(quote) > 640:
        end = max(quote.rfind(mark, 200, 640) for mark in ("。", "！", "？", "\n"))
        quote = quote[:end + 1] if end != -1 else quote[:640] + "…"
    topic = METHOD_NAMES.get(section.method) or section.focus or section.name
    reply = f"**{topic}**\n\n教材摘读\n\n{quote}"
    if not section.method and not section.focus and section.can_practice:
        reply += f"\n\n本节自测范围：{section.capability.action}。"
    return reply, {"title": "《数据结构教材》 · " + section.name, "chunk_id": chunk.id,
                   "version": sha256(body.encode()).hexdigest()[:16]}


async def visible_sources(db, course, student, ids):
    if not ids:
        return set()
    return set((await db.scalars(select(DocumentChunkRow.id).where(
        DocumentChunkRow.kg_graph_id == course.kg_id, visible(DocumentChunkRow, student),
        DocumentChunkRow.id.in_(ids),
    ))).all())


async def section_preview(db, course_id, student, section, request_id, *, worked=False):
    # 已编入本人任务的题也需要保留，避免作答前被开放讲解提前曝光。
    frozen = (await db.scalars(select(LearningResource.content["variant_id"].as_string())
        .join(LearningActivity, LearningActivity.resource_id == LearningResource.id)
        .join(LearningRun, LearningRun.id == LearningActivity.run_id)
        .where(LearningRun.stu_id == student, LearningRun.course_id == course_id,
               LearningRun.status.in_(ACTIVE_RUN_STATUSES),
               LearningActivity.mode == "independent_check"))).all()
    seen = await exposed_rule_variants(db, student, course_id)
    seen.update(value for value in frozen if value)
    try:
        instance = generate_variants(section.capability.capability_id, 4,
                                     f"workspace:{student}:{course_id}:{request_id}",
                                     method=section.method or None, excluded=seen)[0]
    except ValueError:
        return None
    if instance.answer not in instance.options:
        return None
    await record_preview_exposure(
        db,
        student=student,
        course_id=course_id,
        source_kind="self_test_preview" if worked else "discussion_preview",
        source_id=request_id,
        section_uid=section.uid,
        variant_signature=f"rule:{instance.signature}",
    )
    prompt = {"question": instance.description, "options": [
        {"value": key, "text": value} for key, value in instance.options.items()
    ]}
    practice = {"hint": instance.hint, "answer": instance.answer, "variant_id": f"rule:{instance.signature}"}
    if worked:
        practice["walkthrough"] = (f"**解题方法**\n\n{instance.hint}\n\n**一个独立算例**\n\n"
            + instance.description + "\n\n" + "\n".join(f"{key}. {value}" for key, value in instance.options.items())
            + f"\n\n**推导与答案**\n\n{instance.explanation}\n\n因此选择 {instance.answer}：{instance.options[instance.answer]}。"
            + "\n\n这是公开讲解算例，不计为独立验证。")
    return prompt, practice
