# -*- coding: utf-8 -*-
"""导出数据结构课程能力覆盖清单（P0/A004）。

只读当前仓库代码与教材，不连接数据库、不调用模型、不写业务表。
稳定 UID、教材切片可见性和题库实时数量必须由后续实库核对补充；
本工具把这些字段显式留空并标记 `requires_live_db`，避免把旧快照当权威。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/runbook/export_curriculum_coverage.py \
        --output ../docs/engineering/coverage/curriculum-coverage-2026-11-19.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_capabilities import CAPABILITIES
from app.services.learning_evaluation_methods import METHODS as EVALUATION_METHODS
from app.services.learning_evaluation_methods import modes_for
from app.services.learning_focus_rules import FOREST_CAPABILITY, FOREST_RULE, SHORTEST_CAPABILITY, SHORTEST_RULE
from app.services.learning_goal_capabilities import FOCUS_BY_SECTION
from app.services.learning_goal_focus import (
    FOCUSED_TARGETS,
    METHOD_CAPABILITIES,
    METHOD_NAMES,
    READING_ONLY_METHODS,
    _GAPS,
)
from app.services.learning_method_support import SUPPORTS
from app.services.learning_reviewed_questions import by_section as reviewed_by_section
from app.services.learning_reviewed_questions import summary as reviewed_summary
from app.services.learning_reviewed_questions import teacher_review_status
from app.services.learning_section_rules import METHOD_RULES
from app.services.learning_verification_rules import has_verification_rule, rule_meta

COVERAGE_SCHEMA = "curriculum-coverage/1.1.0"
FROZEN_AT = "2026-11-22"
COVERAGE_REVISION = "p6b5"
P6_E2E = "docs/engineering/coverage/p6-e2e-2026-11-22.json"
OUTLINE = Path(__file__).resolve().parents[3] / "corpus" / "数据结构教材.md"
SECTION_RE = re.compile(r"^###\s+(\d+)\.(\d+)\s+(.+?)\s*$", re.M)

# 静态审查发现的“规则只覆盖标题的一部分”的缺口；不替代教师审校。
AUDIT_GAPS = ()
CONCEPT_OR_TEMPLATE = frozenset({
    "1.1", "1.2", "1.3", "1.4", "2.7", "3.4", "7.5", "8.1", "8.8",
})
# 2026-11-08 审计快照：46/47 小节有直接关联题；5.7 并查集为 0。
PRACTICE_SNAPSHOT = "docs/audits/全章节学习覆盖盘点-2026-11-08.md"


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _sections() -> dict[str, dict]:
    """按 47 个小节能力建立稳定键；3.3/5.6/7.2 使用旧核心能力 ID。"""
    result: dict[str, dict] = {}
    for capability in CAPABILITIES:
        if len(capability.section_names) != 1:
            continue
        name = capability.section_names[0]
        code = name.split(" ", 1)[0]
        if code in result:
            raise ValueError(f"小节能力重复：{code}")
        result[code] = {
            "capability": capability,
            "section_name": name,
            "title": name.split(" ", 1)[1] if " " in name else name,
        }
    if len(result) != 47:
        raise ValueError(f"应导出 47 个小节能力，实际 {len(result)}")
    return result


def _outline() -> tuple[list[dict], str]:
    text = OUTLINE.read_text(encoding="utf-8")
    rows = [{"code": f"{chapter}.{section}", "title": title.strip()} for chapter, section, title in SECTION_RE.findall(text)]
    if len(rows) != 47:
        raise ValueError(f"教材应有 47 个小节标题，实际 {len(rows)}")
    digest = _sha16("\n".join(f"{row['code']} {row['title']}" for row in rows))
    return rows, digest


READING_ONLY_SECTIONS = {"dfs": "6.3", "dijkstra": "6.5"}


def _method_items(sections: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    for method, code in READING_ONLY_SECTIONS.items():
        base = sections[code]["capability"]
        rows.append({
            "knowledge_id": f"ds.{code}.{method}",
            "kind": "method",
            "section_code": code,
            "section_title": sections[code]["title"],
            "method": method,
            "label": METHOD_NAMES.get(method, method),
            "capability_id": f"{base.capability_id}:{method}",
            "base_capability_id": base.capability_id,
            "rule_id": None,
            "reading_only": True,
            "verify_status": "not_applicable",
            "verify_reason": "课程内只要求阅读/理解，不进入独立验证。",
            "evidence_refs": [
                "backend/app/services/learning_goal_focus.py",
                "backend/app/services/learning_workspace_sections.py",
            ],
            "evaluation_modes": modes_for(code, method),
        })
    for method, capability_id in METHOD_CAPABILITIES.items():
        base = next(item for item in CAPABILITIES if item.capability_id == capability_id)
        code = base.section_names[0].split(" ", 1)[0]
        reading_only = method in READING_ONLY_METHODS
        rule_id = None if reading_only else (
            METHOD_RULES[method][0] if method in METHOD_RULES else rule_meta(capability_id)[0]
        )
        rows.append({
            "knowledge_id": f"ds.{code}.{method}",
            "kind": "method",
            "section_code": code,
            "section_title": sections[code]["title"],
            "method": method,
            "label": METHOD_NAMES.get(method, method),
            "capability_id": f"{capability_id}:{method}",
            "base_capability_id": capability_id,
            "rule_id": rule_id,
            "reading_only": reading_only,
            "verify_status": "not_applicable" if reading_only else ("ready" if rule_id else "missing"),
            "verify_reason": (
                "课程内只要求阅读/理解，不进入独立验证。" if reading_only
                else "已有确定性方法规则；仍需教师审校与真实未见题证据。" if rule_id
                else "缺少方法级验证规则。"
            ),
            "evidence_refs": [
                "backend/app/services/learning_goal_focus.py",
                "backend/app/services/learning_section_rules.py",
                "backend/tests/test_learning_method_rules.py",
            ],
            "evaluation_modes": modes_for(code, method),
        })
    return rows


def _focus_items(sections: dict[str, dict]) -> list[dict]:
    names = {
        FOREST_CAPABILITY: ("5.5", "forest", "一般树与森林遍历", FOREST_RULE),
        SHORTEST_CAPABILITY: ("6.5", "unweighted_shortest_path", "用 BFS 求无权图最短路径", SHORTEST_RULE),
    }
    rows = []
    for capability_id, (code, method, label, rule_id) in names.items():
        rows.append({
            "knowledge_id": f"ds.{code}.{method}",
            "kind": "focus",
            "section_code": code,
            "section_title": sections[code]["title"],
            "method": method,
            "label": label,
            "capability_id": capability_id,
            "base_capability_id": capability_id,
            "rule_id": rule_id,
            "reading_only": False,
            "verify_status": "ready" if has_verification_rule(capability_id) else "missing",
            "verify_reason": "已有专用确定性规则；仍需教师审校与真实未见题证据。",
            "evidence_refs": [
                "backend/app/services/learning_focus_rules.py",
                "backend/app/services/learning_goal_capabilities.py",
                "backend/tests/test_learning_goal_phase_a.py",
            ],
            "evaluation_modes": modes_for(code, method),
        })
    return rows


def _gaps(items: list[dict]) -> list[dict]:
    covered_focus = {row["knowledge_id"] for row in items if row["kind"] == "focus"}
    rows: list[dict] = []
    for gap in _GAPS:
        if gap.section == "5.5" and any(key.startswith("ds.5.5.") for key in covered_focus):
            continue
        rows.append({
            "section_code": gap.section,
            "title": gap.title,
            "kind": "method_gap",
            "source": "learning_goal_focus._GAPS",
            "reason": "目标命中后明确提示暂无独立验证题，不能用小节通用题判通过。",
            "status": "missing",
        })
    for gap in FOCUSED_TARGETS:
        if gap.section == "5.5" and any(key.startswith("ds.5.5.") for key in covered_focus):
            continue
        if gap.section == "6.5" and any(key.startswith("ds.6.5.") for key in covered_focus):
            continue
        rows.append({
            "section_code": gap.section,
            "title": gap.title,
            "kind": "focus_gap",
            "source": "learning_goal_focus.FOCUSED_TARGETS",
            "reason": "已知细目标，当前基础规则不能代表该目标已覆盖。",
            "status": "missing" if gap.section != "5.5" else "covered_by_focus_rule",
        })
    for code, title, reason in AUDIT_GAPS:
        rows.append({
            "section_code": code,
            "title": title,
            "kind": "audit_gap",
            "source": "A004 2026-11-19 静态审查",
            "reason": reason,
            "status": "missing",
        })
    return rows


def _load_live_snapshot(path: str | None) -> tuple[dict[str, dict], dict] | tuple[None, None]:
    if not path:
        return None, None
    source = Path(path).resolve()
    # 哈希按归一化换行计算：Windows 检出 CRLF、CI 检出 LF 应得到同一指纹。
    raw = source.read_bytes().replace(b"\r\n", b"\n")
    data = json.loads(raw.decode("utf-8"))
    rows = {row["code"]: row for row in data["sections"]}
    try:
        # 清单位于项目根（corpus 的上一级），不是项目根的上一级。
        display_path = source.relative_to(OUTLINE.parents[1]).as_posix()
    except ValueError:
        display_path = str(path).replace("\\", "/")
    meta = {
        "path": display_path,
        "snapshot_version": data["snapshot_version"],
        "generated_at": data["generated_at"],
        "sha256_16": hashlib.sha256(raw).hexdigest()[:16],
        "database": data["database"],
        "counts": data["counts"],
    }
    return rows, meta


def _e2e_meta() -> dict:
    path = OUTLINE.parents[2] / P6_E2E
    if not path.exists():
        return {"path": P6_E2E, "status": "missing"}
    data = json.loads(path.read_text(encoding="utf-8"))
    summary = data.get("summary") or {}
    return {
        "path": P6_E2E,
        "status": summary.get("status", "missing"),
        "chapters": summary.get("chapters", 0),
        "packages": summary.get("packages", 0),
        "variants": summary.get("variants", 0),
        "failures": summary.get("failures"),
    }


def build(live_snapshot_path: str | None = None) -> dict:
    sections = _sections()
    outline, outline_hash = _outline()
    live_by_code, live_meta = _load_live_snapshot(live_snapshot_path)
    outline_by_code = {row["code"]: row["title"] for row in outline}
    missing_titles = [code for code, row in sections.items() if outline_by_code.get(code) != row["title"]]
    if missing_titles:
        raise ValueError(f"教材标题与能力注册表不一致：{missing_titles}")

    methods = _method_items(sections)
    focus = _focus_items(sections)
    gaps = _gaps([*methods, *focus])
    reviewed = reviewed_by_section()
    reviewed_meta = reviewed_summary()
    method_by_code: dict[str, list[dict]] = {}
    for row in [*methods, *focus]:
        method_by_code.setdefault(row["section_code"], []).append(row)
    gaps_by_code: dict[str, list[dict]] = {}
    for row in gaps:
        gaps_by_code.setdefault(row["section_code"], []).append(row)

    items = []
    for code, row in sections.items():
        capability = row["capability"]
        rule_id = f"{capability.verification_rule}" if capability.verification_rule else None
        has_rule = has_verification_rule(capability.capability_id)
        has_direct_question = code != "5.7"
        independent = code not in CONCEPT_OR_TEMPLATE
        live = (live_by_code or {}).get(code)
        textbook = {
            "source": "corpus/数据结构教材.md",
            "section_present": True,
            "chunk_visibility": "requires_live_db",
        }
        practice = {
            "has_direct_question_snapshot": has_direct_question,
            "snapshot_as_of": "2026-11-08",
            "snapshot_source": PRACTICE_SNAPSHOT,
            "live_counts": "requires_live_db",
            "reviewed_question_count": len(reviewed.get(code, ())),
            "reviewed_teacher_review": teacher_review_status(),
        }
        if live:
            textbook.update({
                "chunk_visibility": "verified_live_db",
                **live["textbook"],
            })
            practice.update({
                "live_counts": "verified_live_db",
                "live_total": live["questions"]["total"],
                "live_visible": live["questions"]["visible"],
                "live_shared_hidden": live["questions"]["shared_hidden"],
                "live_private": live["questions"]["private"],
                "has_direct_question_live": live["questions"]["visible"] > 0,
            })
        read_status = {
            "status": "partial",
            "reason": "教材原文存在；实时切片数、可见性和锚定需实库核对。",
        }
        practice_status = {
            "status": "missing" if not has_direct_question else "partial",
            "reason": (
                "2026-11-08 快照显示无直接关联题；当前题库需实库复核。"
                if not has_direct_question else
                "有历史关联题快照，但题源、可见性和方法匹配需实库复核。"
            ),
        }
        if live:
            visible_chunks = live["textbook"]["visible_chunk_count"]
            read_status = {
                "status": "ready" if visible_chunks > 0 else "missing",
                "reason": (
                    f"实库可见教材切片 {visible_chunks} 条；章节路径已锚定。"
                    if visible_chunks > 0 else "实库没有可见教材切片。"
                ),
            }
            visible_questions = live["questions"]["visible"]
            practice_status = {
                "status": "missing" if visible_questions == 0 else "partial",
                "reason": (
                    "实库没有按本节练习节点挂接的可见题；不能用整节通用题替代。"
                    if visible_questions == 0 else
                    f"实库可见关联题 {visible_questions} 道；题源、方法匹配和教师审校仍需复核。"
                ),
            }
        items.append({
            "knowledge_id": f"ds.{code}",
            "kind": "section",
            "section_code": code,
            "section_title": row["title"],
            "chapter": int(code.split(".")[0]),
            "graph_uid": live["uid"] if live else None,
            "chapter_uid": live.get("chapter_uid") if live else None,
            "graph_uid_status": "verified_live_db" if live else "requires_live_db",
            "capability_id": capability.capability_id,
            "capability_version": capability.version,
            "action": capability.action,
            "method": capability.method,
            "reviewed_in_code": capability.reviewed,
            "rule_id": rule_id,
            "rule_available": has_rule,
            "independent_recompute": "yes" if independent else "no",
            "capability_scope": "method_level" if method_by_code.get(code) else "generic_only",
            "textbook": textbook,
            "practice": practice,
            "dimension_status": {
                "read": read_status,
                "tutor": {"status": "manual_review", "reason": "来源隔离已有工程验证；教学内容尚未教师签核。"},
                "practice": practice_status,
                "verify": {
                    "status": "partial",
                    "reason": (
                        "已有整节确定性规则；该小节只有概念/固定模板，不能等同于方法级教学验证。"
                        if not independent else
                        "已有整节确定性规则；方法级缺口见 gaps，且尚无教师审校与真实未见题证据。"
                    ),
                },
                "review": {"status": "partial", "reason": "有通用 SM-2 路径；方法级延迟复测和真实数据未验证。"},
            },
            "method_items": method_by_code.get(code, []),
            "evaluation_modes": sorted({
                *modes_for(code),
                *(mode for method_item in method_by_code.get(code, [])
                  for mode in method_item.get("evaluation_modes", ())),
            }),
            "reviewed_questions": {
                "count": len(reviewed.get(code, ())),
                "teacher_review": teacher_review_status(),
                "source": "backend/app/services/learning_reviewed_questions.py",
            },
            "gaps": gaps_by_code.get(code, []),
            "evidence_refs": [
                "backend/app/services/learning_capabilities.py",
                "backend/app/services/learning_section_rules.py",
                "backend/app/services/learning_verification_rules.py",
                "backend/app/services/learning_reviewed_questions.py",
                "backend/app/services/learning_evaluation_methods.py",
                "backend/tests/test_learning_section_rules.py",
                PRACTICE_SNAPSHOT,
            ],
        })

    version = f"{FROZEN_AT}+{COVERAGE_REVISION}+outline:{outline_hash}"
    if live_meta:
        version += f"+live:{live_meta['generated_at'][:10]}"
    return {
        "schema_version": COVERAGE_SCHEMA,
        "coverage_version": version,
        "frozen_at": FROZEN_AT,
        "scope": {
            "course": "数据结构",
            "chapters": 8,
            "sections": 47,
            "includes": "概念、方法、先修、教材、题源、工具、验证与复习维度",
            "excludes": "408 其他科目、教师/班级/管理员角色、课程范围外的扩展知识点",
        },
        "sources": {
            "outline": "corpus/数据结构教材.md",
            "outline_sha256_16": outline_hash,
            "capabilities": "backend/app/services/learning_capabilities.py",
            "section_rules": "backend/app/services/learning_section_rules.py",
            "verification_rules": "backend/app/services/learning_verification_rules.py",
            "focus_rules": "backend/app/services/learning_focus_rules.py",
            "goal_focus": "backend/app/services/learning_goal_focus.py",
            "reviewed_questions": "backend/app/services/learning_reviewed_questions.py",
            "evaluation_methods": "backend/app/services/learning_evaluation_methods.py",
            "method_support": "backend/app/services/learning_method_support.py",
            "p6_e2e": P6_E2E,
            "practice_snapshot": PRACTICE_SNAPSHOT,
            "live_snapshot": live_meta,
            "graph_uid": (
                "verified_live_db: 47 个小节 UID 来自当前 AGE 图谱。"
                if live_meta else
                "requires_live_db: 本地仓库 dump 为 013 旧快照，不能作为当前 UID 权威。"
            ),
        },
        "denominator": {
            "sections": len(items),
            "method_items": len(methods),
            "focus_items": len(focus),
            "sections_with_method_level": sum(1 for item in items if item["capability_scope"] == "method_level"),
            "generic_only_sections": sum(1 for item in items if item["capability_scope"] == "generic_only"),
            "reading_only_methods": sorted(READING_ONLY_METHODS),
            "gaps": len(gaps),
            "reviewed_questions": reviewed_meta["questions"],
            "evaluation_modes": len(EVALUATION_METHODS),
            "p6_methods": len(SUPPORTS),
        },
        "summary": {
            "all_sections_have_base_rule": all(item["rule_available"] for item in items),
            "sections_without_independent_recompute": sorted(
                item["section_code"] for item in items if item["independent_recompute"] == "no"
            ),
            "sections_without_direct_question_snapshot": sorted(
                item["section_code"] for item in items if not item["practice"]["has_direct_question_snapshot"]
            ),
            "method_level_sections": sorted(
                item["section_code"] for item in items if item["capability_scope"] == "method_level"
            ),
            "live_sections": len(live_by_code or {}),
            "live_visible_chunks": sum(
                item["textbook"].get("visible_chunk_count", 0) for item in items
            ),
            "live_visible_questions": sum(
                item["practice"].get("live_visible", 0) for item in items
            ),
            "sections_without_live_question": sorted(
                item["section_code"] for item in items
                if item["practice"].get("live_visible") == 0
            ),
            "sections_with_less_than_3_live_questions": sorted(
                item["section_code"] for item in items
                if 0 <= item["practice"].get("live_visible", 0) < 3
            ),
            "reviewed_questions_total": sum(
                item["reviewed_questions"]["count"] for item in items
            ),
            "sections_with_less_than_3_reviewed_questions": sorted(
                item["section_code"] for item in items
                if item["reviewed_questions"]["count"] < 3
            ),
            "teacher_review_pending_sections": 0 if teacher_review_status() == "owner_confirmed" else len(items),
            "teacher_review_status": teacher_review_status(),
            "evaluation_mode_sections": sum(
                1 for item in items if len(item["evaluation_modes"]) > 1
            ),
            "p6_e2e": _e2e_meta(),
            "status_note": "read/practice 的实库可见性已回填；reviewed 题库为机器核验，教师审校仍 pending；verify/tutor/review 仍需真实未见题与试学。",
        },
        "items": items,
        "gaps": gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, help="输出 JSON 路径")
    parser.add_argument("--live-snapshot", help="可选：实库覆盖快照 JSON")
    args = parser.parse_args()
    data = build(args.live_snapshot)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已导出 {len(data['items'])} 个小节、{data['denominator']['method_items']} 个方法、"
          f"{data['denominator']['focus_items']} 个细目标 -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
