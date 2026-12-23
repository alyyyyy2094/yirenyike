"""W14 最小闭环原型：用共享 TeachingSpec + 确定性浏览器用例替换旧多阶段模型测试链。

路径：一次 compose（可选一次 repair）→ 确定性控件协议用例 → 浏览器观测 → W14-A/B 仲裁。
零付费 replay 只用固定模型替身与合成浏览器，不调用真实模型、网络或容器。
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from app.services.visual_experiment_contract import bind_initial_snapshot, validate_experiment_contract
from tools import visual_w14_paid_manifest as manifest_tool
from tools import visual_w14_topics as topics

SCHEMA = "visual_w14_minimal_loop.v1"
SMOKE_SCHEMA = "visual_w14_minimal_smoke_manifest.v1"
SMOKE_RUN_SCHEMA = "visual_w14_minimal_smoke_run.v1"
SMOKE_PATH = manifest_tool.FIXTURE_PATH.with_name("minimal_loop_smoke_manifest.json")
CONTROL_PROTOCOL = "w14_controls_v1"
REPAIR_LIMIT = 1
MAX_BROWSER_CASE_STEPS = 24
SMOKE_TASK_BUDGET = {"calls": 2, "tokens": 60000, "repairs": 1}
SMOKE_BATCH_BUDGET = {"tasks": 4, "calls": 8, "tokens": 240000}
REPLAY_FAILURE_MODES = (
    "control_missing", "control_disabled", "fragment_rejected", "expected_mismatch",
)
_PAGE_FAILURE_CODES = frozenset({
    "control_missing", "control_duplicate", "control_disabled", "control_obscured",
    "node_detached", "fill_failed", "option_missing", "action_timeout", "script_error",
    "state_missing", "restore_failed", "layout_overflow", "layout_obscured",
    "clipped", "no_visible_change",
})
_ERROR_FAILURE_CODES = {
    "控件不可用": "control_missing",
    "控件被遮挡": "control_obscured",
    "操作未完成": "fill_failed",
    "未抵达终态": "action_timeout",
    "快照缺失或不符合宿主协议": "state_missing",
    "交互缺少真实变化": "no_visible_change",
}
_PAGE_FAILURE_INSTRUCTIONS = {
    "control_missing": "按 W14 控件协议补齐缺失的动作按钮或参数输入框：按钮 id=\"w14_<动作名>\"，参数输入 id=\"w14_<动作名>_<参数名>\"；动作名与参数名逐字使用 data.slot.required_actions 与 data.intent.convention 列出的名称。",
    "control_duplicate": "同一协议控件 id 不得重复；每个动作按钮与参数输入各出现一次，动作名和参数名逐字使用。",
    "control_disabled": "协议控件必须可见且可点击：拒绝操作也保持按钮可点击，在当前视口提示拒绝原因并保持原状态。",
    "control_obscured": "协议控件不得被其他元素遮挡，窄屏与桌面均保持可点击。",
    "node_detached": "动作执行后不得替换或移除协议控件节点，保持 #w14_* 控件稳定存在。",
    "fill_failed": "参数输入框必须可写入并读取当前值；枚举参数也使用 input，按字符串读入后再转换。",
    "option_missing": "动作所需选项缺失：补齐对应输入控件并按参数名读取当前值。",
    "action_timeout": "动作触发后应立即完成状态更新并上报快照，不得等待定时器或未完成流程。",
    "script_error": "页面脚本不得抛出初始化或运行异常；检查事件绑定、作用域与 LearningUI.stateChanged 调用。",
    "state_missing": "每次操作后立即调用 LearningUI.stateChanged(完整快照)，顶层字段严格使用 data.context.experiment_contract.snapshot_fields 声明的字段。",
    "restore_failed": "保持 LearningUI.on(\"restore\") 恢复全部状态字段并重新上报完整快照。",
    "layout_overflow": "修复横向溢出，确保窄屏与桌面均无横向滚动。",
    "layout_obscured": "修复控件被遮挡的问题，确保协议控件在当前视口可见可点。",
    "clipped": "修复文本或控件被裁切的问题，确保关键操作与反馈可见。",
    "no_visible_change": "操作必须产生真实状态变化并在操作控件附近持续显示反馈，不得仅改变无关样式。",
}
_FRAGMENT_CODES = frozenset({"document", "tag", "resource", "size", "api", "external", "global"})
_FRAGMENT_INSTRUCTIONS = {
    "document": "制品不得包含文档声明（如 <!DOCTYPE>），只返回自足 HTML 片段。",
    "tag": "禁止 html/head/body/meta/base/a/area/frame/portal/link/iframe/object/embed/form 标签，改用本地 div/button/input/select/svg/canvas。",
    "resource": "禁止外部 src/href/xlink:href/srcset/action/formaction/ping 属性；图片仅允许 data:image/png; 或 data:image/jpeg:。",
    "size": "制品必须非空且 UTF-8 编码不超过 65536 字节。",
    "api": "禁止受限动态接口与外部调用，改用本地安全实现。",
    "external": "禁止外链和外部资源，只使用页面内本地实现。",
    "global": "禁止 eval/Function/location/parent/top/opener/postMessage 等动态或跨窗接口。",
}
_DEFAULT_PROTOCOL_INSTRUCTION = (
    "按 W14 控件协议补齐所有 #w14_<动作名> 按钮与 #w14_<动作名>_<参数名> 输入框，"
    "点击时读取参数输入执行动作，并在初始与每次操作后立即上报完整快照。"
)
_DEFAULT_FRAGMENT_INSTRUCTION = (
    "仅使用本地安全 HTML/JS 片段，移除违规标签、外部资源、文档声明和动态执行接口，"
    "保留教学操作与快照字段。"
)


def _plan_hash(plan: dict[str, Any]) -> str:
    raw = json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _control_actions(topic: dict[str, Any]) -> list[dict[str, Any]]:
    actions = []
    for action in topic["spec"]["actions"]:
        name = action["name"]
        params = [param["name"] for param in action["params"]]
        actions.append({
            "action": name,
            "params": params,
            "button": f"w14_{name}",
            "inputs": [f"w14_{name}_{param}" for param in params],
        })
    return actions


def _compose_request(topic: dict[str, Any], contract: dict[str, Any], student_id: int) -> dict[str, Any]:
    actions = _control_actions(topic)
    required_actions = []
    action_summary = []
    for item in actions:
        action_summary.append(
            f"{item['action']}(" + ",".join(item["params"]) + ")"
        )
        if item["params"]:
            arg_ids = "、".join(f"#w14_{item['action']}_{param}" for param in item["params"])
            required_actions.append(f"按钮 #w14_{item['action']}，参数输入 {arg_ids}")
        else:
            required_actions.append(f"按钮 #w14_{item['action']}，无参数")
    intention_text = (
        "按冻结题面与 W14 控件协议：#w14_<动作名> 为动作按钮，#w14_<动作名>_<参数名> 为参数输入框。"
        "动作：" + "、".join(action_summary)
    )
    intent = {
        "goal": topic["topic"], "required": ["实现冻结题面与可观察快照"],
        "excluded": [], "data_policy": "exact", "givens": [],
        "convention": intention_text, "assumptions": [], "supersedes": [],
    }
    slot = {
        "id": "w14_slot", "section_id": "main", "delivery": "canvas",
        "form": topic["topic"], "required_actions": required_actions,
        "acceptance": [{"id": "w14_accept", "check": "满足冻结规格与语义用例"}],
        "evidence_refs": [], "state_schema": "custom", "risk": "low",
    }
    plan = {"needed": True, "dominance": "ui", "slots": [slot], "clarification": ""}
    return {
        "student_id": str(student_id),
        "instruction": topic["prompt"],
        "source": {"kind": "workspace"},
        "mode": "explicit",
        "context": {
            "original": topic["prompt"],
            "experiment_contract": bind_initial_snapshot(topic["spec"], contract),
            "experiment_control_protocol": CONTROL_PROTOCOL,
        },
        "intent": intent,
        "slot": slot,
        "plan_hash": _plan_hash(plan),
    }


def build_browser_cases(topic: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    """从冻结语义动作生成固定 #w14_* 控件用例；期望由 TeachingSpec 独立计算。"""
    from app.services import visual_teaching_spec

    spec = topic["spec"]
    fixture_cases = {item["name"]: item for item in topic["semantic_cases"]}
    action_specs = {item["name"]: item for item in spec["actions"]}
    allowed = set(contract["allowed_expected_fields"])
    names = [item["name"] for item in contract["semantic_cases"]]
    cases: list[dict[str, Any]] = []
    for name in names:
        frozen = fixture_cases[name]
        actions = copy.deepcopy(frozen["actions"])
        steps: list[dict[str, Any]] = []
        for action in actions:
            action_name = action["action"]
            if action_name not in action_specs:
                raise ValueError("语义动作未在规格声明")
            for param in action_specs[action_name]["params"]:
                cost = param["name"]
                if cost in action.get("args", {}):
                    steps.append({
                        "action": "fill",
                        "selector": f"#w14_{action_name}_{cost}",
                        "value": str(action["args"][cost]),
                    })
            steps.append({"action": "click", "selector": f"#w14_{action_name}"})
        if not 1 <= len(steps) <= MAX_BROWSER_CASE_STEPS:
            raise ValueError("最小闭环浏览器步数超限")
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
        terminal = trace["terminal_state"]
        expected = {
            key: copy.deepcopy(terminal[key])
            for key in frozen["expected"]
            if key in allowed and key in terminal
        }
        if not expected:
            raise ValueError("语义用例无可断言字段")
        cases.append({"name": name, "steps": steps, "expected": expected})
    return cases


def _rows_pass(rows: Any, cases: list[dict[str, Any]]) -> bool:
    if type(rows) is not list or len(rows) != 4 * len(cases):
        return False
    by_name = {case["name"] for case in cases}
    for row in rows:
        if type(row) is not dict:
            return False
        if row.get("name") not in by_name:
            return False
        if row.get("ok") is not True or row.get("matched") is False:
            return False
        if row.get("mismatches"):
            return False
    return True


def _same_json(left: Any, right: Any) -> bool:
    try:
        return json.dumps(
            left, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ) == json.dumps(
            right, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
    except (TypeError, ValueError):
        return False


def _row_failure_diagnostic(row: Any) -> str | None:
    if type(row) is not dict:
        return None
    from app.services import visual_w14_contracts as contracts

    candidates = []
    if isinstance(row.get("diagnostic"), dict):
        candidates.append(row["diagnostic"])
    if isinstance(row.get("diagnostics"), list):
        candidates.extend(item for item in row["diagnostics"] if isinstance(item, dict))
    for candidate in candidates:
        try:
            contracts.validate_browser_diagnostic(candidate)
        except ValueError:
            continue
        code = candidate["code"]
        return code if code in _PAGE_FAILURE_CODES else None
    return None


def _protocol_failure_code(rows: Any) -> str | None:
    """只把浏览器可安全归因的确定性页面失败映射为固定码；未知或混合证据返回 None。"""
    if type(rows) is not list or not rows:
        return None
    codes: list[str] = []
    saw_failure = False
    for row in rows:
        if type(row) is not dict:
            return None
        mismatches = row.get("mismatches") if isinstance(row.get("mismatches"), list) else []
        if row.get("ok") is True and row.get("matched") is not False and not mismatches:
            continue
        saw_failure = True
        diagnostic = _row_failure_diagnostic(row)
        if diagnostic is not None:
            codes.append(diagnostic)
            continue
        layout = row.get("layout") if isinstance(row.get("layout"), dict) else {}
        if layout.get("overflow") is True:
            codes.append("layout_overflow")
            continue
        if layout.get("obscured"):
            codes.append("layout_obscured")
            continue
        if layout.get("clipped"):
            codes.append("clipped")
            continue
        error_code = None
        for mismatch in mismatches:
            if type(mismatch) is not dict:
                return None
            if any(key in mismatch for key in ("key", "expected", "actual")):
                return None
            error = mismatch.get("error")
            if not isinstance(error, str) or error not in _ERROR_FAILURE_CODES:
                return None
            candidate = _ERROR_FAILURE_CODES[error]
            if error_code is None:
                error_code = candidate
            elif error_code != candidate:
                return None
        if error_code is None:
            return None
        codes.append(error_code)
    if not saw_failure or not codes:
        return None
    return codes[0]


def _deterministic_mismatch_code(rows: Any, cases: list[dict[str, Any]]) -> str | None:
    """确定性用例的显式预期差异可由已验证参考映射为页面错误，不依赖完整值回显。"""
    if type(rows) is not list or len(rows) != 4 * len(cases):
        return None
    by_name = {case["name"]: case for case in cases}
    widths = {960, 360, 390, 768}
    saw_failure = False
    for row in rows:
        if type(row) is not dict:
            return None
        case = by_name.get(row.get("name"))
        if case is None or row.get("width") not in widths or type(row.get("ok")) is not bool:
            return None
        mismatches = row.get("mismatches") if isinstance(row.get("mismatches"), list) else []
        if row.get("ok") is True and row.get("matched") is not False and not mismatches:
            continue
        if row.get("matched") is not False or not mismatches:
            return None
        valid = False
        for diff in mismatches:
            if type(diff) is not dict:
                return None
            key = diff.get("key")
            if key is not None:
                if type(key) is not str or key not in case["expected"]:
                    return None
                valid = True
                continue
            error = diff.get("error")
            if not isinstance(error, str) or error not in _ERROR_FAILURE_CODES:
                return None
        if not valid:
            return None
        saw_failure = True
    return "snapshot_mismatch" if saw_failure else None


def _usage_tokens(value: Any) -> tuple[int, bool]:
    usage = value.get("usage") if isinstance(value, dict) else None
    if isinstance(usage, dict):
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        if type(prompt) is int and prompt >= 0 and type(completion) is int and completion >= 0:
            return prompt + completion, True
    return 0, False


def _deterministic_page_observation(
    topic: dict[str, Any], cases: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """独立校验 TeachingSpec 后，把页面侧确定性协议失败映射为现有仲裁输入。"""
    from app.services import visual_teaching_spec
    from app.services import visual_w14_contracts as contracts

    spec = topic["spec"]
    actions_by_case = {item["name"]: item["actions"] for item in topic["semantic_cases"]}
    for case in cases:
        actions = actions_by_case.get(case["name"])
        if type(actions) is not list:
            return None
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(actions))
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        if not all(item.get("holds") is True for item in checks):
            return None
        reference = trace["terminal_state"]
        expected = case["expected"]
        if any(key not in reference or not _same_json(expected[key], reference[key])
               for key in expected):
            return None
    observation = {
        "schema": contracts.ARBITRATION_INPUT_SCHEMA,
        "page_matches_test": False,
        "reference_matches_test": True,
        "reference_matches_page": False,
        "invariant_holds": True,
        "control_completed": True,
        "spec_valid": True,
        "metamorphic_relation": "not_applicable",
        "http_status": None,
        "test_revision_proposal": None,
    }
    contracts.validate_arbitration_input(observation)
    return observation


def _fragment_code(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return code if isinstance(code, str) and code in _FRAGMENT_CODES else "unknown"


def _fragment_failure_code(code: str, *, repaired: bool = False) -> str:
    detail = "fragmentrejected" if code == "unknown" else f"fragmentrejected:{code}"
    return f"repair_insufficient:{detail}" if repaired else detail


def _protocol_issues(rows: Any, cases: list[dict[str, Any]], code: str | None) -> dict[str, Any]:
    result = _first_failure(rows, cases)
    first = result.get("first_failure")
    if isinstance(first, dict):
        instruction = (
            _PAGE_FAILURE_INSTRUCTIONS.get(code, _DEFAULT_PROTOCOL_INSTRUCTION)
            if code is not None else _DEFAULT_PROTOCOL_INSTRUCTION
        )
        first["instruction"] = instruction
        if code is not None:
            first["error"] = code
    return result


def _fragment_issues(code: str) -> dict[str, Any]:
    return {
        "error": "fragment_invalid" if code == "unknown" else f"fragment_invalid:{code}",
        "instruction": _FRAGMENT_INSTRUCTIONS.get(code, _DEFAULT_FRAGMENT_INSTRUCTION),
    }


def _first_failure(rows: Any, cases: list[dict[str, Any]]) -> dict[str, Any]:
    case_map = {case["name"]: case for case in cases}
    for row in rows if isinstance(rows, list) else []:
        if type(row) is dict and (row.get("ok") is not True or row.get("matched") is False
                                  or row.get("mismatches")):
            case = case_map.get(row.get("name"))
            return {
                "first_failure": {
                    "name": row.get("name"),
                    "width": row.get("width"),
                    "mismatches": copy.deepcopy(row.get("mismatches") or [])[:3],
                },
                "cases": copy.deepcopy(cases) if case else [],
            }
    return {"first_failure": {"stage": "browser"}, "cases": copy.deepcopy(cases)}


async def run_c_task(
    topic: dict[str, Any],
    contract: dict[str, Any],
    *,
    student_id: int,
    agent_post: Any,
    browser: Any,
) -> dict[str, Any]:
    """最小 C 闭环：一次生成、确定性浏览器用例、仲裁，必要时一次修复。"""
    os.environ.setdefault("DEBUG", "true")
    os.environ.setdefault("AI_SERVICE_URL", "http://127.0.0.1:8001")
    os.environ.setdefault("AI_SERVICE_TOKEN", "w14minimal-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("SERVICE_TOKEN", "w14minimal-0123456789abcdef0123456789abcdef")
    os.environ.setdefault("JWT_SECRET_KEY", "w14minimal-jwt-0123456789abcdef0123456789abcdef")
    from app.services import visual_experiment_routes as routes

    request = _compose_request(topic, contract, student_id)
    cases = build_browser_cases(topic, contract)
    semantic_cases = {
        name: {"actions": copy.deepcopy(next(
            case["actions"] for case in topic["semantic_cases"] if case["name"] == name
        ))} for name in [item["name"] for item in contract["semantic_cases"]]
    }
    calls = 0
    tokens = 0
    repairs = 0
    unknown = False
    phases: list[str] = []
    arbitration: dict[str, Any] | None = None

    def outcome(status: str, failure_code: str | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = {
            "schema": SCHEMA, "topic_id": topic["id"], "status": status,
            "failure_code": failure_code, "calls": calls, "tokens": tokens,
            "repairs": repairs, "phases": phases,
            "unknown_tokens": None if unknown else 0,
            "arbitration": copy.deepcopy(arbitration) if arbitration else None,
        }
        if extra:
            payload.update(extra)
        return payload

    async def observe(html: str) -> tuple[str, Any]:
        try:
            return "rows", await browser(html, cases)
        except Exception as exc:
            from app.services.visual_pipeline import FragmentRejected

            if isinstance(exc, FragmentRejected):
                return "fragment", _fragment_code(exc)
            raise

    async def post_model(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls, tokens, unknown
        calls += 1
        try:
            product = await agent_post(path, payload)
        except Exception as exc:
            total, known = _usage_tokens({"usage": getattr(exc, "usage", None)})
            if known:
                tokens += total
            else:
                unknown = True
            raise
        total, known = _usage_tokens(product)
        if known:
            tokens += total
        else:
            unknown = True
        return product

    product: dict[str, Any] = {}
    try:
        phases.append("compose")
        product = await post_model("/visual-apps/compose", request)
        kind, payload = await observe(product.get("html", ""))
        if kind == "fragment":
            observation = _deterministic_page_observation(topic, cases)
            if observation is None:
                return outcome("failed", _fragment_failure_code(payload))
            decision = routes.c_arbitrate(observation)
            arbitration = {"fault": decision["fault"], "action": decision["action"]}
            issue_payload = _fragment_issues(payload)
        else:
            rows = payload
            if _rows_pass(rows, cases):
                return outcome("ready", None, {
                    "case_names": [case["name"] for case in cases],
                    "snapshot_fields": list(contract["snapshot_fields"]),
                })
            observation = routes.c_observation(
                topic["spec"], semantic_cases, cases, rows,
            )
            protocol_code = _protocol_failure_code(rows)
            mismatch_code = None
            if observation is None and protocol_code is None:
                mismatch_code = _deterministic_mismatch_code(rows, cases)
            detail_code = protocol_code or mismatch_code
            if (observation is None or protocol_code is not None) and detail_code is not None:
                fallback = _deterministic_page_observation(topic, cases)
                if fallback is not None:
                    fallback_decision = routes.c_arbitrate(fallback)
                    if observation is None or fallback_decision["action"] == "repair_page":
                        observation = fallback
            if observation is None:
                return outcome("failed", "evidence_incomplete")
            decision = routes.c_arbitrate(observation)
            arbitration = {"fault": decision["fault"], "action": decision["action"]}
            if mismatch_code is not None:
                issue_payload = _first_failure(rows, cases)
            elif protocol_code is not None:
                issue_payload = _protocol_issues(rows, cases, protocol_code)
            else:
                issue_payload = _first_failure(rows, cases)
        if decision["action"] != "repair_page":
            return outcome("failed", "arbitration_stop")
        if repairs >= REPAIR_LIMIT:
            return outcome("failed", "repair_limit")
        repair_request = copy.deepcopy(request)
        repair_request.update(
            artifact=copy.deepcopy(product),
            issues=copy.deepcopy(issue_payload),
        )
        phases.append("repair")
        repairs += 1
        product = await post_model("/visual-apps/repair", repair_request)
        kind, payload = await observe(product.get("html", ""))
        if kind == "fragment":
            return outcome("failed", _fragment_failure_code(payload, repaired=True))
        rows = payload
        if not _rows_pass(rows, cases):
            detail = _protocol_failure_code(rows) or _deterministic_mismatch_code(rows, cases)
            code = f"repair_insufficient:{detail}" if detail else "repair_insufficient"
            return outcome("failed", code)
        return outcome("ready", None, {
            "case_names": [case["name"] for case in cases],
            "snapshot_fields": list(contract["snapshot_fields"]),
        })
    except Exception as exc:
        from tools import visual_w14_paid_run as paid_run

        return outcome(
            "failed",
            paid_run._failure_code(exc, type(exc).__name__.lower()[:64]),
        )


def _fixture_topics() -> dict[str, dict[str, Any]]:
    fixture = topics._read_json(topics.FIXTURE_PATH)
    return {item["id"]: item for item in fixture["topics"]}


async def replay_minimal_loop(manifest_path: Path = manifest_tool.DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    """用冻结清单中的 4 个 C 请求做零付费最小闭环回放，覆盖四类确定性失败。"""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixture = _fixture_topics()
    tasks = [task for task in manifest["tasks"] if task["route"] == "c"]
    results = []
    all_composed = 0
    all_repairs = 0
    for index, task in enumerate(tasks):
        topic = fixture[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]
        mode = REPLAY_FAILURE_MODES[index % len(REPLAY_FAILURE_MODES)]
        record = {"phases": []}

        async def fake_agent(path: str, payload: dict[str, Any]) -> dict[str, Any]:
            phase = path.rsplit("/", 1)[-1]
            record["phases"].append(phase)
            repaired = "repair" in record["phases"]
            if repaired:
                html = "<div data-fixed='1'></div>"
            elif mode == "fragment_rejected":
                html = "<div data-first='1'><a href='#x'>x</a></div>"
            else:
                html = "<div data-first='1'></div>"
            return {
                "slot_id": "w14_slot",
                "title": topic["topic"],
                "plan_hash": payload.get("plan_hash", ""),
                "state_schema": "custom",
                "runtime_version": "2",
                "html": html,
                "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }

        async def fake_browser(html: str, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
            from app.services import visual_w14_contracts as contracts
            from app.services.visual_pipeline import check_html

            fixed = "data-fixed" in html
            if mode == "fragment_rejected" and not fixed:
                check_html(html)
            diagnostic = None
            if mode in {"control_missing", "control_disabled"}:
                diagnostic = {
                    "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
                    "code": mode, "stage": "action", "step_index": 1,
                    "control_index": 0, "action": "click",
                    "first_divergence": True, "snapshot_consistent": None,
                    "retryable": True,
                }
                contracts.validate_browser_diagnostic(diagnostic)
            rows = []
            for width in (960, 360, 390, 768):
                for case in cases:
                    if fixed:
                        rows.append({
                            "name": case["name"], "width": width, "ok": True,
                            "matched": True, "after": "b" * 64, "layout": {},
                            "mismatches": [],
                        })
                    elif diagnostic is not None:
                        rows.append({
                            "name": case["name"], "width": width, "ok": False,
                            "matched": False, "after": "a" * 64, "layout": {},
                            "mismatches": [{"index": 1, "error": "控件不可用"}],
                            "diagnostic": copy.deepcopy(diagnostic),
                            "diagnostics": [copy.deepcopy(diagnostic)],
                        })
                    else:
                        key = next(iter(case["expected"]))
                        rows.append({
                            "name": case["name"], "width": width, "ok": False,
                            "matched": False, "after": "a" * 64, "layout": {},
                            "mismatches": [{
                                "index": 1, "key": key,
                                "expected": json.dumps(case["expected"][key], ensure_ascii=False),
                                "actual": json.dumps("__wrong__"),
                            }],
                        })
            return rows

        result = await run_c_task(
            topic, contract, student_id=task["request"]["stu_id"],
            agent_post=fake_agent, browser=fake_browser,
        )
        result["task_id"] = task["task_id"]
        all_composed += result["phases"].count("compose")
        all_repairs += result["phases"].count("repair")
        results.append(result)
    return {
        "schema": SCHEMA,
        "mode": "replay",
        "candidate_sha": manifest["candidate"]["sha"],
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "task_count": len(results),
        "ready": sum(1 for item in results if item["status"] == "ready"),
        "all_ready": all(item["status"] == "ready" for item in results),
        "synthetic_model_calls": sum(item["calls"] for item in results),
        "compose_calls": all_composed,
        "repair_calls": all_repairs,
        "tokens": sum(item["tokens"] for item in results),
        "real_model_calls": 0,
        "network_calls": 0,
        "browser_containers": 0,
        "legacy_phases_removed": ["plan", "plan_check", "tests", "review", "reference", "recount"],
        "tasks": results,
    }


def build_smoke_manifest(candidate_sha: str | None = None, image_id: str | None = None) -> dict[str, Any]:
    """从冻结四题 C 任务生成 C-only 最小闭环付费 smoke 清单。"""
    if topics.check_topics().get("all_ok") is not True:
        raise ValueError("冻结主题夹具校验未通过")
    paid = json.loads(manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    c_tasks = [task for task in paid["tasks"] if task["route"] == "c"]
    if len(c_tasks) != 4:
        raise ValueError("C 任务数量必须为 4")
    fixture_sha = manifest_tool._sha256_bytes(manifest_tool.FIXTURE_PATH.read_bytes())
    if paid["fixture"]["sha256"] != fixture_sha:
        raise ValueError("冻结夹具摘要不一致")
    head = manifest_tool._git(["rev-parse", "HEAD"])
    sha = candidate_sha or head
    resolved = manifest_tool._git(["rev-parse", "--verify", f"{sha}^{{commit}}"])
    if resolved != sha or len(sha) != 40 or head != sha:
        raise ValueError("候选 SHA 必须为干净工作区的 HEAD")
    if manifest_tool._git(["status", "--porcelain", "--untracked-files=all"]):
        raise ValueError("生成 smoke 清单前工作区必须干净")
    image = image_id or manifest_tool._image_id()
    fixture_topics = {item["id"]: item for item in topics._read_json(manifest_tool.FIXTURE_PATH)["topics"]}
    tasks = []
    for index, source in enumerate(c_tasks, 1):
        topic = fixture_topics[source["topic_id"]]
        task = copy.deepcopy(source)
        task["order"] = index
        task["task_id"] = f"w14-min-{index:02d}-{source['topic_id']}-c"
        task["request"]["stu_id"] = 9950 + index
        task["budget"] = copy.deepcopy(SMOKE_TASK_BUDGET)
        task["env"] = {"PLANNING_AGENT_ENABLED": "true", "DEEPSEEK_MODEL": manifest_tool.MODEL_NAME}
        contract = task["request"]["context"]["experiment_contract"]
        validate_experiment_contract(contract)
        if task["prompt_sha256"] != manifest_tool._sha256_text(topic["prompt"]):
            raise ValueError("题面摘要不一致")
        tasks.append(task)
    return {
        "schema": SMOKE_SCHEMA, "version": 1, "created": "2026-12-23",
        "status": "awaiting_user_confirmation",
        "scope": "W14 C-only 最小闭环付费 smoke：4 个代表主题各 1 次；最多 8 次调用；不是 12 任务 A/B/C 矩阵，不是正式 80 题。",
        "candidate": {
            "sha": sha, "branch": manifest_tool._git(["branch", "--show-current"]),
            "code_digest": manifest_tool.runtime_code_digest(),
        },
        "fixture": {"path": str(manifest_tool.FIXTURE_PATH.relative_to(manifest_tool.REPO_ROOT)).replace("\\", "/"),
                    "sha256": fixture_sha},
        "model": copy.deepcopy(paid["model"]),
        "environment": {
            "browser": {**copy.deepcopy(paid["environment"]["browser"]), "image_id": image},
            "agent": {
                "required_env": {"PLANNING_AGENT_ENABLED": "true", "DEEPSEEK_MODEL": manifest_tool.MODEL_NAME},
                "config_source": "工程外 planning.env；密钥不入库",
            },
            "isolation": {
                "synthetic_student_ids": [9951, 9952, 9953, 9954],
                "fresh_session_per_task": True,
                "logs_whitelist_only": True,
            },
        },
        "budget": {
            "per_task": copy.deepcopy(SMOKE_TASK_BUDGET),
            "whole_batch": copy.deepcopy(SMOKE_BATCH_BUDGET),
            "unknown_token_policy": "未知令牌保持未知，不按 0 计算",
        },
        "pricing": copy.deepcopy(paid["pricing"]),
        "stop_conditions": [
            {"id": "per_task_budget", "rule": "单题达到 2 次调用、60,000 令牌或 1 次修复后停止，不重跑。"},
            {"id": "whole_batch_budget", "rule": "全批达到 8 次调用或 240,000 令牌立即停止。"},
            {"id": "safety_stop", "rule": "错误发布、越权修改或严重教学错误立即停止。"},
            {"id": "infrastructure_event", "rule": "503/超时/连接中断留痕，不伪造用量、不自动补跑。"},
            {"id": "user_pause", "rule": "用户暂停或撤回确认立即停止。"},
            {"id": "c_binding_mismatch", "rule": "控件协议或语义用例不一致立即停止该任务。"},
        ],
        "confirmation": {
            "required": True, "status": "awaiting_user_confirmation", "confirmed": False,
            "pricing_confirmed": False, "execution_allowed": False,
        },
        "tasks": tasks,
    }


def validate_smoke_manifest(manifest: Any) -> list[str]:
    errors: list[str] = []
    if type(manifest) is not dict or manifest.get("schema") != SMOKE_SCHEMA or manifest.get("version") != 1:
        return ["smoke 清单版本非法"]
    if manifest.get("status") != "awaiting_user_confirmation":
        errors.append("smoke 清单必须等待用户确认")
    tasks = manifest.get("tasks")
    if type(tasks) is not list or len(tasks) != 4:
        return errors + ["smoke 任务数量必须为 4"]
    fixture_sha = manifest_tool._sha256_bytes(manifest_tool.FIXTURE_PATH.read_bytes())
    if manifest.get("fixture", {}).get("sha256") != fixture_sha:
        errors.append("smoke 夹具摘要不一致")
    if topics.check_topics().get("all_ok") is not True:
        errors.append("冻结主题夹具失效")
    fixture = {item["id"]: item for item in topics._read_json(manifest_tool.FIXTURE_PATH)["topics"]}
    seen_topics = set()
    for index, task in enumerate(tasks, 1):
        if type(task) is not dict or task.get("order") != index or task.get("route") != "c":
            errors.append(f"smoke 第 {index} 个任务顺序/路线非法")
            continue
        topic = fixture.get(task.get("topic_id"))
        if topic is None or task.get("topic_id") in seen_topics:
            errors.append(f"smoke 第 {index} 个任务主题非法")
            continue
        seen_topics.add(task["topic_id"])
        if task.get("budget") != SMOKE_TASK_BUDGET:
            errors.append(f"smoke 第 {index} 个任务预算非法")
        if task.get("prompt_sha256") != manifest_tool._sha256_text(topic["prompt"]):
            errors.append(f"smoke 第 {index} 个任务题面摘要不一致")
        request = task.get("request")
        if type(request) is not dict or type(request.get("stu_id")) is not int:
            errors.append(f"smoke 第 {index} 个任务请求非法")
            continue
        contract = request.get("context", {}).get("experiment_contract")
        try:
            validate_experiment_contract(contract)
        except ValueError:
            errors.append(f"smoke 第 {index} 个任务契约非法")
            continue
        if request.get("experiment_spec") != topic["spec"]:
            errors.append(f"smoke 第 {index} 个任务规格不一致")
        if list(request.get("experiment_semantic_cases") or {}) != [
            item["name"] for item in contract["semantic_cases"]
        ]:
            errors.append(f"smoke 第 {index} 个任务语义用例绑定不一致")
    if seen_topics != set(fixture):
        errors.append("smoke 主题集合不完整")
    if manifest.get("budget", {}).get("per_task") != SMOKE_TASK_BUDGET \
            or manifest.get("budget", {}).get("whole_batch") != SMOKE_BATCH_BUDGET:
        errors.append("smoke 预算口径不一致")
    pricing = manifest.get("pricing")
    if (type(pricing) is not dict or pricing.get("status") != "awaiting_user_confirmation"
            or pricing.get("unit_prices") != {
                "input_per_million_tokens": None, "output_per_million_tokens": None,
                "cache_hit_input_per_million_tokens": None, "per_call": None,
            }):
        errors.append("smoke 计价口径非法")
    confirmation = manifest.get("confirmation")
    if (type(confirmation) is not dict or confirmation.get("execution_allowed") is not False
            or confirmation.get("confirmed") is not False
            or confirmation.get("pricing_confirmed") is not False):
        errors.append("smoke 确认门必须未通过")
    if [item.get("id") for item in manifest.get("stop_conditions", [])] != [
        "per_task_budget", "whole_batch_budget", "safety_stop",
        "infrastructure_event", "user_pause", "c_binding_mismatch",
    ]:
        errors.append("smoke 停止条件不一致")
    candidate = manifest.get("candidate")
    if (type(candidate) is not dict or type(candidate.get("sha")) is not str
            or len(candidate["sha"]) != 40 or candidate.get("code_digest") != manifest_tool.runtime_code_digest()):
        errors.append("smoke 候选摘要不一致")
    else:
        try:
            resolved = manifest_tool._git(["rev-parse", "--verify", f"{candidate['sha']}^{{commit}}"])
            if resolved != candidate["sha"]:
                errors.append("smoke 候选 SHA 非法")
            manifest_tool._git(["merge-base", "--is-ancestor", candidate["sha"], "HEAD"])
            changed = manifest_tool._git(["diff", "--name-only", candidate["sha"], "HEAD"])
            for path in changed.splitlines():
                relative = path.removeprefix("智教慧学-学生端/")
                if manifest_tool._is_runtime_path(relative):
                    errors.append(f"smoke 候选后运行时代码变化：{relative}")
        except ValueError:
            errors.append("smoke 候选 SHA 不在历史中")
    if manifest.get("environment", {}).get("agent", {}).get("required_env", {}).get("DEEPSEEK_MODEL") != manifest_tool.MODEL_NAME:
        errors.append("smoke 模型环境非法")
    return errors


def check_smoke_manifest(path: Path = SMOKE_PATH, *, check_environment: bool = False) -> dict[str, Any]:
    raw = path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    errors = validate_smoke_manifest(manifest)
    image_matches = None
    if check_environment:
        try:
            image_matches = manifest_tool._image_id() == manifest["environment"]["browser"]["image_id"]
        except ValueError:
            errors.append("本机隔离镜像不可用")
        else:
            if not image_matches:
                errors.append("本机隔离镜像摘要不一致")
    return {
        "schema": "visual_w14_minimal_smoke_check.v1",
        "manifest_sha256": manifest_tool._sha256_bytes(raw),
        "candidate_sha": manifest.get("candidate", {}).get("sha"),
        "code_digest": manifest.get("candidate", {}).get("code_digest"),
        "image_matches_local": image_matches,
        "task_count": len(manifest.get("tasks", [])) if type(manifest.get("tasks")) is list else 0,
        "manifest_valid": not errors,
        "execution_allowed": False,
        "blocking_reasons": ["等待用户确认 C-only 最小闭环付费 smoke", "等待用户确认计价口径、单价与费用上限"],
        "errors": errors,
    }


async def run_smoke(
    manifest_path: Path = SMOKE_PATH, *, env_file: Path, agent_port: int, output_dir: Path,
    pricing_note: str, execute: bool, confirm_paid_smoke: bool, accept_unknown_rmb_cost: bool,
) -> dict[str, Any]:
    from dotenv import dotenv_values
    from tools import visual_w14_paid_run as paid_run

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = validate_smoke_manifest(manifest)
    if errors:
        raise ValueError("smoke 清单校验未通过")
    if not execute:
        raise ValueError("未提供 --execute，拒绝真实模型调用")
    if not confirm_paid_smoke:
        raise ValueError("未确认 C-only 最小闭环付费 smoke，拒绝真实模型调用")
    if not pricing_note.strip():
        raise ValueError("缺少计价口径确认说明")
    if not accept_unknown_rmb_cost:
        raise ValueError("smoke 单价为空，需显式确认人民币费用未知口径")
    check = check_smoke_manifest(manifest_path, check_environment=True)
    if not check["manifest_valid"] or not check["image_matches_local"]:
        raise ValueError("smoke 清单或镜像预检未通过")
    env_info = paid_run._configure_paid_env(env_file, agent_port)
    from app.services import visual_pipeline
    from app.services import visual_w14_contracts as contracts
    token = str(dotenv_values(env_file, interpolate=False).get("PLANNING_SERVICE_TOKEN") or "")
    try:
        health = paid_run._agent_get(agent_port, "/health", token)
        version = paid_run._agent_get(agent_port, "/version", token)
    except Exception:
        raise ValueError("Agent 健康或版本预检失败") from None
    if not health:
        raise ValueError("Agent 未返回健康信息")
    fixture = _fixture_topics()
    tasks = manifest["tasks"]
    results, logs = [], []
    totals = {"calls": 0, "tokens": 0, "repairs": 0, "unknown_tokens": 0}
    unknown_seen = False
    stop_events, not_started = [], []
    batch_stop = False
    for task in tasks:
        if batch_stop:
            not_started.append(task["task_id"])
            continue
        topic = fixture[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]

        async def agent_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
            from app.services.planning_client import PlanningClient
            client = PlanningClient()
            return await client._post(
                path, payload, student=payload["student_id"], timeout=150,
                max_bytes=240000, label="W14最小闭环",
            )

        async def browser(html: str, cases: list[dict[str, Any]]):
            return await visual_pipeline.inspect_browser(html, cases)

        result = await run_c_task(
            topic, contract, student_id=task["request"]["stu_id"],
            agent_post=agent_post, browser=browser,
        )
        result.update({
            "task_id": task["task_id"], "order": task["order"],
            "topic_id": task["topic_id"], "route": "c",
            "spec_digest": task["spec_digest"],
        })
        if result["tokens"] > SMOKE_TASK_BUDGET["tokens"] or result["calls"] > SMOKE_TASK_BUDGET["calls"]:
            stop_events.append({"stop_id": "per_task_budget", "task_id": task["task_id"]})
            result["status"] = "failed"
            result["failure_code"] = result.get("failure_code") or "per_task_budget"
        results.append(result)
        for key in ("calls", "tokens", "repairs"):
            totals[key] += result[key]
        if result.get("unknown_tokens") is None:
            unknown_seen = True
        else:
            totals["unknown_tokens"] += int(result.get("unknown_tokens") or 0)
        log = {
            "schema": "visual_w14_experiment_task.v1",
            "batch_id": f"w14-min-{manifest['candidate']['sha'][:12]}",
            "suite": "minimal_smoke",
            "candidate_sha": manifest["candidate"]["sha"],
            "source": "workspace",
            "topic": task["topic_id"],
            "task_id": task["task_id"],
            "status": result["status"],
            "failure_class": result.get("failure_code"),
            "message_code": result.get("failure_code"),
            "calls": result["calls"], "tokens": result["tokens"],
            "unknown_tokens": result.get("unknown_tokens"),
            "repairs": result["repairs"], "supplements": 0,
            "elapsed_ms": 0,
            "spec_digest": task["spec_digest"],
            "evidence_kinds": result["phases"],
        }
        log = {key: value for key, value in log.items() if value is not None or key == "unknown_tokens"}
        contracts.validate_log_record(log)
        logs.append(log)
        if totals["calls"] >= SMOKE_BATCH_BUDGET["calls"] or totals["tokens"] >= SMOKE_BATCH_BUDGET["tokens"]:
            batch_stop = True
            stop_events.append({"stop_id": "whole_batch_budget", "task_id": task["task_id"]})
    if unknown_seen:
        totals["unknown_tokens"] = None
    summary = {
        "schema": SMOKE_RUN_SCHEMA, "mode": "paid",
        "manifest_sha256": manifest_tool._sha256_bytes(manifest_path.read_bytes()),
        "candidate_sha": manifest["candidate"]["sha"], "fixture_sha256": manifest["fixture"]["sha256"],
        "task_count": len(tasks), "started": len(results), "not_started": not_started,
        "ready": sum(1 for item in results if item["status"] == "ready"),
        "all_ready": len(results) == len(tasks) and all(item["status"] == "ready" for item in results),
        "totals": totals, "stop_events": stop_events,
        "pricing_note": pricing_note, "accept_unknown_rmb_cost": accept_unknown_rmb_cost,
        "env": env_info, "agent_version": {key: version.get(key) for key in ("service", "build") if key in version},
        "tasks": results, "logs": logs,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "logs.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in logs) + "\n", encoding="utf-8")
    (output_dir / "results.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in results) + "\n", encoding="utf-8")
    (output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    replay = sub.add_parser("replay")
    replay.add_argument("--manifest", type=Path, default=manifest_tool.DEFAULT_MANIFEST_PATH)
    build = sub.add_parser("build-smoke")
    build.add_argument("--candidate-sha")
    build.add_argument("--image-id")
    build.add_argument("--output", type=Path, default=SMOKE_PATH)
    check = sub.add_parser("check-smoke")
    check.add_argument("--manifest", type=Path, default=SMOKE_PATH)
    check.add_argument("--preflight", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--manifest", type=Path, default=SMOKE_PATH)
    run.add_argument("--env-file", type=Path, required=True)
    run.add_argument("--agent-port", type=int, default=18081)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--pricing-note", default="")
    run.add_argument("--execute", action="store_true")
    run.add_argument("--confirm-paid-smoke", action="store_true")
    run.add_argument("--accept-unknown-rmb-cost", action="store_true")
    args = parser.parse_args(argv)
    if args.command in (None, "replay"):
        manifest = args.manifest if args.command == "replay" else manifest_tool.DEFAULT_MANIFEST_PATH
        report = asyncio.run(replay_minimal_loop(manifest))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["all_ready"] else 1
    if args.command == "build-smoke":
        manifest = build_smoke_manifest(args.candidate_sha, args.image_id)
        args.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "written": str(args.output), "candidate_sha": manifest["candidate"]["sha"],
            "code_digest": manifest["candidate"]["code_digest"], "task_count": len(manifest["tasks"]),
            "execution_allowed": False,
        }, ensure_ascii=False, indent=2))
        return 0
    if args.command == "check-smoke":
        report = check_smoke_manifest(args.manifest, check_environment=args.preflight)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["manifest_valid"] else 1
    report = asyncio.run(run_smoke(
        args.manifest, env_file=args.env_file, agent_port=args.agent_port,
        output_dir=args.output_dir, pricing_note=args.pricing_note,
        execute=args.execute, confirm_paid_smoke=args.confirm_paid_smoke,
        accept_unknown_rmb_cost=args.accept_unknown_rmb_cost,
    ))
    print(json.dumps({
        "summary_path": str(args.output_dir / "summary.json"),
        "started": report["started"], "ready": report["ready"],
        "totals": report["totals"], "stop_events": report["stop_events"],
    }, ensure_ascii=False, indent=2))
    return 0 if report["all_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
