# -*- coding: utf-8 -*-
"""校验课程能力覆盖清单与真实注册表/证据引用（P6/A606）。

只读仓库代码、覆盖 JSON 与实库快照，不连接数据库、不调用模型、不写业务表。
检查项：
1. 47 个小节、方法/细目标的分母与维度状态字段完整；
2. `ready` 项必须有可解析的规则，`not_applicable`/`manual_review` 必须给出理由；
3. 每条证据路径真实存在，图谱 UID 不重复；
4. 缺口不能与已覆盖的方法同名，避免“已补齐仍留在缺口表”；
5. 当前代码重新导出后必须与仓库清单一致，防止清单漂移。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/runbook/check_curriculum_coverage.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.services.learning_capabilities import CAPABILITIES
from app.services.learning_evaluation_methods import METHODS as EVALUATION_METHODS
from app.services.learning_goal_capabilities import FOCUS_BY_ID
from app.services.learning_verification_rules import has_verification_rule, method_rule_id, rule_meta
from tools.runbook.export_curriculum_coverage import COVERAGE_SCHEMA, build

DEFAULT_COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
DEFAULT_LIVE = REPO_ROOT / "docs/engineering/coverage/live-course-snapshot-2026-11-22.json"
DIMENSIONS = ("read", "tutor", "practice", "verify", "review")
DIMENSION_STATUS = frozenset({"ready", "partial", "missing", "manual_review", "not_applicable"})
VERIFY_STATUS = frozenset({"ready", "partial", "missing", "manual_review", "not_applicable"})
GAP_STATUS = frozenset({"missing", "covered_by_focus_rule"})
CAP_BY_CODE = {
    capability.section_names[0].split(" ", 1)[0]: capability
    for capability in CAPABILITIES
    if len(capability.section_names) == 1
}


def _require(errors: list[str], condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def _evidence(errors: list[str], owner: str, refs) -> None:
    if not isinstance(refs, list) or not refs:
        errors.append(f"{owner} 缺少 evidence_refs")
        return
    for ref in refs:
        if not isinstance(ref, str) or not ref:
            errors.append(f"{owner} 的 evidence_refs 含空值")
            continue
        if not (REPO_ROOT / ref).exists():
            errors.append(f"{owner} 的证据路径不存在：{ref}")


def _validate_dimension(errors: list[str], owner: str, dimension: str, value) -> str:
    if not isinstance(value, dict):
        errors.append(f"{owner} 的 {dimension} 维度不是对象")
        return ""
    status = value.get("status")
    if status not in DIMENSION_STATUS:
        errors.append(f"{owner} 的 {dimension} 状态非法：{status!r}")
    reason = value.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        errors.append(f"{owner} 的 {dimension} 缺少理由")
    if status in ("manual_review", "not_applicable") and not str(reason or "").strip():
        errors.append(f"{owner} 的 {dimension} 为 {status} 时必须说明理由")
    return str(status or "")


def _teacher_review_ok(status: str) -> bool:
    if status == "pending":
        return True
    if status != "owner_confirmed":
        return False
    ledger = REPO_ROOT / "docs/engineering/coverage/p6-teacher-review-ledger-2026-11-22.json"
    if not ledger.exists():
        return False
    data = json.loads(ledger.read_text(encoding="utf-8"))
    summary = data.get("summary") or {}
    return (summary.get("reviewed") == summary.get("total_in_catalog")
            and summary.get("pass") == summary.get("total_in_catalog"))


def _evaluation_modes(errors: list[str], owner: str, modes) -> None:
    if not isinstance(modes, list) or not modes:
        errors.append(f"{owner} 缺少 evaluation_modes")
        return
    unknown = [mode for mode in modes if mode not in EVALUATION_METHODS]
    if unknown:
        errors.append(f"{owner} 的评价方式未登记：{unknown}")
    if "single_choice" not in modes:
        errors.append(f"{owner} 必须保留 single_choice 基础评价")


def _validate_method_item(errors: list[str], item: dict, section_codes: set[str], seen: set[str]) -> None:
    knowledge_id = str(item.get("knowledge_id") or "")
    owner = f"方法项 {knowledge_id or '<空>'}"
    _require(errors, bool(knowledge_id), "方法项缺少 knowledge_id")
    _require(errors, knowledge_id not in seen, f"{owner} 的 knowledge_id 重复")
    seen.add(knowledge_id)
    kind = item.get("kind")
    _require(errors, kind in ("method", "focus"), f"{owner} 的 kind 非法：{kind!r}")
    code = str(item.get("section_code") or "")
    _require(errors, code in section_codes, f"{owner} 的 section_code 不存在：{code!r}")
    _require(errors, bool(str(item.get("label") or "").strip()), f"{owner} 缺少 label")
    reading_only = item.get("reading_only")
    _require(errors, isinstance(reading_only, bool), f"{owner} 的 reading_only 必须是布尔值")
    status = item.get("verify_status")
    _require(errors, status in VERIFY_STATUS, f"{owner} 的 verify_status 非法：{status!r}")
    reason = str(item.get("verify_reason") or "").strip()
    _require(errors, bool(reason), f"{owner} 缺少 verify_reason")
    if reading_only:
        _require(errors, status == "not_applicable", f"{owner} 只读方法必须标 not_applicable")
    rule_id = item.get("rule_id")
    if status == "ready":
        _require(errors, bool(rule_id), f"{owner} 标 ready 但没有 rule_id")
        if kind == "method":
            expected = method_rule_id(str(item.get("base_capability_id") or ""), str(item.get("method") or ""))
            _require(errors, expected == rule_id, f"{owner} 的 rule_id 与真实方法规则不一致：{rule_id!r} != {expected!r}")
        else:
            capability_id = str(item.get("capability_id") or "")
            _require(errors, capability_id in FOCUS_BY_ID, f"{owner} 的细目标能力未注册：{capability_id!r}")
            if has_verification_rule(capability_id):
                expected = rule_meta(capability_id)[0]
                _require(errors, expected == rule_id, f"{owner} 的 rule_id 与真实规则不一致：{rule_id!r} != {expected!r}")
            else:
                errors.append(f"{owner} 标 ready，但细目标没有验证规则")
    if status == "missing":
        _require(errors, not rule_id, f"{owner} 标 missing 但仍有 rule_id：{rule_id!r}")
    if kind == "method":
        base = str(item.get("base_capability_id") or "")
        method = str(item.get("method") or "")
        _require(errors, base in {capability.capability_id for capability in CAPABILITIES},
                 f"{owner} 的 base_capability_id 未注册：{base!r}")
        _require(errors, item.get("capability_id") == f"{base}:{method}",
                 f"{owner} 的 capability_id 应由基能力与方法组成")
    _evidence(errors, owner, item.get("evidence_refs"))
    _evaluation_modes(errors, owner, item.get("evaluation_modes"))


def _validate_gap(errors: list[str], gap: dict, section_codes: set[str], method_items: list[dict]) -> None:
    title = str(gap.get("title") or "")
    owner = f"缺口 {gap.get('section_code') or '<空>'} {title or '<无标题>'}"
    _require(errors, bool(title), f"{owner} 缺少标题")
    code = str(gap.get("section_code") or "")
    _require(errors, code in section_codes, f"{owner} 的 section_code 不存在：{code!r}")
    _require(errors, gap.get("status") in GAP_STATUS, f"{owner} 的 status 非法：{gap.get('status')!r}")
    _require(errors, bool(str(gap.get("reason") or "").strip()), f"{owner} 缺少原因")
    covered = {
        str(item.get("label") or "")
        for item in method_items
        if item.get("section_code") == code and item.get("verify_status") == "ready" and not item.get("reading_only")
    }
    if title and title in covered:
        errors.append(f"{owner} 已由 ready 方法覆盖，不能继续留在缺口表")


def validate(data: dict) -> list[str]:
    """结构、注册表与证据一致性；不重新生成清单。"""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["覆盖清单不是 JSON 对象"]
    _require(errors, data.get("schema_version") == COVERAGE_SCHEMA,
             f"schema_version 应为 {COVERAGE_SCHEMA}")
    _require(errors, bool(str(data.get("coverage_version") or "").strip()), "缺少 coverage_version")
    items = data.get("items")
    if not isinstance(items, list):
        return [*errors, "缺少 items 列表"]
    _require(errors, len(items) == 47, f"应覆盖 47 个小节，实际 {len(items)}")
    sections = data.get("scope") or {}
    _require(errors, sections.get("chapters") == 8, "scope.chapters 应为 8")
    _require(errors, sections.get("sections") == 47, "scope.sections 应为 47")

    section_codes = {
        str(item.get("section_code") or "") for item in items if isinstance(item, dict)
    }
    section_seen: set[str] = set()
    uids: set[str] = set()
    knowledge_ids: set[str] = set()
    method_items: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            errors.append("items 中存在非对象项")
            continue
        code = str(item.get("section_code") or "")
        owner = f"小节 {code or '<空>'}"
        _require(errors, item.get("kind") == "section", f"{owner} 的 kind 应为 section")
        _require(errors, bool(code), f"{owner} 缺少 section_code")
        _require(errors, code not in section_seen, f"{owner} 的 section_code 重复")
        section_seen.add(code)
        _require(errors, code in CAP_BY_CODE, f"{owner} 不在能力注册表")
        if code in CAP_BY_CODE:
            capability = CAP_BY_CODE[code]
            _require(errors, item.get("capability_id") == capability.capability_id,
                     f"{owner} 的 capability_id 与注册表不一致")
            _require(errors, item.get("rule_available") == has_verification_rule(capability.capability_id),
                     f"{owner} 的 rule_available 与真实规则不一致")
            if has_verification_rule(capability.capability_id):
                _require(errors, item.get("rule_id") == rule_meta(capability.capability_id)[0],
                         f"{owner} 的 rule_id 与真实规则不一致")
        _require(errors, bool(str(item.get("knowledge_id") or "")), f"{owner} 缺少 knowledge_id")
        knowledge_ids.add(str(item.get("knowledge_id") or ""))
        uid = item.get("graph_uid")
        _require(errors, bool(uid), f"{owner} 缺少 graph_uid")
        _require(errors, uid not in uids, f"{owner} 的 graph_uid 重复：{uid!r}")
        if uid:
            uids.add(str(uid))
        _require(errors, item.get("graph_uid_status") == "verified_live_db",
                 f"{owner} 的 graph_uid 尚未用实库核对")
        dimension_status = item.get("dimension_status")
        if not isinstance(dimension_status, dict):
            errors.append(f"{owner} 缺少 dimension_status")
        else:
            _require(errors, set(dimension_status) == set(DIMENSIONS),
                     f"{owner} 的维度应恰为 {DIMENSIONS}")
            statuses = {
                name: _validate_dimension(errors, owner, name, dimension_status.get(name))
                for name in DIMENSIONS
            }
            _require(errors, statuses.get("tutor") == "manual_review",
                     f"{owner} 的 tutor 仍必须是 manual_review，不能冒充教师签核")
            live_visible = (item.get("practice") or {}).get("live_visible")
            if live_visible == 0:
                _require(errors, statuses.get("practice") == "missing",
                         f"{owner} 实库无可见题时 practice 必须为 missing")
            elif isinstance(live_visible, int) and live_visible > 0:
                _require(errors, statuses.get("practice") in ("partial", "ready"),
                         f"{owner} 有可见题时 practice 不能标 missing")
        _evidence(errors, owner, item.get("evidence_refs"))
        _evaluation_modes(errors, owner, item.get("evaluation_modes"))
        reviewed = item.get("reviewed_questions")
        if not isinstance(reviewed, dict):
            errors.append(f"{owner} 缺少 reviewed_questions")
        else:
            count = reviewed.get("count")
            _require(errors, isinstance(count, int) and count >= 3,
                     f"{owner} 的审核题库少于 3 题")
            _require(errors, _teacher_review_ok(reviewed.get("teacher_review")),
                     f"{owner} 的教师审校状态不合法或账本未全 pass")
            _ledger = reviewed.get("source")
            _require(errors, isinstance(_ledger, str) and (REPO_ROOT / _ledger).exists(),
                     f"{owner} 的审核题库来源不存在：{_ledger!r}")
            practice = item.get("practice") or {}
            _require(errors, practice.get("reviewed_question_count") == count,
                     f"{owner} 的 practice 审核题量与 reviewed_questions 不一致")
            _require(errors, _teacher_review_ok(practice.get("reviewed_teacher_review")),
                     f"{owner} 的 practice 教师审校状态不合法或账本未全 pass")
        methods = item.get("method_items")
        if not isinstance(methods, list):
            errors.append(f"{owner} 的 method_items 必须是列表")
            continue
        for method in methods:
            if isinstance(method, dict):
                _validate_method_item(errors, method, section_codes, knowledge_ids)
                method_items.append(method)
            else:
                errors.append(f"{owner} 的 method_items 含非对象项")
        for gap in item.get("gaps") or []:
            if isinstance(gap, dict):
                _validate_gap(errors, gap, section_codes, methods)
            else:
                errors.append(f"{owner} 的 gaps 含非对象项")

    denominator = data.get("denominator") or {}
    generated_methods = sum(1 for item in items if isinstance(item, dict)
                            for _ in (item.get("method_items") or []) if isinstance(_, dict)
                            and _.get("kind") == "method")
    generated_focus = sum(1 for item in items if isinstance(item, dict)
                          for _ in (item.get("method_items") or []) if isinstance(_, dict)
                          and _.get("kind") == "focus")
    _require(errors, denominator.get("sections") == len(items), "denominator.sections 与 items 不一致")
    _require(errors, denominator.get("method_items") == generated_methods,
             "denominator.method_items 与方法项数量不一致")
    _require(errors, denominator.get("focus_items") == generated_focus,
             "denominator.focus_items 与细目标数量不一致")
    with_method_level = sum(
        1 for item in items if isinstance(item, dict) and item.get("capability_scope") == "method_level"
    )
    _require(errors, denominator.get("sections_with_method_level") == with_method_level,
             "denominator.sections_with_method_level 不一致")
    _require(errors, denominator.get("generic_only_sections") == len(items) - with_method_level,
             "denominator.generic_only_sections 不一致")
    gaps = data.get("gaps")
    _require(errors, isinstance(gaps, list), "缺少 gaps 列表")
    _require(errors, denominator.get("gaps") == len(gaps or []), "denominator.gaps 与 gaps 数量不一致")
    for gap in gaps or []:
        if isinstance(gap, dict):
            _validate_gap(errors, gap, section_codes, method_items)
        else:
            errors.append("gaps 中存在非对象项")

    summary = data.get("summary") or {}
    _require(errors, summary.get("all_sections_have_base_rule") ==
             all(bool(item.get("rule_available")) for item in items if isinstance(item, dict)),
             "summary.all_sections_have_base_rule 与 items 不一致")
    _require(errors, summary.get("sections_without_independent_recompute") == sorted(
        item["section_code"] for item in items
        if isinstance(item, dict) and item.get("independent_recompute") == "no"),
        "summary.sections_without_independent_recompute 不一致")
    _require(errors, summary.get("method_level_sections") == sorted(
        item["section_code"] for item in items
        if isinstance(item, dict) and item.get("capability_scope") == "method_level"),
        "summary.method_level_sections 不一致")
    _require(errors, summary.get("live_sections") == len(items), "summary.live_sections 应等于 47")
    _require(errors, summary.get("live_visible_chunks") == sum(
        (item.get("textbook") or {}).get("visible_chunk_count", 0) for item in items if isinstance(item, dict)),
        "summary.live_visible_chunks 与 items 不一致")
    _require(errors, summary.get("live_visible_questions") == sum(
        (item.get("practice") or {}).get("live_visible", 0) for item in items if isinstance(item, dict)),
        "summary.live_visible_questions 与 items 不一致")
    _require(errors, summary.get("sections_without_live_question") == sorted(
        item["section_code"] for item in items
        if isinstance(item, dict) and (item.get("practice") or {}).get("live_visible") == 0),
        "summary.sections_without_live_question 不一致")
    _require(errors, summary.get("sections_with_less_than_3_live_questions") == sorted(
        item["section_code"] for item in items
        if isinstance(item, dict) and 0 <= (item.get("practice") or {}).get("live_visible", 0) < 3),
        "summary.sections_with_less_than_3_live_questions 不一致")
    reviewed_total = sum(
        (item.get("reviewed_questions") or {}).get("count", 0)
        for item in items if isinstance(item, dict)
    )
    _require(errors, summary.get("reviewed_questions_total") == reviewed_total,
             "summary.reviewed_questions_total 与 items 不一致")
    _require(errors, denominator.get("reviewed_questions") == reviewed_total,
             "denominator.reviewed_questions 与 items 不一致")
    _require(errors, summary.get("sections_with_less_than_3_reviewed_questions") == sorted(
        item["section_code"] for item in items
        if isinstance(item, dict) and ((item.get("reviewed_questions") or {}).get("count", 0) < 3)),
        "summary.sections_with_less_than_3_reviewed_questions 不一致")
    expected_pending = 0 if summary.get("teacher_review_status") == "owner_confirmed" else len(items)
    _require(errors, summary.get("teacher_review_status") in {"pending", "owner_confirmed"},
             "summary.teacher_review_status 非法")
    _require(errors, summary.get("teacher_review_pending_sections") == expected_pending,
             "summary.teacher_review_pending_sections 与审校状态不一致")
    _require(errors, denominator.get("evaluation_modes") == len(EVALUATION_METHODS),
             "denominator.evaluation_modes 与注册表不一致")
    _require(errors, denominator.get("p6_methods") == 26, "denominator.p6_methods 应为 26")
    _require(errors, summary.get("evaluation_mode_sections") == sum(
        1 for item in items if isinstance(item, dict) and len(item.get("evaluation_modes") or []) > 1),
        "summary.evaluation_mode_sections 不一致")
    e2e = summary.get("p6_e2e") or {}
    _require(errors, e2e.get("status") == "passed", "summary.p6_e2e 未通过")
    _require(errors, e2e.get("chapters") == 8, "summary.p6_e2e 应覆盖 8 章")
    _require(errors, e2e.get("failures") == 0, "summary.p6_e2e 仍有失败项")
    e2e_path = e2e.get("path")
    _require(errors, isinstance(e2e_path, str) and (REPO_ROOT / e2e_path).exists(),
             f"summary.p6_e2e 证据不存在：{e2e_path!r}")
    return errors


def check_generated(data: dict, live_snapshot: Path) -> list[str]:
    """用当前代码和实库快照重新导出，必须与仓库清单完全一致。"""
    if not live_snapshot.exists():
        return [f"实库快照不存在：{live_snapshot}"]
    generated = build(str(live_snapshot))
    # p6_e2e 是人工附在清单上的端到端证据索引，不属于 export 脚本的生成字段；
    # 其余字段必须与当前代码/实库快照完全一致，避免清单漂移。
    data_cmp = {**data, "summary": {**data.get("summary", {})}}
    generated_cmp = {**generated, "summary": {**generated.get("summary", {})}}
    data_cmp["summary"].pop("p6_e2e", None)
    generated_cmp["summary"].pop("p6_e2e", None)
    if generated_cmp == data_cmp:
        return []
    return ["覆盖清单与当前代码/实库快照不一致；请重新运行 export_curriculum_coverage.py "
            "并更新 coverage_version"]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", type=Path, default=DEFAULT_COVERAGE, help="覆盖清单 JSON")
    parser.add_argument("--live-snapshot", type=Path, default=DEFAULT_LIVE, help="实库覆盖快照 JSON")
    parser.add_argument("--no-generated-check", action="store_true", help="只做结构校验，不重新导出对比")
    args = parser.parse_args(argv)
    data = load(args.coverage)
    errors = validate(data)
    if not args.no_generated_check:
        errors.extend(check_generated(data, args.live_snapshot))
    if errors:
        print(f"覆盖清单自检失败：{len(errors)} 项")
        for error in errors:
            print(f"- {error}")
        return 1
    denominator = data["denominator"]
    print(f"覆盖清单自检通过：{denominator['sections']} 小节、"
          f"{denominator['method_items']} 方法项、{denominator['focus_items']} 细目标、"
          f"{denominator['gaps']} 个缺口。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
