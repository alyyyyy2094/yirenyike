"""W14 四个代表主题冻结夹具的独立验收工具。零模型、零网络、零数据库、零文件写入。"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.services import visual_arbitration
from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts

FIXTURE_PATH = Path(__file__).with_name("fixtures") / "w14" / "representative_topics.json"
MANIFEST_PATH = FIXTURE_PATH.with_name("representative_topics.manifest.json")
SCHEMA = "visual_w14_frozen_topics_check.v1"
EXPECTED_TOPIC_IDS = frozenset({
    "deque_endpoints", "recursion_call_return", "editable_binary_tree", "tournament_tree",
})
_CONTROL_ID = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,79}$", re.ASCII)


def control_protocol_ids(spec: dict[str, Any]) -> list[str]:
    """按冻结规格派生确定性 w14 控件 id，供最小闭环和独立验收共用。"""
    identifiers: list[str] = []
    for action in spec["actions"]:
        name = action["name"]
        identifiers.append(f"w14_{name}")
        for param in action["params"]:
            identifiers.append(f"w14_{name}_{param['name']}")
    return identifiers


def _controls_ok(spec: dict[str, Any]) -> bool:
    identifiers = control_protocol_ids(spec)
    return (
        bool(identifiers)
        and len(identifiers) == len(set(identifiers))
        and all(_CONTROL_ID.fullmatch(item) for item in identifiers)
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _same(left: Any, right: Any) -> bool:
    return _canonical(left) == _canonical(right)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if type(value) is not dict:
        raise ValueError("夹具文件格式非法")
    return value


def _validate_topic_shape(topic: Any) -> None:
    if type(topic) is not dict:
        raise ValueError("冻结主题必须为对象")
    required = {
        "id", "topic", "prompt", "acceptance_ids", "error_prohibitions",
        "independent_method", "data_seed", "spec", "preflight_actions",
        "semantic_cases", "metamorphic_cases",
    }
    if set(topic) != required:
        raise ValueError("冻结主题字段不完整或含未知键")
    if any(type(topic[key]) is not str or not topic[key].strip()
           for key in ("id", "topic", "prompt", "independent_method", "data_seed")):
        raise ValueError("冻结主题文本字段非法")
    if (type(topic["acceptance_ids"]) is not list or not topic["acceptance_ids"]
            or any(type(item) is not str or not item for item in topic["acceptance_ids"])):
        raise ValueError("冻结验收编号非法")
    if (type(topic["error_prohibitions"]) is not list or not topic["error_prohibitions"]
            or any(type(item) is not str or not item for item in topic["error_prohibitions"])):
        raise ValueError("错误禁止项非法")
    if type(topic["preflight_actions"]) is not list:
        raise ValueError("预检动作非法")
    if type(topic["semantic_cases"]) is not list or not topic["semantic_cases"]:
        raise ValueError("语义场景非法")
    if type(topic["metamorphic_cases"]) is not list:
        raise ValueError("变形关系列表非法")


def _check_case(spec: dict[str, Any], case: Any) -> dict[str, Any]:
    if type(case) is not dict or set(case) != {"name", "actions", "expected", "violations"}:
        raise ValueError("语义场景字段非法")
    if type(case["name"]) is not str or not case["name"].strip():
        raise ValueError("语义场景名称非法")
    if type(case["actions"]) is not list:
        raise ValueError("语义场景动作非法")
    if type(case["expected"]) is not dict or not case["expected"]:
        raise ValueError("语义场景预期非法")
    if type(case["violations"]) is not list:
        raise ValueError("语义场景违规列表非法")
    trace = visual_teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(case["actions"]))
    contracts.validate_semantic_trace(trace, spec)
    checks = visual_teaching_spec.independent_property_checks(spec, trace)
    all_hold = all(item.get("holds") is True for item in checks)
    terminal = trace["terminal_state"]
    for key in case["expected"]:
        if key not in spec["observables"]:
            raise ValueError("语义预期引用未声明可观察字段")
    expected_ok = all(
        key in terminal and _same(terminal[key], value)
        for key, value in case["expected"].items()
    )
    violations_ok = _same(trace.get("violations", []), case["violations"])
    return {
        "name": case["name"],
        "steps": len(trace["steps"]),
        "property_count": len(checks),
        "all_hold": all_hold,
        "expected_matched": expected_ok,
        "violations_matched": violations_ok,
        "passed": bool(all_hold and expected_ok and violations_ok),
    }


def _check_metamorphic(case: Any) -> dict[str, Any]:
    if type(case) is not dict or set(case) != {
        "name", "relation", "before", "after", "expected_status", "expected_effect",
    }:
        raise ValueError("变形场景字段非法")
    if type(case["name"]) is not str or not case["name"].strip():
        raise ValueError("变形场景名称非法")
    report = visual_arbitration.evaluate_metamorphic_relation(
        copy.deepcopy(case["relation"]), copy.deepcopy(case["before"]), copy.deepcopy(case["after"]),
    )
    passed = (
        report.get("status") == case["expected_status"]
        and report.get("effect") == case["expected_effect"]
    )
    return {
        "name": case["name"],
        "status": report.get("status"),
        "effect": report.get("effect"),
        "passed": passed,
    }


def check_topics(
    fixture_path: Path = FIXTURE_PATH,
    manifest_path: Path = MANIFEST_PATH,
) -> dict[str, Any]:
    raw = fixture_path.read_bytes()
    fixture = json.loads(raw.decode("utf-8"))
    manifest = _read_json(manifest_path)
    if fixture.get("schema") != "visual_w14_frozen_topics.v1" or fixture.get("version") != 1:
        raise ValueError("冻结夹具版本非法")
    if type(fixture.get("topics")) is not list or not fixture["topics"]:
        raise ValueError("冻结主题列表非法")
    ids = [item.get("id") for item in fixture["topics"] if type(item) is dict]
    if len(ids) != len(set(ids)) or set(ids) != EXPECTED_TOPIC_IDS:
        raise ValueError("冻结主题集合非法")
    if (manifest.get("schema") != "visual_w14_frozen_topics_manifest.v1"
            or manifest.get("version") != 1
            or type(manifest.get("topics")) is not list):
        raise ValueError("冻结清单版本非法")
    fixture_sha = hashlib.sha256(raw).hexdigest()
    manifest_by_id = {
        item.get("id"): item for item in manifest["topics"] if type(item) is dict
    }
    rows: list[dict[str, Any]] = []
    total_cases = 0
    total_metamorphic = 0
    all_ok = manifest.get("fixture_sha256") == fixture_sha and set(manifest_by_id) == EXPECTED_TOPIC_IDS
    for topic in fixture["topics"]:
        _validate_topic_shape(topic)
        spec = topic["spec"]
        contracts.validate_teaching_spec(spec)
        spec_digest = contracts.teaching_spec_digest(spec)
        prompt_sha = hashlib.sha256(topic["prompt"].encode("utf-8")).hexdigest()
        expected_manifest = manifest_by_id.get(topic["id"])
        manifest_ok = bool(
            type(expected_manifest) is dict
            and expected_manifest.get("prompt_sha256") == prompt_sha
            and expected_manifest.get("spec_digest") == spec_digest
            and expected_manifest.get("acceptance_ids") == topic["acceptance_ids"]
            and expected_manifest.get("semantic_cases") == [case["name"] for case in topic["semantic_cases"]]
            and expected_manifest.get("metamorphic_cases") == [
                case["name"] for case in topic["metamorphic_cases"]
            ]
        )
        preflight = visual_teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(topic["preflight_actions"]))
        contracts.validate_semantic_trace(preflight, spec)
        preflight_checks = visual_teaching_spec.independent_property_checks(spec, preflight)
        preflight_ok = all(item.get("holds") is True for item in preflight_checks)
        cases = [_check_case(spec, case) for case in topic["semantic_cases"]]
        metamorphic = [_check_metamorphic(case) for case in topic["metamorphic_cases"]]
        controls_ok = _controls_ok(spec)
        total_cases += len(cases)
        total_metamorphic += len(metamorphic)
        topic_ok = bool(
            manifest_ok and preflight_ok and controls_ok
            and all(item["passed"] for item in cases)
            and all(item["passed"] for item in metamorphic)
        )
        all_ok = all_ok and topic_ok
        rows.append({
            "id": topic["id"],
            "topic": topic["topic"],
            "prompt_sha256": prompt_sha,
            "spec_digest": spec_digest,
            "acceptance_ids": list(topic["acceptance_ids"]),
            "preflight_ok": preflight_ok,
            "preflight_steps": len(preflight["steps"]),
            "preflight_property_count": len(preflight_checks),
            "controls_ok": controls_ok,
            "manifest_ok": manifest_ok,
            "cases": cases,
            "metamorphic": metamorphic,
            "ok": topic_ok,
        })
    return {
        "schema": SCHEMA,
        "fixture_version": fixture["version"],
        "fixture_sha256": fixture_sha,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "topic_count": len(rows),
        "semantic_case_count": total_cases,
        "metamorphic_case_count": total_metamorphic,
        "topics": rows,
        "all_ok": bool(all_ok),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args(argv)
    report = check_topics()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
