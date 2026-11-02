"""无需 LLM 的规划替身及建议校验；不写业务状态和学习账本。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from .contracts import (
    INORDER_SCOPE, ActivitySuggestion, PlanDraft, PlanningInput, PlanningProposal,
    ProposalBasis, ResourceCandidate, TrustedContext,
)


class PlanningRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def proposal_basis(request: PlanningInput) -> ProposalBasis:
    snapshot = request.learner_snapshot
    return ProposalBasis(
        student_id=snapshot.student_id,
        course_id=snapshot.course_id,
        command_request_id=request.command_request_id,
        learning_run_id=request.task.learning_run_id,
        task_version=request.task.task_version,
        goal_version=request.task.goal_version,
        snapshot_version=snapshot.snapshot_version,
        evidence_version=snapshot.evidence_version,
        catalog_version=request.catalog_version,
    )


def validate_input(request: PlanningInput, context: TrustedContext) -> None:
    """比较当前可信身份与版本；不把载荷中的身份当作认证结果。"""
    basis = proposal_basis(request)
    if basis.student_id != context.student_id or basis.course_id != context.course_id:
        raise PlanningRejected("SCOPE_DENIED", "学习上下文不属于当前账号或课程")
    if basis.command_request_id != context.command_request_id:
        raise PlanningRejected("COMMAND_MISMATCH", "命令身份与当前可信委托不一致")
    if basis.learning_run_id != context.learning_run_id:
        raise PlanningRejected("TASK_MISMATCH", "任务身份与当前可信委托不一致")
    for name in ("task_version", "goal_version", "snapshot_version", "evidence_version", "catalog_version"):
        if getattr(basis, name) != getattr(context, name):
            raise PlanningRejected("STALE_CONTEXT", "上下文版本已变化，需要重新读取")
    for candidate in request.candidates:
        if candidate.course_id != context.course_id:
            raise PlanningRejected("RESOURCE_DENIED", "候选包含其他课程资源")
        if candidate.visibility == "private" and candidate.owner_id != context.student_id:
            raise PlanningRejected("RESOURCE_DENIED", "候选包含无权访问的私人资源")


def can_verify(candidate: ResourceCandidate, request: PlanningInput) -> bool:
    snapshot = request.learner_snapshot
    return (
        candidate.reviewed
        and candidate.scope == request.goal.scope
        and candidate.kind == "question"
        and "independent_check" in candidate.allowed_modes
        and candidate.novelty == "unseen"
        and candidate.tree_shape_id is not None
        and candidate.resource_id not in snapshot.seen_resource_ids
        and candidate.resource_id not in snapshot.assisted_resource_ids
    )


class PlanGenerator(Protocol):
    """后续模型适配点；第一轮仅接受零模型/零工具的本地替身。"""

    def generate(self, request: PlanningInput, context: TrustedContext) -> PlanDraft: ...


@dataclass(frozen=True)
class FixtureRuleGenerator:
    """消费已确认的结构化范围，不声称能够理解任意自由文本。"""

    def generate(self, request: PlanningInput, context: TrustedContext) -> PlanDraft:
        if not request.goal.scope_confirmed or request.goal.scope != INORDER_SCOPE:
            return PlanDraft(
                status="needs_clarification", goal_summary="请先确认本次学习范围", scope=request.goal.scope,
                reasons=["本地骨架仅覆盖已确认的独立中序遍历；自由文本解释等待真实 LLM 接入"],
            )
        candidates = sorted(
            (item for item in request.candidates if item.reviewed and item.scope == INORDER_SCOPE),
            key=lambda item: item.candidate_id,
        )
        learning = next((item for item in candidates if item.kind == "material" and "learn" in item.allowed_modes), None)
        practice = next((item for item in candidates if item.kind == "question" and "practice" in item.allowed_modes), None)
        checks: list[ResourceCandidate] = []
        shapes: set[str] = set()
        used = {item.resource_id for item in (learning, practice) if item is not None}
        for item in candidates:
            if can_verify(item, request) and item.resource_id not in used and item.tree_shape_id not in shapes:
                checks.append(item)
                shapes.add(item.tree_shape_id)
                used.add(item.resource_id)
                if len(checks) == context.completion_policy.required_distinct_new_trees:
                    break
        gaps = []
        if learning is None:
            gaps.append("缺少已审核且可访问的中序遍历学习资料")
        if practice is None:
            gaps.append("缺少已审核且可访问的练习题")
        if len(checks) < context.completion_policy.required_distinct_new_trees:
            gaps.append("缺少足够的不同树结构新题，不能降低独立验证要求")
        if gaps:
            return PlanDraft(status="needs_resources", goal_summary="独立完成中序遍历", scope=INORDER_SCOPE, reasons=gaps)
        selected = [(learning, "learn"), (practice, "practice"), *((item, "independent_check") for item in checks)]
        total = sum(item.estimated_minutes for item, _ in selected)
        if request.goal.time_budget_minutes is not None and total > request.goal.time_budget_minutes:
            return PlanDraft(
                status="needs_clarification", goal_summary="时间约束需要确认", scope=INORDER_SCOPE,
                reasons=[f"候选活动预计需 {total} 分钟，请调整可用时间或学习范围；到期不等于学会"],
            )
        return PlanDraft(
            status="proposed", goal_summary="在本次约定范围内独立完成二叉树中序遍历", scope=INORDER_SCOPE,
            activities=[ActivitySuggestion(
                suggestion_id=f"suggestion-{index}", candidate_id=item.candidate_id,
                resource_version=item.resource_version, mode=mode,
            ) for index, (item, mode) in enumerate(selected, 1)],
        )


def validate_proposal(request: PlanningInput, context: TrustedContext, proposal: PlanningProposal) -> None:
    """供 A 采纳前复用的纯校验；当前仍需 A 的真实资源和持久化事务。"""
    validate_input(request, context)
    if proposal.based_on != proposal_basis(request) or proposal.trace_id != context.trace_id:
        raise PlanningRejected("STALE_PROPOSAL", "建议的身份、依据版本或追踪身份不一致")
    if proposal.completion_policy != context.completion_policy:
        raise PlanningRejected("COMPLETION_CHANGED", "建议不得修改可信完成要求")
    if proposal.scope != request.goal.scope:
        raise PlanningRejected("GOAL_CHANGED", "建议不得静默修改学习范围")
    if proposal.status != "proposed":
        return
    if request.goal.scope != INORDER_SCOPE or not request.goal.scope_confirmed:
        raise PlanningRejected("GOAL_UNCONFIRMED", "当前范围尚未确认或不在本地骨架支持范围")
    expected_modes = ["learn", "practice"] + ["independent_check"] * (len(proposal.activities) - 2)
    if [step.mode for step in proposal.activities] != expected_modes:
        raise PlanningRejected("ACTIVITY_ORDER_INVALID", "首链活动应依次为学习、练习和独立验证")
    catalog = {item.candidate_id: item for item in request.candidates}
    used_resources: set[str] = set()
    suggestion_ids: set[str] = set()
    shapes: set[str] = set()
    modes: set[str] = set()
    total = 0
    check_count = 0
    for step in proposal.activities:
        item = catalog.get(step.candidate_id)
        if item is None:
            raise PlanningRejected("UNKNOWN_CANDIDATE", "建议引用了候选清单之外的资源")
        if item.resource_version != step.resource_version:
            raise PlanningRejected("RESOURCE_CHANGED", "建议引用的资源版本不一致")
        if not item.reviewed or item.scope != proposal.scope or step.mode not in item.allowed_modes:
            raise PlanningRejected("ACTIVITY_DENIED", "资源未审核、范围不符或不允许该活动")
        if (step.mode == "learn" and item.kind != "material") or (step.mode == "practice" and item.kind != "question"):
            raise PlanningRejected("ACTIVITY_DENIED", "首链学习和练习的资源类型不匹配")
        if item.resource_id in used_resources or step.suggestion_id in suggestion_ids:
            raise PlanningRejected("DUPLICATE_ACTIVITY", "同一资源或建议身份被重复使用")
        used_resources.add(item.resource_id)
        suggestion_ids.add(step.suggestion_id)
        modes.add(step.mode)
        total += item.estimated_minutes
        if step.mode == "independent_check":
            if not can_verify(item, request) or item.tree_shape_id in shapes:
                raise PlanningRejected("INVALID_INDEPENDENT_CHECK", "已见、辅助、未知新颖性或同结构题不能满足独立验证")
            shapes.add(item.tree_shape_id)
            check_count += 1
    if not {"learn", "practice"}.issubset(modes) or check_count < context.completion_policy.required_distinct_new_trees:
        raise PlanningRejected("INCOMPLETE_PLAN", "首链学习、练习或独立验证活动不完整")
    if request.goal.time_budget_minutes is not None and total > request.goal.time_budget_minutes:
        raise PlanningRejected("TIME_BUDGET_EXCEEDED", "活动预计时间超过已约定时间")


@dataclass(frozen=True)
class PlanningAgent:
    generator: PlanGenerator = FixtureRuleGenerator()

    def plan(self, request: PlanningInput, context: TrustedContext) -> PlanningProposal:
        validate_input(request, context)
        draft = self.generator.generate(request, context)
        proposal = PlanningProposal(
            **draft.model_dump(), decision_id=f"decision-{uuid4()}", trace_id=context.trace_id,
            based_on=proposal_basis(request), completion_policy=context.completion_policy,
            notices=[
                "本地固定规则替身；样例资源不代表真实题库，不调用 LLM 或业务工具",
                "建议需后端重新核验采纳；不表示活动已完成或掌握度已更新",
                *([] if request.learner_snapshot.history_available else ["暂无学习历史，不推断学生能力"]),
            ],
        )
        validate_proposal(request, context, proposal)
        return proposal
