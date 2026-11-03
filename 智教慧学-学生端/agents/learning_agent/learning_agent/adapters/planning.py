"""把可信后端投影转换为规划 v0.1 输入；缺口明确返回，不写任何业务状态。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from ..contracts import PlanningInput
from ..shared import (
    Contract, Goal, Identifier, LearnerSnapshot, ResourceCandidate, RoleRejected,
    TaskReference, TrustedContext, validate_basis,
)
from .backend_rows import BackendRows, OwnedRow, resource_reference


class InputGap(Contract):
    code: Identifier
    target: Identifier
    message: str


@dataclass(frozen=True)
class AdaptedPlanningInput:
    status: Literal["ready", "with_gaps", "blocked"]
    planning_input: PlanningInput | None
    gaps: tuple[InputGap, ...]


class BackendReadPort(Protocol):
    """后续 A 实现的异步只读口，负责授权查询、同批一致性和完整性声明。"""

    async def read(self, context: TrustedContext) -> BackendRows: ...


def _visible(row: OwnedRow, context: TrustedContext) -> None:
    if not row.is_public and str(row.owner_id) != context.student_id:
        raise RoleRejected("RESOURCE_DENIED", "后端投影包含无权读取的私人资源")


class PlanningInputAdapter:
    async def from_source(self, goal: Goal, context: TrustedContext, source: BackendReadPort) -> AdaptedPlanningInput:
        return self.adapt(goal, context, await source.read(context))

    def adapt(self, goal: Goal, context: TrustedContext, rows: BackendRows) -> AdaptedPlanningInput:
        gaps: list[InputGap] = []

        def gap(code: str, target: str, message: str) -> None:
            gaps.append(InputGap(code=code, target=target, message=message))

        course, history = rows.course, rows.history
        if str(course.course_id) != context.course_id or str(history.course_id) != context.course_id or str(history.student_id) != context.student_id:
            raise RoleRejected("SCOPE_DENIED", "后端投影的本人或课程与可信上下文不符")
        _visible(course, context)
        if course.course_name != "数据结构":
            raise RoleRejected("COURSE_DENIED", "当前 Agent 只支持数据结构课程")
        if rows.preference is not None and str(rows.preference.stu_id) != context.student_id:
            raise RoleRejected("SCOPE_DENIED", "偏好不属于当前账号")
        if rows.graph is not None:
            _visible(rows.graph, context)
            if rows.graph.id != course.kg_id:
                raise RoleRejected("GRAPH_MISMATCH", "后端图投影与课程绑定不一致")
        for question in rows.questions:
            _visible(question, context)
            if question.course_id != course.course_id:
                raise RoleRejected("RESOURCE_DENIED", "题目不属于当前课程")
        for material in rows.materials:
            _visible(material, context)
            if material.kg_graph_id != course.kg_id:
                raise RoleRejected("RESOURCE_DENIED", "资料不属于当前课程图")
        for record in history.records:
            if record.stu_id != history.student_id or (record.course_id is not None and record.course_id != course.course_id):
                raise RoleRejected("EVIDENCE_SCOPE_DENIED", "历史投影包含其他账号或课程的记录")

        if rows.based_on is None:
            gap("VERSIONS_UNAVAILABLE", "based_on", "尚无 A 提供的一致性版本，不能组装可采纳输入")
        else:
            validate_basis(rows.based_on, context)
        if course.kg_id is None or rows.graph is None or rows.graph.status != "completed":
            gap("GRAPH_UNAVAILABLE", "graph", "当前课程缺少可用且已核验的图谱")
        if gaps:
            return AdaptedPlanningInput("blocked", None, tuple(gaps))

        seen = set(history.exposed_question_ids) | set(history.helped_question_ids)
        seen.update(item.question_id for item in history.records)
        helped = set(history.helped_question_ids) | {item.question_id for item in history.records if item.assisted is True}
        if len(seen) > 1000 or len(helped) > 1000:
            gap("HISTORY_TOO_LARGE", "history", "历史引用超过首轮契约容量，须由 A 提供候选范围内完整投影，不能静默截断")
            return AdaptedPlanningInput("blocked", None, tuple(gaps))
        if history.coverage != "complete":
            gap("EXPOSURE_HISTORY_INCOMPLETE", "history", "普通作答记录不覆盖全部浏览/帮助；无记录不能证明新题")
        if not history.help_history_complete:
            gap("ASSISTANCE_HISTORY_PARTIAL", "history", "最近一次 assisted 不是累计帮助历史，未知不当作未用帮助")
        if any(item.course_id is None for item in history.records):
            gap("LEGACY_RECORD_SCOPE_UNKNOWN", "history", "旧记录课程为空，仅保守排除已接触题，不能作为当前能力或诊断证据")
        if rows.preference is None:
            gap("PREFERENCE_UNAVAILABLE", "preference", "未取得有效偏好，暂不启用可选个性化；A 可复用既有偏好服务的有效默认值")
        binding = rows.binding
        binding_valid = bool(binding and binding.kg_id == course.kg_id and binding.scope == goal.scope)
        if not binding_valid:
            gap("SCOPE_BINDING_UNAVAILABLE", "binding", "缺少已核验的能力范围与当前图 UID 映射，不按名字猜测")

        metadata = {(item.source_kind, item.source_id): item for item in rows.metadata}
        candidates: list[ResourceCandidate] = []
        resources = [("question", item.question_id, item) for item in rows.questions]
        resources += [("source_document", item.id, item) for item in rows.materials]
        for kind, key, row in resources:
            reference = resource_reference(kind, key)
            meta = metadata.get((kind, key))
            if meta is None:
                gap("RESOURCE_METADATA_MISSING", reference, "缺少 A 的审核、版本、用途和预计耗时元数据")
                continue
            missing = [name for name in ("resource_version", "reviewed", "allowed_modes", "estimated_minutes") if getattr(meta, name) is None]
            if missing:
                gap("RESOURCE_METADATA_INCOMPLETE", reference, "缺少字段：" + "、".join(missing))
                continue
            if meta.reviewed is not True:
                gap("RESOURCE_NOT_REVIEWED", reference, "尚未审核，不能提供为合法候选")
                continue
            if not binding_valid or meta.scope != goal.scope:
                gap("RESOURCE_SCOPE_UNVERIFIED", reference, "资源能力范围尚未核验")
                continue
            if kind == "question" and (row.kg_id != course.kg_id or row.kg_node_uid not in binding.node_uids):
                gap("QUESTION_IDENTITY_UNVERIFIED", reference, "题目缺少与当前范围一致的图 ID/节点 UID，不能凭名字挂接")
                continue
            if kind == "source_document" and not row.content_available:
                gap("MATERIAL_CONTENT_UNAVAILABLE", reference, "资料正文不可读取，不能作为本地文本学习资源")
                continue
            modes = list(meta.allowed_modes)
            if len(set(modes)) != len(modes):
                raise RoleRejected("DUPLICATE_MODE", "准入元数据不能重复活动权限")
            if kind == "source_document" and any(mode != "learn" for mode in modes):
                raise RoleRejected("ACTIVITY_DENIED", "文本资料只能用于学习")
            novelty = "seen" if kind == "question" and key in seen else (
                "unseen" if kind == "question" and history.coverage == "complete" and history.help_history_complete else "unknown"
            )
            if "independent_check" in modes and (novelty != "unseen" or meta.tree_shape_id is None):
                modes.remove("independent_check")
                gap("INDEPENDENT_CHECK_UNVERIFIED", reference, "新颖性或树结构依据不足，移除独立验证权限")
            if not modes:
                gap("NO_ALLOWED_ACTIVITY", reference, "没有已核验的可用活动")
                continue
            candidates.append(ResourceCandidate(
                candidate_id=f"candidate:{reference}", resource_id=reference,
                resource_version=meta.resource_version, course_id=context.course_id,
                scope=meta.scope, kind="question" if kind == "question" else "material",
                visibility="shared" if row.is_public else "private",
                owner_id=None if row.is_public else str(row.owner_id), reviewed=True,
                allowed_modes=modes, novelty=novelty, tree_shape_id=meta.tree_shape_id,
                estimated_minutes=meta.estimated_minutes,
            ))
        if not candidates:
            gap("NO_LEGAL_CANDIDATES", "candidates", "本批没有完成准入校验的资源，不能扩展到其他课程或猜造题目")
        request = PlanningInput(
            command_request_id=context.command_request_id, goal=goal,
            task=TaskReference(learning_run_id=context.learning_run_id, task_version=context.task_version, goal_version=context.goal_version),
            learner_snapshot=LearnerSnapshot(
                student_id=context.student_id, course_id=context.course_id,
                snapshot_version=context.snapshot_version, evidence_version=context.evidence_version,
                history_available=history.coverage != "unavailable",
                personalization_enabled=rows.preference.personalization if rows.preference else False,
                seen_resource_ids=[resource_reference("question", key) for key in sorted(seen)],
                assisted_resource_ids=[resource_reference("question", key) for key in sorted(helped)],
            ),
            catalog_version=context.catalog_version, candidates=candidates,
        )
        return AdaptedPlanningInput("with_gaps" if gaps else "ready", request, tuple(gaps))
