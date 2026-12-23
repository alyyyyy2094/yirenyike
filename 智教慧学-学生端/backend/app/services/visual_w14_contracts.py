"""W14 开放主题验证架构共享接口契约。

纯标准库、零模型调用、零网络、零数据库、零文件写入。只定义版本化教学规格、语义轨迹、
仲裁输入与结果、浏览器动作诊断、故障分类、纠错权限、日志边界、预算与回退口径。
本模块不执行页面、不裁决真实答案，也不替代 W14-A/B/C 的独立实现。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

TEACHING_SPEC_SCHEMA = "visual_teaching_spec.v1"
TEACHING_SPEC_VERSION = 1
SEMANTIC_TRACE_SCHEMA = "visual_semantic_trace.v1"
ARBITRATION_INPUT_SCHEMA = "visual_arbitration_input.v1"
ARBITRATION_SCHEMA = "visual_arbitration.v1"
BROWSER_DIAGNOSTIC_SCHEMA = "visual_browser_diagnostic.v1"
AGENT_FEEDBACK_SCHEMA = "visual_agent_feedback.v1"
EVIDENCE_BATCH_SCHEMA = "visual_w14_evidence.v1"
EVIDENCE_CONSISTENCY_SCHEMA = "visual_w14_evidence_consistency.v1"
FAULT_MATRIX_SCHEMA = "visual_w14_fault_matrix.v1"
EXTERNAL_JUDGE_SCHEMA = "visual_external_judge.v1"

MAX_SPEC_BYTES = 16384
MAX_STATE_BYTES = 8192
MAX_TEXT = 600
MAX_SHORT = 200
MAX_ITEMS = 64

ORIGINS = ("user_confirmed", "textbook", "clarified_default", "illustrative")
ACTION_KINDS = ("mutation", "query", "reset", "advance")
PARAM_KINDS = ("string", "number", "boolean", "enum")
OBSERVABLE_KINDS = ("number", "string", "boolean", "array", "object", "mixed")
COMPARE_MODES = ("exact", "set_equal", "multiset_equal", "relation", "invariant")
OBSERVATION_TIMINGS = ("initial", "after_action", "terminal", "restore", "on_rejection")
EVIDENCE_KINDS = (
    "trusted_oracle",
    "independent_reference",
    "property_check",
    "metamorphic_relation",
    "browser_observation",
    "model_test",
    "historical_regression",
    "none",
)
FAULT_CATEGORIES = (
    "none",
    "page_error",
    "test_error",
    "spec_error",
    "action_path_error",
    "controls_unfinished",
    "shared_error",
    "reference_error",
    "reference_conflict",
    "infrastructure_error",
    "unknown",
)
ARBITRATION_ACTIONS = (
    "accept",
    "repair_page",
    "revise_tests",
    "replan_spec",
    "diagnose_controls",
    "recheck_reference",
    "stop_infrastructure",
    "block",
)
FAULT_ACTIONS = {
    "none": frozenset({"accept"}),
    "page_error": frozenset({"repair_page", "block"}),
    "test_error": frozenset({"revise_tests", "block"}),
    "spec_error": frozenset({"replan_spec", "block"}),
    "action_path_error": frozenset({"diagnose_controls", "repair_page", "block"}),
    "controls_unfinished": frozenset({"diagnose_controls", "repair_page", "block"}),
    "shared_error": frozenset({"block"}),
    "reference_error": frozenset({"recheck_reference", "block"}),
    "reference_conflict": frozenset({"block"}),
    "infrastructure_error": frozenset({"stop_infrastructure", "block"}),
    "unknown": frozenset({"block"}),
}
CORRECTION_PERMISSIONS = {
    "generator": frozenset({"repair_page"}),
    "arbiter": frozenset({"revise_tests", "replan_spec", "block"}),
    "verifier": frozenset({"accept"}),
    "operations": frozenset({"stop_infrastructure", "recheck_reference"}),
}
EQUIVALENCE_CHECKS = (
    "acceptance_ids",
    "action_paths",
    "assertion_fields",
    "types",
    "precision",
    "restore_checkpoints",
)
FORBIDDEN_REVISION_DELTAS = (
    "drop_assertion",
    "widen_comparison",
    "skip_failed_step",
    "replace_input_with_easier",
    "lower_precision",
)
VERSION_PATTERN = re.compile(r"^v[1-9][0-9]{0,2}$", re.ASCII)
TEST_REVISION_STATUSES = ("accepted", "rejected")

BROWSER_STAGES = ("discover", "action", "compare", "restore", "layout", "review")
BROWSER_ACTIONS = ("click", "fill", "select", "advance")
BROWSER_ERROR_CODES = (
    "control_missing",
    "control_duplicate",
    "control_disabled",
    "control_obscured",
    "node_detached",
    "fill_failed",
    "option_missing",
    "action_timeout",
    "script_error",
    "state_missing",
    "observe_timeout",
    "restore_failed",
    "layout_overflow",
    "layout_obscured",
    "clipped",
    "no_visible_change",
    "unknown_error",
)

AGENT_FEEDBACK_REASON_CODES = (
    "continue",
    "budget_exhausted",
    "unknown_evidence",
    "fingerprint_unchanged",
    "repeated_diagnostic",
    "repair_limit",
    "no_effective_change",
)

DEFAULT_BUDGET = {"calls": 16, "tokens": 100000, "repairs": 2}
BUDGET_FALLBACK = {
    "on_budget_exhausted": "stop_preserve_original",
    "on_unknown_evidence": "block",
    "on_spec_conflict": "block",
    "on_unsafe_test_revision": "reject_revision",
    "on_infrastructure_failure": "stop_with_unknown_usage",
    "on_repeat_failure": "stop_without_duplicate_repair",
}
LOG_ALLOWED_FIELDS = frozenset({
    "schema",
    "batch_id",
    "suite",
    "candidate_sha",
    "source",
    "topic",
    "task_id",
    "status",
    "failure_class",
    "fault",
    "action",
    "code",
    "stage",
    "case_index",
    "criterion_id",
    "field_names",
    "width",
    "counts",
    "calls",
    "tokens",
    "unknown_tokens",
    "repairs",
    "supplements",
    "elapsed_ms",
    "digest",
    "spec_version",
    "spec_digest",
    "evidence_kinds",
    "triggered",
    "correct_attribution",
    "misreject",
    "false_release",
    "unknown",
    "cost",
    "total",
    "numerator",
    "denominator",
    "message_code",
})
LOG_FORBIDDEN_FIELDS = frozenset({
    "html",
    "code",
    "dom",
    "snapshot_values",
    "student_text",
    "secret",
    "token_value",
    "prompt",
    "model_output",
    "raw",
    "selector_value",
    "artifact",
    "program",
})
_SAFE_TOKEN = re.compile(r"^[a-z][a-z0-9_]{0,63}$", re.ASCII)
_SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{0,63}$", re.ASCII)
_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,48}$", re.ASCII)
_HEX64 = re.compile(r"^[0-9a-f]{64}$", re.ASCII)


def _fail(message: str) -> None:
    raise ValueError(message)


def _token(value: Any, label: str, pattern: re.Pattern[str] = _SAFE_TOKEN) -> str:
    if type(value) is not str or not pattern.fullmatch(value):
        _fail(f"{label}非法")
    return value


def _text(value: Any, label: str, *, limit: int = MAX_TEXT) -> str:
    if type(value) is not str or not value.strip() or len(value) > limit:
        _fail(f"{label}非法")
    return value


def _bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        _fail(f"{label}必须为布尔值")
    return value


def _int(value: Any, label: str, *, minimum: int = 0, maximum: int = 2**53 - 1) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        _fail(f"{label}非法")
    return value


def _clone_json(value: Any, *, depth: int = 0, max_depth: int = 8) -> Any:
    if depth > max_depth:
        _fail("数据嵌套超过上限")
    if value is None or type(value) in (bool, int, str):
        if type(value) is str and len(value) > 8192:
            _fail("文本超过上限")
        return value
    if type(value) is float:
        if not math.isfinite(value):
            _fail("非法数值")
        return value
    if type(value) is list:
        if len(value) > MAX_ITEMS:
            _fail("数组超过上限")
        return [_clone_json(item, depth=depth + 1, max_depth=max_depth) for item in value]
    if type(value) is dict:
        if len(value) > MAX_ITEMS:
            _fail("对象超过上限")
        result: dict[str, Any] = {}
        for key, item in value.items():
            if type(key) is not str or not key or len(key) > 96:
                _fail("对象键非法")
            result[key] = _clone_json(item, depth=depth + 1, max_depth=max_depth)
        return result
    _fail("不是可安全序列化的 JSON 数据")


def _canonical_bytes(value: Any) -> bytes:
    safe = _clone_json(value)
    try:
        return json.dumps(
            safe, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("数据不能安全序列化") from exc


def _field_list(value: Any, label: str, operands: dict[str, Any], *, allow_empty: bool = False) -> list[str]:
    if type(value) is not list or (not allow_empty and not value) or len(value) > MAX_ITEMS:
        _fail(f"{label}非法")
    result: list[str] = []
    for item in value:
        name = _token(item, label, _FIELD)
        if name not in operands:
            _fail("引用了未声明的可观察字段")
        if name in result:
            _fail("可观察字段重复")
        result.append(name)
    return result


def _validate_observable(name: str, spec: Any) -> None:
    _token(name, "可观察字段名", _FIELD)
    if type(spec) is not dict:
        _fail("可观察字段声明必须为对象")
    allowed = {"kind", "compare", "timing", "item_kind", "nullable", "meaning", "fields"}
    if set(spec) - allowed:
        _fail("可观察字段声明包含未知键")
    if spec.get("kind") not in OBSERVABLE_KINDS:
        _fail("可观察字段类型非法")
    if spec.get("compare") not in COMPARE_MODES:
        _fail("比较关系非法")
    if spec.get("timing") not in OBSERVATION_TIMINGS:
        _fail("观察时点非法")
    if "nullable" in spec:
        _bool(spec["nullable"], "nullable")
    if "meaning" in spec:
        _text(spec["meaning"], "字段说明", limit=MAX_SHORT)
    kind = spec["kind"]
    if "item_kind" in spec and spec["item_kind"] not in OBSERVABLE_KINDS:
        _fail("数组元素类型非法")
    if kind == "array" and "item_kind" not in spec:
        _fail("数组字段缺少 item_kind")
    if "fields" in spec:
        if type(spec["fields"]) is not dict or not spec["fields"] or len(spec["fields"]) > MAX_ITEMS:
            _fail("对象字段声明非法")
        if kind != "object":
            _fail("只有对象字段可以声明嵌套字段")
        for child, child_spec in spec["fields"].items():
            _token(child, "嵌套字段名", _FIELD)
            if type(child_spec) is not dict or set(child_spec) - {"kind", "nullable"}:
                _fail("嵌套字段声明非法")
            if child_spec.get("kind") not in OBSERVABLE_KINDS:
                _fail("嵌套字段类型非法")
            if "nullable" in child_spec:
                _bool(child_spec["nullable"], "nullable")


def _validate_source(source: Any) -> None:
    if type(source) is not dict or set(source) != {"origin", "references"}:
        _fail("规格来源字段不完整")
    if source["origin"] not in ORIGINS:
        _fail("规格来源非法")
    refs = source["references"]
    if type(refs) is not list or len(refs) > 24:
        _fail("规格引用列表非法")
    for item in refs:
        _text(item, "规格引用", limit=MAX_SHORT)


def _validate_semantics(semantics: Any) -> None:
    if type(semantics) is not dict or not 1 <= len(semantics) <= MAX_ITEMS:
        _fail("语义约定必须为非空对象")
    for key, value in semantics.items():
        _token(key, "语义约定键", _FIELD)
        if type(value) in (bool, int, type(None), str):
            if type(value) is str:
                _text(value, "语义约定值", limit=MAX_SHORT)
        elif type(value) is float:
            if not math.isfinite(value):
                _fail("语义约定数值非法")
        elif type(value) is list:
            if len(value) > 16 or any(type(item) is not str or not item.strip() or len(item) > 120
                                      for item in value):
                _fail("语义约定数组非法")
        else:
            _fail("语义约定值只能是标量或短字符串数组")


def _validate_action(action: Any, operands: list[str]) -> str:
    if type(action) is not dict:
        _fail("语义动作必须为对象")
    required = {"name", "kind", "params", "preconditions", "completion"}
    allowed = required | {"rejection"}
    if set(action) - allowed or required - set(action):
        _fail("语义动作字段不完整或含未知键")
    name = _token(action["name"], "动作名")
    if action["kind"] not in ACTION_KINDS:
        _fail("动作类型非法")
    params = action["params"]
    if type(params) is not list or len(params) > 8:
        _fail("动作参数列表非法")
    seen_params = set()
    for param in params:
        if type(param) is not dict:
            _fail("动作参数必须为对象")
        if set(param) - {"name", "kind", "required", "values"} or "name" not in param or "kind" not in param:
            _fail("动作参数字段非法")
        pname = _token(param["name"], "参数名", _FIELD)
        if pname in seen_params:
            _fail("动作参数重复")
        seen_params.add(pname)
        if param["kind"] not in PARAM_KINDS:
            _fail("参数类型非法")
        if "required" in param:
            _bool(param["required"], "required")
        if param["kind"] == "enum":
            values = param.get("values")
            if (type(values) is not list or not values or len(values) > 16
                    or any(type(item) is not str or not item.strip() or len(item) > 120 for item in values)):
                _fail("枚举参数取值非法")
        elif "values" in param:
            _fail("只有枚举参数可以声明取值")
    preconditions = action["preconditions"]
    if type(preconditions) is not list or len(preconditions) > 8:
        _fail("前置条件列表非法")
    for item in preconditions:
        _text(item, "前置条件", limit=MAX_SHORT)
    completion = action["completion"]
    if type(completion) is not dict or set(completion) != {"timing", "observables"}:
        _fail("完成时点声明非法")
    if completion["timing"] not in OBSERVATION_TIMINGS:
        _fail("完成时点取值非法")
    _field_list(completion["observables"], "完成时可观察字段", {item: True for item in operands})
    if "rejection" in action:
        rejection = action["rejection"]
        if type(rejection) is not dict:
            _fail("拒绝语义必须为对象")
        if set(rejection) - {"preserves_state", "feedback_required", "observables"}:
            _fail("拒绝语义包含未知键")
        _bool(rejection.get("preserves_state"), "rejection.preserves_state")
        if "feedback_required" in rejection:
            _bool(rejection["feedback_required"], "rejection.feedback_required")
        if "observables" in rejection:
            _field_list(rejection["observables"], "拒绝时可观察字段",
                        {item: True for item in operands}, allow_empty=True)
    return name


def validate_teaching_spec(spec: Any) -> None:
    """校验版本化 TeachingSpec；非法输入抛 ValueError，异常不含输入原文。"""
    if type(spec) is not dict:
        _fail("教学规格必须为对象")
    required = {
        "schema", "spec_version", "topic", "source", "semantics",
        "initial_state", "actions", "observables",
    }
    optional = {"invariants", "acceptance", "presentation", "compatibility"}
    if set(spec) - (required | optional) or required - set(spec):
        _fail("教学规格字段不完整或含未知键")
    if spec["schema"] != TEACHING_SPEC_SCHEMA:
        _fail("教学规格 schema 非法")
    if type(spec["spec_version"]) is not int or spec["spec_version"] != TEACHING_SPEC_VERSION:
        _fail("教学规格版本非法")
    _token(spec["topic"], "主题", _SAFE_ID)
    if len(_canonical_bytes(spec)) > MAX_SPEC_BYTES:
        _fail("教学规格过大")
    _validate_source(spec["source"])
    _validate_semantics(spec["semantics"])

    observables = spec["observables"]
    if type(observables) is not dict or not 1 <= len(observables) <= MAX_ITEMS:
        _fail("可观察字段必须为非空对象")
    for name, declaration in observables.items():
        _validate_observable(name, declaration)
    initial = spec["initial_state"]
    if type(initial) is not dict or len(initial) > MAX_ITEMS:
        _fail("初始状态必须为对象")
    for key, value in initial.items():
        if key not in observables:
            _fail("初始状态包含未声明字段")
        _clone_json(value, max_depth=6)
    for name, declaration in observables.items():
        if declaration["timing"] == "initial" and name not in initial:
            _fail("缺少初始可观察字段")
    if len(_canonical_bytes(initial)) > MAX_STATE_BYTES:
        _fail("初始状态过大")

    operands = list(observables)
    actions = spec["actions"]
    if type(actions) is not list or not 1 <= len(actions) <= 32:
        _fail("语义动作列表非法")
    names = set()
    for action in actions:
        name = _validate_action(action, operands)
        if name in names:
            _fail("动作名重复")
        names.add(name)

    if "invariants" in spec:
        invariants = spec["invariants"]
        if type(invariants) is not list or len(invariants) > 32:
            _fail("不变量列表非法")
        ids = set()
        for item in invariants:
            if type(item) is not dict or set(item) - {"id", "check", "observables"} or "id" not in item or "observables" not in item:
                _fail("不变量声明非法")
            ident = _token(item["id"], "不变量标识")
            if ident in ids:
                _fail("不变量标识重复")
            ids.add(ident)
            _field_list(item["observables"], "不变量字段", {name: True for name in operands})
            if "check" in item:
                _text(item["check"], "不变量说明", limit=MAX_SHORT)

    if "acceptance" in spec:
        acceptance = spec["acceptance"]
        if type(acceptance) is not list or not 1 <= len(acceptance) <= 8:
            _fail("验收列表非法")
        ids = set()
        for item in acceptance:
            if type(item) is not dict or set(item) != {"id", "check", "observables"}:
                _fail("验收声明字段非法")
            ident = _token(item["id"], "验收编号", _SAFE_ID)
            if ident in ids:
                _fail("验收编号重复")
            ids.add(ident)
            _text(item["check"], "验收条件")
            _field_list(item["observables"], "验收字段", {name: True for name in operands})

    if "presentation" in spec:
        presentation = spec["presentation"]
        if type(presentation) is not dict or len(_canonical_bytes(presentation)) > 4096:
            _fail("呈现约定非法")
        _clone_json(presentation, max_depth=4)
    if "compatibility" in spec:
        compat = spec["compatibility"]
        if type(compat) is not dict or set(compat) - {"previous_spec_digest", "state_schema"}:
            _fail("兼容声明非法")
        if "previous_spec_digest" in compat and compat["previous_spec_digest"] is not None:
            if type(compat["previous_spec_digest"]) is not str or not _HEX64.fullmatch(compat["previous_spec_digest"]):
                _fail("previous_spec_digest 非法")
        if "state_schema" in compat:
            _token(compat["state_schema"], "state_schema", _SAFE_ID)


def teaching_spec_digest(spec: Any) -> str:
    validate_teaching_spec(spec)
    return hashlib.sha256(_canonical_bytes(spec)).hexdigest()


def _validate_test_revision(value: Any, *, require_safe: bool = True) -> None:
    if type(value) is not dict:
        _fail("测试纠错版本必须为对象")
    expected = {
        "from_version", "to_version", "independent",
        "assertions_preserved", "equiv_checks", "status",
    }
    if set(value) != expected:
        _fail("测试纠错版本字段不完整或含未知键")
    for key in ("from_version", "to_version"):
        if type(value[key]) is not str or not VERSION_PATTERN.fullmatch(value[key]):
            _fail("测试纠错版本号非法")
    if value["from_version"] == value["to_version"]:
        _fail("测试纠错版本号未变化")
    _bool(value["independent"], "independent")
    _bool(value["assertions_preserved"], "assertions_preserved")
    if value["status"] not in TEST_REVISION_STATUSES:
        _fail("测试纠错状态非法")
    checks = value["equiv_checks"]
    if type(checks) is not list or len(checks) > len(EQUIVALENCE_CHECKS):
        _fail("纠错等价检查列表非法")
    for item in checks:
        if type(item) is not str or item not in EQUIVALENCE_CHECKS or checks.count(item) != 1:
            _fail("纠错等价检查取值非法")
    if require_safe and value["status"] == "accepted":
        if (not value["independent"] or not value["assertions_preserved"]
                or set(checks) != set(EQUIVALENCE_CHECKS)):
            _fail("测试纠错版本未满足安全等价要求")


def validate_arbitration_result(result: Any) -> None:
    """校验仲裁结果；严格拒绝不安全放行和不完整纠错版本。"""
    if type(result) is not dict:
        _fail("仲裁结果必须为对象")
    expected = {"schema", "fault", "action", "basis", "reason_code", "test_revision"}
    if set(result) != expected:
        _fail("仲裁结果字段不完整或含未知键")
    if result["schema"] != ARBITRATION_SCHEMA:
        _fail("仲裁结果 schema 非法")
    fault = result["fault"]
    action = result["action"]
    if fault not in FAULT_CATEGORIES:
        _fail("故障分类非法")
    if action not in ARBITRATION_ACTIONS:
        _fail("仲裁动作非法")
    if action not in FAULT_ACTIONS[fault]:
        _fail("故障分类与仲裁动作不一致")
    _token(result["reason_code"], "原因码")
    basis = result["basis"]
    if type(basis) is not list or not 1 <= len(basis) <= 8:
        _fail("证据依据列表非法")
    for item in basis:
        if type(item) is not str or item not in EVIDENCE_KINDS or item == "none" or basis.count(item) != 1:
            _fail("证据依据取值非法")
    revision = result["test_revision"]
    if revision is not None:
        _validate_test_revision(revision)
    if action == "revise_tests":
        if revision is None or revision["status"] != "accepted":
            _fail("测试纠错动作缺少已接受的新版本")
    elif revision is not None and revision["status"] == "accepted":
        _fail("只有测试纠错动作可以接受新版本")


def validate_arbitration_input(observation: Any) -> None:
    """校验仲裁输入；任一证据为 None 表示未知，未知不得当作通过。"""
    if type(observation) is not dict:
        _fail("仲裁输入必须为对象")
    expected = {
        "schema", "page_matches_test", "reference_matches_test", "reference_matches_page",
        "invariant_holds", "control_completed", "spec_valid",
        "metamorphic_relation", "http_status", "test_revision_proposal",
    }
    if set(observation) != expected:
        _fail("仲裁输入字段不完整或含未知键")
    if observation["schema"] != ARBITRATION_INPUT_SCHEMA:
        _fail("仲裁输入 schema 非法")
    for key in ("page_matches_test", "reference_matches_test", "reference_matches_page",
                "invariant_holds", "control_completed", "spec_valid"):
        value = observation[key]
        if value is not None and type(value) is not bool:
            _fail("仲裁输入布尔字段非法")
    relation = observation["metamorphic_relation"]
    if relation not in (None, "satisfied", "violated", "not_applicable"):
        _fail("变形关系取值非法")
    status = observation["http_status"]
    if status is not None:
        _int(status, "http_status", minimum=100, maximum=599)
    proposal = observation["test_revision_proposal"]
    if proposal is not None:
        # 输入中的纠错提案允许结构完整但不安全，由仲裁者拒绝；结果校验才强制安全等价。
        _validate_test_revision(proposal, require_safe=False)


def validate_semantic_trace(trace: Any, spec: Any | None = None) -> None:
    """校验独立状态模型轨迹；轨迹不得包含原始 HTML、DOM 或模型文本。"""
    if type(trace) is not dict:
        _fail("语义轨迹必须为对象")
    expected = {"schema", "spec_digest", "initial_state", "steps", "terminal_state"}
    optional = {"violations"}
    if set(trace) - (expected | optional) or expected - set(trace):
        _fail("语义轨迹字段不完整或含未知键")
    if trace["schema"] != SEMANTIC_TRACE_SCHEMA:
        _fail("语义轨迹 schema 非法")
    if type(trace["spec_digest"]) is not str or not _HEX64.fullmatch(trace["spec_digest"]):
        _fail("spec_digest 非法")
    if spec is not None and teaching_spec_digest(spec) != trace["spec_digest"]:
        _fail("语义轨迹规格摘要不一致")
    for key in ("initial_state", "terminal_state"):
        if type(trace[key]) is not dict or len(_canonical_bytes(trace[key])) > MAX_STATE_BYTES:
            _fail("语义轨迹状态非法")
    steps = trace["steps"]
    if type(steps) is not list or len(steps) > 128:
        _fail("语义轨迹步骤非法")
    for position, step in enumerate(steps, 1):
        if type(step) is not dict or set(step) != {"index", "action", "args", "accepted", "state", "observables"}:
            _fail("语义轨迹步骤字段非法")
        if type(step["index"]) is not int or step["index"] != position:
            _fail("语义轨迹步骤序号非法")
        _token(step["action"], "轨迹动作名")
        if type(step["args"]) is not dict:
            _fail("轨迹动作参数非法")
        _bool(step["accepted"], "accepted")
        if type(step["state"]) is not dict or type(step["observables"]) is not dict:
            _fail("轨迹状态或可观察字段非法")
        if len(_canonical_bytes(step["state"])) > MAX_STATE_BYTES:
            _fail("轨迹状态过大")
    if "violations" in trace:
        violations = trace["violations"]
        if type(violations) is not list or len(violations) > 32:
            _fail("轨迹违规列表非法")
        for item in violations:
            if type(item) is not dict or set(item) != {"code", "step"}:
                _fail("轨迹违规项非法")
            _token(item["code"], "轨迹违规码")
            if item["step"] is not None:
                _int(item["step"], "违规步骤", minimum=1, maximum=128)


def validate_browser_diagnostic(diagnostic: Any) -> None:
    """校验脱敏浏览器动作诊断。"""
    if type(diagnostic) is not dict:
        _fail("浏览器诊断必须为对象")
    expected = {
        "schema", "code", "stage", "step_index", "control_index",
        "action", "first_divergence", "snapshot_consistent", "retryable",
    }
    if set(diagnostic) != expected:
        _fail("浏览器诊断字段不完整或含未知键")
    if diagnostic["schema"] != BROWSER_DIAGNOSTIC_SCHEMA:
        _fail("浏览器诊断 schema 非法")
    if diagnostic["code"] not in BROWSER_ERROR_CODES:
        _fail("浏览器错误码非法")
    if diagnostic["stage"] not in BROWSER_STAGES:
        _fail("浏览器诊断阶段非法")
    for key in ("step_index", "control_index"):
        value = diagnostic[key]
        if value is not None:
            _int(value, key, maximum=2**31 - 1)
    action = diagnostic["action"]
    if action is not None and action not in BROWSER_ACTIONS:
        _fail("浏览器动作类型非法")
    _bool(diagnostic["first_divergence"], "first_divergence")
    if diagnostic["snapshot_consistent"] is not None:
        _bool(diagnostic["snapshot_consistent"], "snapshot_consistent")
    _bool(diagnostic["retryable"], "retryable")


def validate_agent_feedback(feedback: Any) -> None:
    """校验 W14 Agent 停止反馈；停止结论必须与原因码一致，字段固定不夹带原文。"""
    if type(feedback) is not dict:
        _fail("Agent 反馈必须为对象")
    expected = {
        "schema", "step_index", "code", "stage", "first_divergence",
        "snapshot_consistent", "previous_fingerprint_changed", "fingerprint_changed",
        "repeated_diagnostic_count", "attempt_count", "remaining", "stop", "reason_code",
    }
    if set(feedback) != expected:
        _fail("Agent 反馈字段不完整或含未知键")
    if feedback["schema"] != AGENT_FEEDBACK_SCHEMA:
        _fail("Agent 反馈 schema 非法")
    if feedback["step_index"] is not None:
        _int(feedback["step_index"], "反馈步骤", maximum=2**31 - 1)
    if feedback["code"] not in BROWSER_ERROR_CODES:
        _fail("Agent 反馈错误码非法")
    if feedback["stage"] not in BROWSER_STAGES:
        _fail("Agent 反馈阶段非法")
    _bool(feedback["first_divergence"], "first_divergence")
    for key in ("snapshot_consistent", "previous_fingerprint_changed", "fingerprint_changed"):
        if feedback[key] is not None:
            _bool(feedback[key], key)
    for key in ("repeated_diagnostic_count", "attempt_count"):
        _int(feedback[key], key, maximum=2**31 - 1)
    remaining = feedback["remaining"]
    if type(remaining) is not dict or set(remaining) != {"calls", "tokens", "repairs"}:
        _fail("Agent 反馈剩余额度非法")
    for key, value in remaining.items():
        if value is not None:
            _int(value, "反馈剩余额度", maximum=2**31 - 1)
    _bool(feedback["stop"], "stop")
    reason = feedback["reason_code"]
    if reason not in AGENT_FEEDBACK_REASON_CODES:
        _fail("Agent 反馈停止原因非法")
    if feedback["stop"] and reason == "continue":
        _fail("Agent 反馈停止状态与原因矛盾")
    if not feedback["stop"] and reason != "continue":
        _fail("Agent 反馈停止状态与原因矛盾")


def validate_log_record(record: Any) -> None:
    """校验脱敏日志行：仅白名单键、标量或有界标量数组，不得夹带原文。"""
    if type(record) is not dict:
        _fail("日志行必须为对象")
    keys = set(record)
    if keys & LOG_FORBIDDEN_FIELDS:
        _fail("日志包含禁止字段")
    if keys - LOG_ALLOWED_FIELDS:
        _fail("日志字段不在白名单")
    for key, value in record.items():
        if value is None or type(value) in (bool, int):
            continue
        if type(value) is str:
            if len(value) > 256 or "\x00" in value:
                _fail("日志字符串非法")
            continue
        if type(value) is list:
            if len(value) > 32:
                _fail("日志数组过长")
            for item in value:
                if item is None or type(item) in (bool, int):
                    continue
                if type(item) is str and len(item) <= 128 and "\x00" not in item:
                    continue
                _fail("日志数组项非法")
            continue
        _fail("日志字段值类型非法")


def permitted_actions(role: str) -> tuple[str, ...]:
    if role not in CORRECTION_PERMISSIONS:
        _fail("纠错角色非法")
    return tuple(sorted(CORRECTION_PERMISSIONS[role]))
