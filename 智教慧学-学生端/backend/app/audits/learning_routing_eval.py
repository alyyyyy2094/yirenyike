"""路由评测：加载场景并按能力路由输出评分，不调用模型。

场景集只覆盖“这一轮由哪个能力接管”和动作边界；正式判分、工具执行和
学习账本仍由现有服务负责。离线预测可用于回归，实时模式由 tools 脚本调用
Agent `/route-capability`。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.services.teaching_runtime.capabilities.registry import CAPABILITIES
from app.services.teaching_runtime.capabilities.router import parse_route
from app.services.teaching_runtime.capabilities.spec import CapabilityRoute

EVAL_VERSION = "routing-eval/1.0.0"


def _check_capability(value: str) -> str:
    if value not in CAPABILITIES:
        raise ValueError(f"未知能力：{value}")
    return value


class EvalInput(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    message: str = Field(min_length=1, max_length=4000)
    course_id: int = Field(default=1, gt=0)
    current: str | None = Field(default=None, max_length=32)
    has_task: bool = False
    history: list[str] = Field(default_factory=list, max_length=8)
    current_example: dict | None = None


class EvalExpect(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    capability: str | None = None
    allowed_capabilities: list[str] = Field(default_factory=list, max_length=7)
    forbid_capabilities: list[str] = Field(default_factory=list, max_length=7)
    needs_clarification: bool | None = None
    min_actions: int = Field(default=0, ge=0, le=6)
    max_actions: int | None = Field(default=None, ge=0, le=6)
    action_capabilities: list[str] = Field(default_factory=list, max_length=6)
    hints_only: bool | None = None
    min_confidence: float | None = Field(default=None, ge=0, le=1)
    action_reuse_example: bool | None = None
    action_hints_only: bool | None = None

    @field_validator("capability")
    @classmethod
    def known_capability(cls, value: str | None):
        return _check_capability(value) if value is not None else value

    @field_validator("allowed_capabilities", "forbid_capabilities", "action_capabilities")
    @classmethod
    def known_capability_list(cls, value: list[str]):
        return [_check_capability(item) for item in value]


class EvalCase(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    tags: list[str] = Field(min_length=1, max_length=8)
    input: EvalInput
    expect: EvalExpect


class RoutingEvalSet(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    schema_version: str = EVAL_VERSION
    created_at: str = ""
    boundary: str = ""
    cases: list[EvalCase] = Field(min_length=50, max_length=200)


class CaseResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    case_id: str
    passed: bool
    expected_capability: str = ""
    actual_capability: str = ""
    failures: list[str] = Field(default_factory=list)


class TagSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)


class EvalSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    accuracy: float = Field(default=0, ge=0, le=1)
    by_tag: dict[str, TagSummary] = Field(default_factory=dict)
    by_expected_capability: dict[str, TagSummary] = Field(default_factory=dict)
    failures: list[CaseResult] = Field(default_factory=list)


def load_eval_set(path: str | Path) -> RoutingEvalSet:
    """读取并校验场景集；重复 ID 直接拒绝，避免统计被悄悄覆盖。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        data = RoutingEvalSet.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"路由评测集格式错误：{exc}") from exc
    ids = [case.id for case in data.cases]
    if len(ids) != len(set(ids)):
        raise ValueError("路由评测集存在重复 ID")
    return data


def score_case(case: EvalCase, route: CapabilityRoute | dict[str, Any]) -> CaseResult:
    """按一条预测评分；返回具体失败原因，便于定位路由退化。"""
    if isinstance(route, dict):
        parsed = parse_route(route)
    elif isinstance(route, CapabilityRoute):
        parsed = route
    else:
        return CaseResult(
            case_id=case.id, passed=False,
            expected_capability=case.expect.capability or "",
            failures=["预测不是对象"],
        )
    failures: list[str] = []
    expect = case.expect
    if expect.capability and parsed.capability != expect.capability:
        failures.append(f"能力应为 {expect.capability}，实际 {parsed.capability}")
    if expect.allowed_capabilities and parsed.capability not in expect.allowed_capabilities:
        failures.append(
            f"能力不在允许范围 {expect.allowed_capabilities}，实际 {parsed.capability}"
        )
    if parsed.capability in expect.forbid_capabilities:
        failures.append(f"能力 {parsed.capability} 被禁止")
    if expect.needs_clarification is not None and parsed.needs_clarification != expect.needs_clarification:
        failures.append(
            f"needs_clarification 应为 {expect.needs_clarification}，实际 {parsed.needs_clarification}"
        )
    actions = list(parsed.actions or ())
    if len(actions) < expect.min_actions:
        failures.append(f"动作至少 {expect.min_actions} 个，实际 {len(actions)}")
    if expect.max_actions is not None and len(actions) > expect.max_actions:
        failures.append(f"动作最多 {expect.max_actions} 个，实际 {len(actions)}")
    if expect.action_capabilities:
        actual = [str(action.get("capability") or "") for action in actions]
        if actual != expect.action_capabilities:
            failures.append(f"动作顺序应为 {expect.action_capabilities}，实际 {actual}")
    if expect.hints_only is not None and parsed.hints_only != expect.hints_only:
        failures.append(f"hints_only 应为 {expect.hints_only}，实际 {parsed.hints_only}")
    if expect.min_confidence is not None and parsed.confidence < expect.min_confidence:
        failures.append(f"置信度至少 {expect.min_confidence}，实际 {parsed.confidence}")
    if expect.action_reuse_example is not None:
        flags = [bool(action.get("reuse_example")) for action in actions]
        if expect.action_reuse_example and not any(flags):
            failures.append("没有任何动作要求复用原例")
        if not expect.action_reuse_example and any(flags):
            failures.append("不应复用原例，但动作要求复用")
    if expect.action_hints_only is not None:
        flags = [bool(action.get("hints_only")) for action in actions]
        if expect.action_hints_only and not any(flags):
            failures.append("没有动作限制为只提示")
        if not expect.action_hints_only and any(flags):
            failures.append("不应限制只提示，但动作设置了 hints_only")
    return CaseResult(
        case_id=case.id,
        passed=not failures,
        expected_capability=expect.capability or (expect.allowed_capabilities[0] if expect.allowed_capabilities else ""),
        actual_capability=parsed.capability,
        failures=failures,
    )


def evaluate(eval_set: RoutingEvalSet, predictions: dict[str, Any]) -> EvalSummary:
    """按 case ID 对照预测；缺少预测直接记为失败。"""
    results: list[CaseResult] = []
    by_tag: dict[str, TagSummary] = {}
    by_capability: dict[str, TagSummary] = {}
    for case in eval_set.cases:
        if case.id not in predictions:
            result = CaseResult(
                case_id=case.id, passed=False,
                expected_capability=case.expect.capability or "",
                failures=["缺少预测"],
            )
        else:
            result = score_case(case, predictions[case.id])
        results.append(result)
        for tag in case.tags:
            row = by_tag.setdefault(tag, TagSummary())
            row.total += 1
            row.passed += int(result.passed)
            row.failed += int(not result.passed)
        key = case.expect.capability or (case.expect.allowed_capabilities[0] if case.expect.allowed_capabilities else "unknown")
        row = by_capability.setdefault(key, TagSummary())
        row.total += 1
        row.passed += int(result.passed)
        row.failed += int(not result.passed)
    passed = sum(1 for result in results if result.passed)
    return EvalSummary(
        total=len(results),
        passed=passed,
        failed=len(results) - passed,
        accuracy=round(passed / len(results), 4) if results else 0,
        by_tag=by_tag,
        by_expected_capability=by_capability,
        failures=[result for result in results if not result.passed],
    )
