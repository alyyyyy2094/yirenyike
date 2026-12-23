"""W14 零付费扩展验证：4 个冻结主题 + 10 个扩展主题的确定性协议与失败映射矩阵。

纯离线，零模型、零网络、零容器、零令牌、零文件写入；只消费冻结主题夹具与扩展夹具，
通过固定模型替身和合成浏览器行验证最小闭环的泛化边界与失败路径。
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
from pathlib import Path
from typing import Any

from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from app.services.visual_experiment_contract import bind_initial_snapshot
from tools import visual_w14_minimal_loop as minimal
from tools import visual_w14_topics as topics

SCHEMA = "visual_w14_extension_validation.v1"
EXTENSION_FIXTURE_PATH = topics.FIXTURE_PATH.with_name("extension_topics.json")
EXPECTED_EXTENSION_IDS = frozenset({
    "stack_lifo", "two_stack_queue", "shared_stack", "circular_queue",
    "recursion_factorial", "editable_tree_alt", "sorting_stability",
    "hash_table_tombstone", "graph_bfs", "graph_dfs",
})
FAILURE_MODES = ("control_missing", "control_disabled", "fragment_rejected", "expected_mismatch")
WIDTHS = (960, 360, 390, 768)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if type(value) is not dict:
        raise ValueError("扩展主题夹具格式非法")
    return value


def _load_topics() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    frozen = _read_json(topics.FIXTURE_PATH)
    extension = _read_json(EXTENSION_FIXTURE_PATH)
    if (extension.get("schema") != "visual_w14_extension_topics.v1"
            or extension.get("version") != 1
            or type(extension.get("topics")) is not list):
        raise ValueError("扩展主题夹具版本非法")
    frozen_by_id = {item["id"]: item for item in frozen["topics"]}
    extension_by_id: dict[str, Any] = {}
    for topic in extension["topics"]:
        topics._validate_topic_shape(topic)
        topic_id = topic["id"]
        if topic_id in extension_by_id or topic_id in frozen_by_id:
            raise ValueError("扩展主题与冻结主题重复")
        extension_by_id[topic_id] = topic
    if set(extension_by_id) != set(EXPECTED_EXTENSION_IDS):
        raise ValueError("扩展主题集合非法")
    return frozen_by_id, extension_by_id, extension


def derive_spec(template: dict, semantics: dict, inputs: dict) -> dict:
    """从可信模板重建初态，保留原字段范围，禁止把上一个案例的状态带进来。"""
    spec = copy.deepcopy(template)
    spec["semantics"].update(copy.deepcopy(semantics))
    family = visual_teaching_spec._family_of(template)
    if visual_teaching_spec._family_of(spec) != family:
        raise ValueError("变体必须沿用模板语义族")
    # 结构模式决定可观察字段集合，切换布局须换模板。显式空列表与缺少输入分开处理。
    for option, default in (("storage", "list"), ("mode", None)):
        if spec["semantics"].get(option, default) != template["semantics"].get(option, default):
            raise ValueError("变体必须沿用模板存储模式")
    required = {"items"} if family == visual_teaching_spec.FAMILY_LINEAR else set()
    if family == visual_teaching_spec.FAMILY_MULTI_STACK:
        required = ({"stack_a", "stack_b"} if spec["semantics"]["mode"] == "shared"
                    else {"in_stack", "out_stack"})
    if not required <= inputs.keys():
        raise ValueError("变体缺少初始序列")
    fields = tuple(spec["initial_state"])
    spec["initial_state"] = copy.deepcopy(inputs)

    if not inputs.keys() <= template["initial_state"].keys():
        raise ValueError("初态输入与模板或语义不一致")
    state = visual_teaching_spec.derive_initial_state(spec)
    for key, value in inputs.items():
        declaration = spec["observables"][key]
        if value is None and declaration.get("nullable"):
            continue
        if declaration["kind"] == "string" and type(value) is not str:
            raise ValueError("初始文本类型非法")
        if declaration["kind"] == "number" and type(value) not in (int, float):
            raise ValueError("初始数值类型非法")
        if type(state[key]) is int and type(value) is not int:
            raise ValueError("初始整数字段类型非法")
    spec["initial_state"] = {key: state[key] for key in fields}
    contracts.validate_teaching_spec(spec)
    return spec


def _contract_for(topic: dict[str, Any]) -> dict[str, Any]:
    spec = topic["spec"]
    contracts.validate_teaching_spec(spec)
    fields: dict[str, dict[str, Any]] = {}
    for name, declaration in spec["observables"].items():
        if declaration.get("timing") == "initial" or name.endswith("_on_rejection"):
            continue
        entry = {
            "kind": declaration["kind"],
            "meaning": declaration.get("meaning") or f"可观察字段 {name}",
        }
        if "item_kind" in declaration:
            entry["item_kind"] = declaration["item_kind"]
        if "nullable" in declaration:
            entry["nullable"] = declaration["nullable"]
        fields[name] = entry
    if not fields:
        raise ValueError("扩展主题缺少可观察字段")
    semantic_cases = []
    for case in topic["semantic_cases"]:
        description = f"{topic['topic']}：{case['name']} 按冻结动作序列执行并断言终态"
        semantic_cases.append({"name": case["name"], "description": description[:240]})
    contract = {
        "schema": "visual_w14_c_model_contract.v1",
        "topic": topic["topic"],
        "topic_id": topic["id"],
        "spec_digest": contracts.teaching_spec_digest(spec),
        "snapshot_fields": fields,
        "initial_snapshot": {},
        "allowed_expected_fields": list(fields),
        "semantic_cases": semantic_cases,
    }
    return bind_initial_snapshot(spec, contract)


def _diagnostic(code: str) -> dict[str, Any]:
    value = {
        "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
        "code": code, "stage": "action", "step_index": 1,
        "control_index": 0, "action": "click",
        "first_divergence": True, "snapshot_consistent": None,
        "retryable": True,
    }
    contracts.validate_browser_diagnostic(value)
    return value


def _ok_rows(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "name": case["name"], "width": width, "ok": True,
            "matched": True, "after": "b" * 64, "layout": {}, "mismatches": [],
        }
        for width in WIDTHS for case in cases
    ]


def _fake_agent(topic: dict[str, Any], contract: dict[str, Any], first_html: str, repaired_html: str | None = None):
    async def agent(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        phase = path.rsplit("/", 1)[-1]
        html = repaired_html if phase == "repair" and repaired_html else first_html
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
    return agent


def _failure_rows(cases: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for width in WIDTHS:
        for case in cases:
            if mode in {"control_missing", "control_disabled"}:
                diagnostic = _diagnostic(mode)
                rows.append({
                    "name": case["name"], "width": width, "ok": False, "matched": False,
                    "after": "a" * 64, "layout": {},
                    "mismatches": [{"index": 1, "error": "控件不可用"}],
                    "diagnostic": copy.deepcopy(diagnostic),
                    "diagnostics": [copy.deepcopy(diagnostic)],
                })
            elif mode == "expected_mismatch":
                keys = list(case["expected"])[:4]
                rows.append({
                    "name": case["name"], "width": width, "ok": False, "matched": False,
                    "after": "a" * 64, "layout": {},
                    "mismatches": [{
                        "index": 1, "key": key,
                        "expected": json.dumps(case["expected"][key], ensure_ascii=False),
                        "actual": json.dumps("__wrong__"),
                    } for key in keys],
                })
            else:
                raise ValueError("未知合成失败模式")
    return rows


async def _run_scenario(
    topic: dict[str, Any], contract: dict[str, Any], cases: list[dict[str, Any]],
    mode: str, student_id: int,
) -> dict[str, Any]:
    fixed_html = "<div data-fixed='1'></div>"
    fragment_html = "<div data-first='1'><a href='#x'>x</a></div>"
    if mode == "first_pass":
        agent = _fake_agent(topic, contract, fixed_html, fixed_html)

        async def browser(html: str, cases_in: list[dict[str, Any]]):
            return _ok_rows(cases_in)
    elif mode == "repair_insufficient":
        agent = _fake_agent(topic, contract, "<div data-first='1'></div>", None)

        async def browser(html: str, cases_in: list[dict[str, Any]]):
            return _failure_rows(cases_in, "control_missing")
    elif mode == "unknown_diagnostic":
        agent = _fake_agent(topic, contract, "<div data-first='1'></div>")

        async def browser(html: str, cases_in: list[dict[str, Any]]):
            rows = []
            for width in WIDTHS:
                for case in cases_in:
                    rows.append({
                        "name": case["name"], "width": width, "ok": False, "matched": False,
                        "after": "a" * 64, "layout": {},
                        "mismatches": [{"index": 1, "error": "未知控件错误"}],
                        "diagnostic": _diagnostic("unknown_error"),
                    })
            return rows
    elif mode == "fragment_rejected":
        agent = _fake_agent(topic, contract, fragment_html, fixed_html)

        async def browser(html: str, cases_in: list[dict[str, Any]]):
            from app.services.visual_pipeline import check_html

            check_html(html)
            return _ok_rows(cases_in)
    else:
        first_html = fragment_html if mode == "fragment_rejected" else "<div data-first='1'></div>"
        agent = _fake_agent(topic, contract, first_html, fixed_html)

        async def browser(html: str, cases_in: list[dict[str, Any]]):
            if "data-fixed" in html:
                return _ok_rows(cases_in)
            return _failure_rows(cases_in, mode)

    result = await minimal.run_c_task(
        topic, contract, student_id=student_id, agent_post=agent, browser=browser,
    )
    result.update({"scenario": mode, "topic_id": topic["id"]})
    return result


def _expected_outcome(mode: str) -> dict[str, Any]:
    if mode == "first_pass":
        return {"status": "ready", "phases": ["compose"], "calls": 1, "repairs": 0, "failure_code": None}
    if mode == "unknown_diagnostic":
        return {"status": "failed", "phases": ["compose"], "calls": 1, "repairs": 0,
                "failure_code": "evidence_incomplete"}
    if mode == "repair_insufficient":
        return {"status": "failed", "phases": ["compose", "repair"], "calls": 2, "repairs": 1,
                "failure_code": "repair_insufficient:control_missing"}
    return {"status": "ready", "phases": ["compose", "repair"], "calls": 2, "repairs": 1, "failure_code": None}


def _matches(result: dict[str, Any], mode: str) -> bool:
    expected = _expected_outcome(mode)
    for key, value in expected.items():
        if result.get(key) != value:
            return False
    if result.get("tokens") != 0 or result.get("unknown_tokens") != 0:
        return False
    if mode in {"first_pass", "unknown_diagnostic"}:
        return result.get("arbitration") is None
    return result.get("arbitration") == {"fault": "page_error", "action": "repair_page"}


def _validate_topic_semantics(topic: dict[str, Any], contract: dict[str, Any]) -> bool:
    spec = topic["spec"]
    contracts.validate_teaching_spec(spec)
    preflight = visual_teaching_spec.evaluate_teaching_spec(
        spec, copy.deepcopy(topic["preflight_actions"]),
    )
    contracts.validate_semantic_trace(preflight, spec)
    if not all(item.get("holds") is True
               for item in visual_teaching_spec.independent_property_checks(spec, preflight)):
        return False
    allowed = set(contract["allowed_expected_fields"])
    for case in topic["semantic_cases"]:
        if not set(case["expected"]) <= allowed:
            return False
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(case["actions"]))
        contracts.validate_semantic_trace(trace, spec)
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        if not all(item.get("holds") is True for item in checks):
            return False
        terminal = trace["terminal_state"]
        if any(key not in terminal or not minimal._same_json(terminal[key], value)
               for key, value in case["expected"].items()):
            return False
        if trace.get("violations", []) != case.get("violations", []):
            return False
    return True


def _topic_summary(topic: dict[str, Any], source: str, student_base: int) -> dict[str, Any]:
    contract = _contract_for(topic)
    cases = minimal.build_browser_cases(topic, contract)
    controls = set(topics.control_protocol_ids(topic["spec"]))
    controls_ok = bool(
        controls
        and all(case["steps"] and all(step["selector"][1:] in controls for step in case["steps"])
                for case in cases)
    )
    request = minimal._compose_request(topic, contract, student_base)
    required = "；".join(request["slot"]["required_actions"])
    convention = request["intent"]["convention"]
    compose_ok = (
        set(request["context"]) == {"original", "experiment_contract", "experiment_control_protocol"}
        and request["context"]["experiment_control_protocol"] == minimal.CONTROL_PROTOCOL
        and all(f"#{item}" in required for item in controls)
        and all(action["name"] in convention for action in topic["spec"]["actions"])
    )
    semantic_ok = _validate_topic_semantics(topic, contract)
    modes = ["first_pass", *FAILURE_MODES, "unknown_diagnostic", "repair_insufficient"]
    outcomes = {}
    for index, mode in enumerate(modes):
        result = asyncio.run(_run_scenario(topic, contract, cases, mode, student_base + index))
        outcomes[mode] = {
            "status": result.get("status"),
            "failure_code": result.get("failure_code"),
            "calls": result.get("calls"),
            "repairs": result.get("repairs"),
            "phases": result.get("phases"),
            "matched": _matches(result, mode),
        }
    return {
        "id": topic["id"],
        "source": source,
        "spec_digest": contract["spec_digest"],
        "case_count": len(cases),
        "semantic_ok": semantic_ok,
        "controls_ok": controls_ok,
        "compose_protocol_ok": compose_ok,
        "scenarios": outcomes,
        "passed": sum(1 for item in outcomes.values() if item["matched"]),
        "total": len(outcomes),
        "ok": bool(semantic_ok and controls_ok and compose_ok
                   and all(item["matched"] for item in outcomes.values())),
    }


def run_extension_validation() -> dict[str, Any]:
    frozen_by_id, extension_by_id, _ = _load_topics()
    rows: list[dict[str, Any]] = []
    student_base = 9970
    for source, mapping in (("frozen", frozen_by_id), ("extension", extension_by_id)):
        for topic in mapping.values():
            rows.append(_topic_summary(topic, source, student_base))
            student_base += 10
    total_scenarios = sum(item["total"] for item in rows)
    passed_scenarios = sum(item["passed"] for item in rows)
    summary = {
        "topic_count": len(rows),
        "frozen_topic_count": len(frozen_by_id),
        "extension_topic_count": len(extension_by_id),
        "scenario_count": total_scenarios,
        "scenarios_passed": passed_scenarios,
        "real_model_calls": 0,
        "network_calls": 0,
        "browser_containers": 0,
        "tokens": 0,
        "unknown_tokens": 0,
    }
    summary["all_ok"] = bool(
        len(rows) == len(frozen_by_id) + len(EXPECTED_EXTENSION_IDS)
        and all(item["ok"] for item in rows)
        and passed_scenarios == total_scenarios
        and total_scenarios > 0
    )
    return {
        "schema": SCHEMA,
        "mode": "zero_fee_extension_validation",
        "paid_models_called": False,
        "topics": rows,
        "summary": summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args(argv)
    report = run_extension_validation()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["summary"]["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
