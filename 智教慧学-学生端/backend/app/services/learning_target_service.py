"""通用目标只读解析：课程图稳定 UID + 小节 + 审核能力 + 资源就绪。

Phase 1 只读：不创建任务、不写 learning_resources、不调用模型。解析结果用于
前端展示和学生确认；真正的建任务与验证规则在后续阶段接入。
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import and_, bindparam, func, or_, select, text

from app.models.document_chunk import DocumentChunkRow
from app.models.question import Question
from app.schemas.learning_target import (
    ResolveTarget,
    SectionOption,
    TargetCandidate,
    TargetReadiness,
    TargetResolution,
)
from app.services.course_scope import load_scope
from app.services.learning_capabilities import (
    Capability,
    SECTION_GOAL_ALIASES,
    capability_for_node,
    capability_for_section,
    descriptors_for_text,
    practice_match,
)
from app.services.learning_verification_rules import has_verification_rule
from app.services.learning_run.course import course as load_course

SECTION_RE = re.compile(r"^(\d+)\.(\d+)\s+(.+)$")
CONTAINS_RELATION = "包含"
TEXTBOOK_SOURCE = "%数据结构教材.md"
GOAL_ALIAS_PREFIX = r"(?:^|(?<=复习)|(?<=学习)|(?<=想学)|(?<=要学)|(?<=练习)|(?<=理解)|(?<=一下)|(?<=[和与及、，。！？；：「“（]))\s*"


@dataclass
class GraphIndex:
    nodes_by_id: dict[str, dict]
    nodes_by_uid: dict[str, dict]
    nodes_by_name: dict[str, dict]
    parents: dict[str, list[dict]]
    sections: dict[str, dict]


@dataclass
class TargetMatch:
    status: str
    message: str
    node: dict | None = None
    section: dict | None = None
    capability: Capability | None = None
    reasons: list[str] = field(default_factory=list)
    near_miss: list[str] = field(default_factory=list)
    section_options: list[dict] = field(default_factory=list)


def build_index(data: dict) -> GraphIndex:
    """把 AI 图数据转成按稳定 UID/唯一名字索引的只读结构。"""
    nodes = [n for n in data.get("nodes", []) if isinstance(n, dict) and n.get("id")]
    by_id = {str(n["id"]): n for n in nodes}
    uid_groups: dict[str, list[dict]] = defaultdict(list)
    name_groups: dict[str, list[dict]] = defaultdict(list)
    for node in nodes:
        uid = (node.get("uid") or "").strip()
        if uid:
            uid_groups[uid].append(node)
        name = (node.get("name") or "").strip()
        if name:
            name_groups[name].append(node)
    by_uid = {uid: rows[0] for uid, rows in uid_groups.items() if len(rows) == 1}
    by_name = {name: rows[0] for name, rows in name_groups.items() if len(rows) == 1}
    parents: dict[str, list[dict]] = defaultdict(list)
    for edge in data.get("edges", []):
        if not isinstance(edge, dict) or edge.get("relationship_name") != CONTAINS_RELATION:
            continue
        parent = by_id.get(str(edge.get("source")))
        child = by_id.get(str(edge.get("target")))
        if parent and child:
            name = (child.get("name") or "").strip()
            if name:
                parents[name].append(parent)
    sections = {
        name: node for name, node in by_name.items()
        if node.get("type") == "Chapter" and SECTION_RE.match(name)
    }
    return GraphIndex(by_id, by_uid, by_name, dict(parents), sections)


def direct_sections(index: GraphIndex, node: dict) -> list[dict]:
    """返回节点直接所属的 47 小节；只认直接包含关系，不按名字猜挂。"""
    name = (node.get("name") or "").strip()
    if name in index.sections:
        return [index.sections[name]]
    rows: list[dict] = []
    seen: set[str] = set()
    for parent in index.parents.get(name, []):
        parent_name = (parent.get("name") or "").strip()
        if parent.get("type") == "Chapter" and parent_name in index.sections and parent_name not in seen:
            rows.append(index.sections[parent_name])
            seen.add(parent_name)
    return rows


def explicit_section_titles(index: GraphIndex, text: str) -> list[dict]:
    """识别原话中的完整节名和已登记别称，保留显式多节歧义。"""
    hits = []
    for name, node in index.sections.items():
        title = name.split(maxsplit=1)[-1]
        pattern = re.escape(title)
        if len(title) == 1:
            # “串”可作节名，也常是量词或动词；必须有明确的目标边界。
            pattern = (r"(?:(?<=复习)|(?<=学习)|(?<=[「“])|(?<!\w))" + pattern
                       + r"(?=$|[\s，。；、！？」”]|(?:这一|这|该|本)小节|的定义|的概念)")
        hits.extend((match.start(), match.end(), node) for match in re.finditer(pattern, text))
        for alias in SECTION_GOAL_ALIASES.get(name, ()):
            # 只在对象开头匹配，避免把“B 树遍历”一类专门对象当成通用树遍历。
            pattern = GOAL_ALIAS_PREFIX + re.escape(alias)
            hits.extend((match.end() - len(alias), match.end(), node) for match in re.finditer(pattern, text))
    chosen = {}
    for start, end, node in sorted(hits, key=lambda hit: hit[0]):
        if any(left <= start and end <= right and (left, right) != (start, end)
               for left, right, _ in hits):
            continue
        chosen[node["id"]] = node
    return list(chosen.values())


# 兼容既有测试与调用方的旧私有名；新代码使用 direct_sections。
_direct_sections = direct_sections


def _hits(text: str, keywords: tuple[str, ...]) -> list[str]:
    lowered = (text or "").lower()
    return [word for word in keywords if word.lower() in lowered]


def _text(request: ResolveTarget) -> str:
    parts = [request.goal, request.object, request.action, *request.constraints]
    return " ".join(part.strip() for part in parts if part and part.strip())


def _capability_node(index: GraphIndex, capability: Capability) -> dict | None:
    """优先返回能力绑定的小节节点；小节不在图中时退回任意已知节点名。"""
    for section_name in capability.section_names:
        node = index.sections.get(section_name)
        if node is not None:
            return node
    for name in capability.node_names:
        node = index.nodes_by_name.get(name)
        if node is not None:
            return node
    return None


def _longest_node_match(index: GraphIndex, text: str) -> dict | None:
    """在课程图里找文本中出现的最长唯一节点名；只做身份匹配，不猜能力。"""
    lowered = (text or "").lower()
    best_length = 0
    best_nodes: list[dict] = []
    seen: set[str] = set()
    for name, node in index.nodes_by_name.items():
        if not name or name.lower() not in lowered:
            continue
        length = len(name)
        key = str(node.get("uid") or node.get("id") or name)
        if length > best_length:
            best_length = length
            best_nodes = [node]
            seen = {key}
        elif length == best_length and key not in seen:
            best_nodes.append(node)
            seen.add(key)
    return best_nodes[0] if len(best_nodes) == 1 else None


def _find_capability_node(index: GraphIndex, request: ResolveTarget) -> tuple[dict | None, Capability | None, list[Capability]]:
    text = _text(request)
    object_name = (request.object or "").strip()
    fallback_node: dict | None = None

    def _accept(node: dict | None) -> bool:
        """节点直接落在 47 小节内才立即接受；图外同名节点留作兜底。"""
        return bool(node is not None and direct_sections(index, node))

    if object_name:
        node = index.nodes_by_name.get(object_name)
        if _accept(node):
            return node, capability_for_node(node.get("name")), []
        fallback_node = fallback_node or node
        node = _longest_node_match(index, object_name)
        if _accept(node):
            return node, capability_for_node(node.get("name")), []
        fallback_node = fallback_node or node
        matches = descriptors_for_text(object_name)
        if len(matches) == 1:
            capability = matches[0]
            node = _capability_node(index, capability)
            if node is not None:
                return node, capability, []
        if len(matches) > 1:
            return None, None, matches

    node = _longest_node_match(index, text)
    if _accept(node):
        return node, capability_for_node(node.get("name")), []
    fallback_node = fallback_node or node
    matches = descriptors_for_text(text)
    if len(matches) == 1:
        capability = matches[0]
        node = _capability_node(index, capability)
        if node is not None:
            return node, capability, []
    if fallback_node is not None:
        return fallback_node, capability_for_node(fallback_node.get("name")), []
    return None, None, matches


def _section_match(index: GraphIndex, node: dict, capability: Capability | None) -> TargetMatch | None:
    sections = direct_sections(index, node)
    if not sections:
        return TargetMatch(
            "unsupported_capability",
            "课程图谱中有这个知识点，但暂未定位到可安排任务的小节。",
            node=node,
            capability=capability,
            reasons=["section_not_in_outline"],
        )
    if capability and capability.section_names:
        preferred = [row for row in sections if (row.get("name") or "").strip() in capability.section_names]
        if len(preferred) == 1:
            return TargetMatch("resolved", "", node=node, section=preferred[0], capability=capability)
        if not preferred:
            return TargetMatch(
                "needs_resources",
                "目标小节与当前课程图不一致，请重新核对课程版本。",
                node=node,
                capability=capability,
                reasons=["section_changed"],
            )
        sections = preferred
    if len(sections) == 1:
        return TargetMatch("resolved", "", node=node, section=sections[0], capability=capability)
    return TargetMatch(
        "needs_clarification",
        "该知识点在多个小节出现，请确认要学习的小节。",
        node=node,
        capability=capability,
        reasons=["section_ambiguous"],
        section_options=sections,
    )


def confirmed_section_match(index: GraphIndex, section_uid: str, node_uid: str) -> TargetMatch:
    """确认版本绑定稳定 UID；节名与客户端展示文字都不参与动作匹配。"""
    node = index.nodes_by_uid.get(node_uid)
    section = next((row for row in direct_sections(index, node) if row.get("uid") == section_uid), None) if node else None
    if section is None:
        return TargetMatch("rejected", "确认的知识点与小节归属已变化，请重新核对目标。")
    capability = capability_for_section(section["name"])
    if not capability or not capability.reviewed:
        return TargetMatch("unsupported_capability", "该小节缺少审核能力。", node=node, section=section)
    return TargetMatch("resolved", "", node=node, section=section, capability=capability)


def match_target(index: GraphIndex, request: ResolveTarget) -> TargetMatch:
    """只读匹配：节点身份、小节、能力与近邻；不做数据库查询。"""
    text = _text(request)
    explicit_node = bool(request.node_uid)

    if request.node_uid:
        node = index.nodes_by_uid.get(request.node_uid)
        if node is None:
            return TargetMatch(
                "rejected",
                "目标节点不在当前课程图中，或身份已变化。",
                reasons=["source_unavailable"],
            )
        if not (node.get("uid") or "").strip():
            return TargetMatch("rejected", "目标节点缺少稳定 UID，不能安排任务。", reasons=["source_unavailable"])
        capability = capability_for_node(node.get("name"))
        section_match = _section_match(index, node, capability)
        if section_match is not None and section_match.status != "resolved":
            return section_match
        if section_match is None:
            return TargetMatch("needs_resources", "目标小节不明确。", node=node, reasons=["section_missing"])
        node = section_match.node or node
        section = section_match.section
        capability = section_match.capability
        if capability is None:
            capability = capability_for_section((section or {}).get("name"))
    else:
        titles = explicit_section_titles(index, request.goal)
        if len(titles) > 1:
            return TargetMatch("needs_clarification", "原目标提到多个小节，请确认要学习的小节。",
                               reasons=["section_ambiguous"], section_options=titles)
        if titles:
            node, capability, ambiguous = titles[0], capability_for_section(titles[0]["name"]), []
        else:
            node, capability, ambiguous = _find_capability_node(index, request)
        if node is None:
            if ambiguous:
                names = "、".join(item.node_names[0] for item in ambiguous if item.node_names)
                section_options: list[dict] = []
                seen_sections: set[str] = set()
                for item in ambiguous:
                    for section_name in item.section_names:
                        section = index.sections.get(section_name)
                        key = str(section.get("uid") or section.get("id")) if section else ""
                        if section is not None and key not in seen_sections:
                            section_options.append(section)
                            seen_sections.add(key)
                return TargetMatch(
                    "needs_clarification",
                    f"目标同时可能对应：{names}；请补充具体知识点或直接选择小节。",
                    reasons=["object_ambiguous"],
                    section_options=section_options,
                )
            return TargetMatch(
                "needs_clarification",
                "课程内没有找到明确的知识点，请补充具体对象或从可用目标中选择。",
                reasons=["object_missing"],
            )
        if not (node.get("uid") or "").strip():
            return TargetMatch("rejected", "目标节点缺少稳定 UID，不能安排任务。", reasons=["source_unavailable"])
        section_match = _section_match(index, node, capability)
        if section_match is not None and section_match.status != "resolved":
            return section_match
        if section_match is None:
            return TargetMatch("needs_resources", "目标小节不明确。", node=node, reasons=["section_missing"])
        section = section_match.section
        capability = section_match.capability
        if capability is None:
            capability = capability_for_section((section or {}).get("name"))

    if capability is None:
        return TargetMatch(
            "unsupported_capability",
            "该知识点还没有审核的能力描述；可以先看教材/练习，暂不能安排通用任务。",
            node=node,
            section=section,
            reasons=["capability_not_reviewed"],
        )

    action_hits = _hits(text, capability.action_keywords)
    method_hits = _hits(text, capability.method_keywords)
    # 完整节名用于定位；标题内的相邻能力不表示学生要求练该能力。
    action_text = text
    for title in capability.section_names:
        action_text = action_text.replace(title, "").replace(title.split(maxsplit=1)[-1], "")
    wrong_hits = _hits(action_text, capability.wrong_action_keywords)
    near_hits = _hits(action_text, capability.near_miss_keywords)

    if wrong_hits and not action_hits:
        return TargetMatch(
            "unsupported_capability",
            "目标动作与当前审核能力不一致；当前只开放已审核的动作。",
            node=node,
            section=section,
            capability=capability,
            reasons=["action_mismatch"],
            near_miss=wrong_hits,
        )
    if near_hits and not method_hits:
        return TargetMatch(
            "unsupported_capability",
            "目标使用了与当前能力不同的方法；当前只开放已审核的方法。",
            node=node,
            section=section,
            capability=capability,
            reasons=["method_mismatch"],
            near_miss=near_hits,
        )
    if near_hits and method_hits:
        return TargetMatch(
            "needs_clarification",
            "目标同时提到相近方法与当前方法，请确认要用哪一种。",
            node=node,
            section=section,
            capability=capability,
            reasons=["method_conflict"],
            near_miss=near_hits,
        )
    if capability.method_required and not method_hits and not explicit_node:
        return TargetMatch(
            "needs_clarification",
            f"请确认方法：{capability.method}。",
            node=node,
            section=section,
            capability=capability,
            reasons=["method_required"],
        )
    if not action_hits and not method_hits and not explicit_node:
        return TargetMatch(
            "needs_clarification",
            f"请补充具体动作；当前审核动作：{capability.action}。",
            node=node,
            section=section,
            capability=capability,
            reasons=["action_required"],
        )
    return TargetMatch("resolved", "", node=node, section=section, capability=capability)


def _practice_match(text: str | None, capability: Capability | None) -> bool:
    return practice_match(text, capability)


def _gap_codes(capability: Capability | None, section: dict | None, counts: dict) -> list[str]:
    gaps: list[str] = []
    if not counts.get("textbook_chunks"):
        gaps.append("textbook_not_visible" if counts.get("textbook_total") else "textbook_missing")
    if not counts.get("practice_questions"):
        gaps.append("practice_not_visible" if counts.get("practice_total") else "practice_missing")
    if capability is None:
        gaps.append("capability_not_reviewed")
    elif capability.verification_rule and not has_verification_rule(capability.capability_id):
        gaps.append("verification_not_implemented")
    elif not capability.verification_rule:
        gaps.append("verification_missing")
    if section is None:
        gaps.append("section_not_in_outline")
    return gaps


def _section_options(rows: list[dict]) -> list[SectionOption]:
    return [
        SectionOption(section_uid=str(row.get("uid") or ""), section_name=str(row.get("name") or ""))
        for row in rows if row.get("uid") and row.get("name")
    ]


def build_resolution(match: TargetMatch, counts: dict | None = None,
                     learner=None) -> TargetResolution:
    counts = counts or {
        "textbook_chunks": 0, "textbook_total": 0,
        "bank_questions": 0, "bank_total": 0,
        "practice_questions": 0, "practice_total": 0,
    }
    candidates: list[TargetCandidate] = []
    status = match.status
    message = match.message
    readiness: TargetReadiness | None = None

    if match.node is not None and match.section is not None:
        capability = match.capability
        verify_available = bool(capability and has_verification_rule(capability.capability_id))
        readiness = TargetReadiness(
            can_study=counts.get("textbook_chunks", 0) > 0,
            can_practice=counts.get("practice_questions", 0) > 0,
            can_verify=verify_available,
            textbook_chunks=int(counts.get("textbook_chunks", 0)),
            textbook_total=int(counts.get("textbook_total", 0)),
            bank_questions=int(counts.get("bank_questions", 0)),
            bank_total=int(counts.get("bank_total", 0)),
            practice_questions=int(counts.get("practice_questions", 0)),
            practice_total=int(counts.get("practice_total", 0)),
            verification_rule=capability.verification_rule if verify_available else None,
            planned_verification_rule=capability.verification_rule if capability else None,
            gaps=_gap_codes(capability, match.section, counts),
        )
        candidates.append(TargetCandidate(
            capability_id=capability.capability_id if capability else None,
            capability_version=capability.version if capability else None,
            node_uid=str(match.node.get("uid") or ""),
            node_name=str(match.node.get("name") or ""),
            node_type=match.node.get("type"),
            section_uid=str(match.section.get("uid") or "") if match.section else None,
            section_name=str(match.section.get("name") or "") if match.section else None,
            action=capability.action if capability else "",
            method=capability.method if capability else "",
            readiness=readiness, learner=learner,
        ))

    if status == "resolved" and readiness is not None:
        hidden = []
        if not readiness.can_study and readiness.textbook_total:
            hidden.append("教材（当前账号不可见）")
        if not readiness.can_practice and readiness.practice_total:
            hidden.append("题库（当前账号不可见）")
        if not readiness.can_study and not readiness.can_practice:
            status = "needs_resources"
            message = "已定位到目标，但当前没有可开始的教材片段或练习。"
            if hidden:
                message = "已定位到目标，但" + "；".join(hidden) + "。"
        else:
            section_name = match.section.get("name") if match.section else "目标知识点"
            message = (
                f"已定位到 {section_name}；教材片段 {readiness.textbook_chunks}、"
                f"可用练习 {readiness.practice_questions}；"
                f"独立验证{'可用' if readiness.can_verify else '暂未开放'}。"
            )
            if hidden:
                message = message.rstrip("。") + "；" + "；".join(hidden) + "。"

    return TargetResolution(
        status=status,
        message=message,
        candidates=candidates,
        section_options=_section_options(match.section_options),
        reasons=match.reasons,
        near_miss=match.near_miss,
    )


class LearningTargetService:
    """只读目标解析服务；图数据复用课程图出口，资源只做计数。"""

    async def resolve(self, db, student: int, data: ResolveTarget) -> TargetResolution:
        course = await load_course(db, student, data.course_id)
        return await self.resolve_course(
            db, course, data, include_learner=True, student=student,
        )

    async def resolve_course(self, db, course, data: ResolveTarget,
                             include_learner: bool = False,
                             student: int | None = None) -> TargetResolution:
        """已有课程行时的解析入口；建任务与只读接口共用。"""
        try:
            _, graph_data, _ = await load_scope(db, course.course_id)
        except RuntimeError:
            raise HTTPException(503, "课程图谱暂不可用，请稍后重试")
        index = build_index(graph_data)
        match = match_target(index, data)
        counts = {
            "textbook_chunks": 0, "textbook_total": 0,
            "bank_questions": 0, "bank_total": 0,
            "practice_questions": 0, "practice_total": 0,
        }
        learner = None
        if match.node is not None and match.section is not None:
            counts = await self._counts(
                db, course, match.node, match.section, match.capability, index,
            )
            if include_learner and student is not None:
                from app.services.learning_chapter_service import section_learner
                learner = await section_learner(
                    db, student, course, index, match.section, match.capability,
                )
        return build_resolution(match, counts, learner)

    async def verify_node(self, db, course_id: int, node_uid: str, node_name: str) -> dict:
        """执行期轻量身份复核：只核对图节点 UID/名字，不重新准备资源。"""
        try:
            _, graph_data, _ = await load_scope(db, course_id)
        except RuntimeError:
            raise HTTPException(503, "课程图谱暂不可用，请稍后重试")
        node = build_index(graph_data).nodes_by_uid.get(node_uid)
        if node is None or not node.get("uid") or (node.get("name") or "").strip() != node_name:
            raise HTTPException(409, "目标节点身份已变化，请重新确认目标")
        return node

    async def _counts(self, db, course, node: dict, section: dict,
                      capability: Capability | None, index: GraphIndex) -> dict:
        section_name = str(section.get("name") or "")
        section_pattern = f"%{section_name}%"
        # visible：走当前学生账号范围（OwnedResource 的 owner/is_public 过滤）。
        textbook_chunks = await db.scalar(
            select(func.count()).select_from(DocumentChunkRow).where(
                DocumentChunkRow.kg_graph_id == course.kg_id,
                DocumentChunkRow.chunk_metadata["source"].astext.like(TEXTBOOK_SOURCE),
                DocumentChunkRow.chunk_metadata["chapter_path"].astext.like(section_pattern),
            )
        )
        # total：课程内来源总量，用于区分“没有教材”和“教材存在但当前账号不可见”。
        # raw-sql: allowed read-only total-vs-visible aggregate; no row writes.
        textbook_total = await db.scalar(
            text(
                """
                SELECT count(*) FROM document_chunks
                WHERE kg_graph_id = :kg_id
                  AND metadata->>'source' LIKE :source
                  AND metadata->>'chapter_path' LIKE :section
                """
            ),
            {"kg_id": course.kg_id, "source": TEXTBOOK_SOURCE, "section": section_pattern},
        )
        node_names = list(capability.practice_node_names) if capability and capability.practice_node_names else [
            str(node.get("name") or "")
        ]
        node_names = [name for name in node_names if name]
        node_uids = sorted({
            str(index.nodes_by_name[name].get("uid"))
            for name in node_names
            if name in index.nodes_by_name and index.nodes_by_name[name].get("uid")
        })
        question_filter = (
            or_(
                Question.kg_node_uid.in_(node_uids),
                and_(Question.kg_node_uid.is_(None), Question.kg_node_name.in_(node_names)),
            )
            if node_uids
            else Question.kg_node_name.in_(node_names)
        )
        rows = (await db.execute(
            select(Question.question_id, Question.question_description, Question.question_type).where(
                Question.course_id == course.course_id,
                Question.kg_id == course.kg_id,
                question_filter,
            )
        )).all()
        total_rows = []
        if node_names:
            identity_sql = (
                "(kg_node_uid IN :uids OR (kg_node_uid IS NULL AND kg_node_name IN :names))"
                if node_uids else "kg_node_name IN :names"
            )
            # raw-sql: allowed read-only total-vs-visible aggregate; no row writes.
            total_stmt = text(
                f"""
                SELECT question_description, question_type FROM questions
                WHERE course_id = :course_id AND kg_id = :kg_id
                  AND {identity_sql}
                """
            ).bindparams(
                bindparam("names", expanding=True),
                *( [bindparam("uids", expanding=True)] if node_uids else [] ),
            )
            params = {
                "course_id": course.course_id,
                "kg_id": course.kg_id,
                "names": node_names,
            }
            if node_uids:
                params["uids"] = node_uids
            total_rows = (await db.execute(total_stmt, params)).all()
        # 当前任务控制器只支持单选 A/B/C/D；其他题型可留在普通题库，不能计入可执行的练习。
        def runnable(row) -> bool:
            return row.question_type == "single_choice" and _practice_match(row.question_description, capability)

        return {
            "textbook_chunks": int(textbook_chunks or 0),
            "textbook_total": int(textbook_total or 0),
            "bank_questions": len(rows),
            "bank_total": len(total_rows),
            "practice_questions": sum(1 for row in rows if runnable(row)),
            "practice_total": sum(1 for row in total_rows if row[1] == "single_choice" and _practice_match(row[0], capability)),
        }
