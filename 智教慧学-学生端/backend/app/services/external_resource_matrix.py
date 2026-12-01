# -*- coding: utf-8 -*-
"""外部阅读/练习来源的逐节许可与覆盖矩阵。

只读聚合 `learning_public_resources`、`learning_external_exercises` 与
`learning_source_review`，不访问外网、不写业务表。用途：

- 逐节检查是否有教材/讲义入口、练习入口、中文来源和至少两个发布者；
- 逐条列出许可决定、允许用途和替代链接；
- 把“有链接”与“可站内带练/正式验证”分开，避免把 link_only 当授权改编。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.services.learning_external_exercises import EXTERNAL_EXERCISES
from app.services.learning_public_resources import EXERCISE_COLLECTIONS, RESOURCES
from app.services.learning_reference_search import catalogued_legacy_rows, catalogued_reference_rows
from app.services.learning_source_review import SOURCE_REVIEWS

DEFAULT_COVERAGE = (
    Path(__file__).resolve().parents[3]
    / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def _covers(code: str, section_codes) -> bool:
    return bool(code) and (
        code in section_codes or f"{code.split('.')[0]}.*" in section_codes
    )


def _review(source_id: str):
    return SOURCE_REVIEWS.get(source_id)


def _reading_entries(code: str) -> list[dict]:
    result = []
    seen: set[str] = set()
    for entry in RESOURCES:
        if not _covers(code, entry.section_codes):
            continue
        review = _review(entry.id)
        seen.add(entry.id)
        result.append({
            "id": entry.id,
            "title": entry.title,
            "publisher": entry.publisher.name,
            "language": entry.publisher.language,
            "url": entry.url,
            "kind": entry.kind,
            "granularity": (
                "section" if code in entry.section_codes
                else "course" if entry.kind in {"course", "exercise_collection"}
                else "chapter"
            ),
            "license_label": review.license_label if review else "",
            "decision": review.decision if review else "unreviewed",
            "allowed_uses": list(review.allowed_uses) if review else [],
            "review_version": review.version if review else "",
        })
    for entry in catalogued_reference_rows():
        if not _covers(code, entry.get("section_codes") or ()) or entry["id"] in seen:
            continue
        seen.add(entry["id"])
        review = _review(entry["id"])
        result.append({
            "id": entry["id"],
            "title": entry["title"],
            "publisher": entry.get("publisher", ""),
            "language": entry.get("language", ""),
            "url": entry["url"],
            "kind": entry.get("kind", "topic"),
            "granularity": "section",
            "license_label": review.license_label if review else "",
            "decision": review.decision if review else "unreviewed",
            "allowed_uses": list(review.allowed_uses) if review else [],
            "review_version": review.version if review else "",
        })
    for entry in catalogued_legacy_rows():
        if not _covers(code, entry.get("section_codes") or ()) or entry["id"] in seen:
            continue
        seen.add(entry["id"])
        review = _review(entry["id"])
        result.append({
            "id": entry["id"],
            "title": entry["title"],
            "publisher": entry.get("publisher", ""),
            "language": entry.get("language", ""),
            "url": entry["url"],
            "kind": entry.get("kind", "topic"),
            "granularity": "section",
            "license_label": review.license_label if review else "",
            "decision": review.decision if review else "unreviewed",
            "allowed_uses": list(review.allowed_uses) if review else [],
            "review_version": review.version if review else "",
        })
    return result


def _exercise_entries(code: str) -> list[dict]:
    result = []
    for entry in EXTERNAL_EXERCISES:
        if str(entry.get("section_code") or "") != code:
            continue
        review = _review(str(entry.get("id") or ""))
        result.append({
            "id": entry.get("id"),
            "title": entry.get("title"),
            "publisher": entry.get("publisher"),
            "language": "英文",
            "url": entry.get("url"),
            "kind": "exercise",
            "granularity": "section",
            "license_label": review.license_label if review else entry.get("license", ""),
            "decision": review.decision if review else "unreviewed",
            "allowed_uses": list(review.allowed_uses) if review else [],
            "review_version": review.version if review else "",
        })
    for entry in EXERCISE_COLLECTIONS:
        if not _covers(code, entry.section_codes):
            continue
        review = _review(entry.id)
        result.append({
            "id": entry.id,
            "title": entry.title,
            "publisher": entry.publisher.name,
            "language": entry.publisher.language,
            "url": entry.url,
            "kind": "exercise_collection",
            "granularity": "course",
            "license_label": review.license_label if review else "",
            "decision": review.decision if review else "unreviewed",
            "allowed_uses": list(review.allowed_uses) if review else [],
            "review_version": review.version if review else "",
        })
    return result


def _publisher_name(value: str | None) -> str:
    name = str(value or "").strip()
    return {
        "Pat Morin": "Open Data Structures · Pat Morin",
        "OpenDSA": "OpenDSA · Virginia Tech",
    }.get(name, name)


def _section_row(item: dict) -> dict[str, Any]:
    code = str(item.get("section_code") or "")
    readings = [row for row in _reading_entries(code) if row.get("decision") in {"link_only", "approved"}]
    exercises = [row for row in _exercise_entries(code) if row.get("decision") in {"link_only", "approved"}]
    publishers = {_publisher_name(row.get("publisher")) for row in (*readings, *exercises) if row.get("publisher")}
    languages = {row["language"] for row in (*readings, *exercises) if row.get("language")}
    approved_practice = [
        row for row in exercises
        if row.get("decision") == "approved" and "inline_practice" in (row.get("allowed_uses") or ())
    ]
    gaps = []
    if not readings:
        gaps.append("没有已登记的教材/讲义阅读入口")
    if not exercises:
        gaps.append("没有已登记的练习入口")
    if len(publishers) < 2:
        gaps.append(f"发布者只有 {len(publishers)} 个，未达每节两个独立来源")
    if "中文" not in languages:
        gaps.append("没有中文入口")
    license_gaps = []
    if not approved_practice:
        license_gaps.append("没有明确允许站内带练/改编的外部练习")
    if (readings or exercises) and all(row.get("decision") == "link_only" for row in (*readings, *exercises)):
        license_gaps.append("来源目前仅 link_only，不能把正文/题面直接入库")
    status = "ready" if not gaps else ("partial" if readings or exercises else "missing")
    specific_readings = sum(1 for row in readings if row.get("granularity") == "section")
    specific_exercises = sum(1 for row in exercises if row.get("granularity") == "section")
    teaching_ready = bool(status == "ready" and approved_practice and specific_exercises > 0)
    return {
        "section_code": code,
        "section_title": item.get("section_title"),
        "chapter": item.get("chapter"),
        "status": status,
        "teaching_ready": teaching_ready,
        "reading_count": len(readings),
        "exercise_count": len(exercises),
        "section_specific_readings": specific_readings,
        "section_specific_exercises": specific_exercises,
        "publisher_count": len(publishers),
        "publishers": sorted(publishers),
        "languages": sorted(languages),
        "approved_inline_practice": len(approved_practice),
        "readings": readings,
        "exercises": exercises,
        "gaps": gaps,
        "license_gaps": license_gaps,
    }


def build_report(coverage_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(coverage_path) if coverage_path else DEFAULT_COVERAGE
    data = json.loads(path.read_text(encoding="utf-8"))
    sections = [_section_row(item) for item in data.get("items") or ()]
    counts = Counter(row["status"] for row in sections)
    projected = {
        str(entry.get("id") or "")
        for row in sections for entry in (*row["readings"], *row["exercises"])
        if entry.get("id")
    }
    unprojected = sorted(set(SOURCE_REVIEWS) - projected)
    gap_counts = Counter()
    license_gap_counts = Counter()
    for row in sections:
        for gap in row["gaps"]:
            gap_counts[gap.split("，")[0]] += 1
        for gap in row["license_gaps"]:
            license_gap_counts[gap.split("，")[0]] += 1
    sources = []
    for source_id, review in sorted(SOURCE_REVIEWS.items()):
        sources.append({
            "id": source_id,
            "license_label": review.license_label,
            "policy_url": review.policy_url,
            "decision": review.decision,
            "allowed_uses": list(review.allowed_uses),
            "version": review.version,
            "alternate_url": review.alternate_url,
        })
    return {
        "schema_version": "external-resource-matrix/1.0.0",
        "source": _relative(path),
        "summary": {
            "sections": len(sections),
            "ready": counts.get("ready", 0),
            "partial": counts.get("partial", 0),
            "missing": counts.get("missing", 0),
            "teaching_ready": sum(1 for row in sections if row["teaching_ready"]),
            "zero_approved_sections": sum(1 for row in sections if not row["approved_inline_practice"]),
            "sources": len(sources),
            "projected_sources": len(projected),
            "unprojected_sources": unprojected,
            "approved": sum(1 for item in sources if item["decision"] == "approved"),
            "link_only": sum(1 for item in sources if item["decision"] == "link_only"),
            "unreviewed": sum(1 for item in sources if item["decision"] not in {"approved", "link_only", "withdrawn"}),
            "gap_counts": dict(gap_counts),
            "license_gap_counts": dict(license_gap_counts),
        },
        "sections": sections,
        "sources": sources,
    }


def to_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# 外部阅读与练习来源逐节许可矩阵（2026-12-01）",
        "",
        "> 类型：审计 | 状态：外链与许可登记 | 创建：2026-12-01 | 更新：2026-12-01 | 负责人：实施 AI Agent",
        "> 只读聚合；`link_only` 不等于允许入库、改编或正式验证。",
        "> 来源：`learning_public_resources.py`、`learning_external_exercises.py`、`learning_source_review.py`。",
        "",
        "## 汇总",
        "",
        f"- 47 小节：ready {summary['ready']}、partial {summary['partial']}、missing {summary['missing']}；teaching_ready {summary['teaching_ready']}（需 approved + 本节专属练习）",
        f"- 来源条目 {summary['sources']}：approved {summary['approved']}、link_only {summary['link_only']}、unreviewed {summary['unreviewed']}；已投影 {summary['projected_sources']}，未投影 {len(summary['unprojected_sources'])}",
        f"- 无 approved 站内带练的小节：{summary['zero_approved_sections']}",
        "",
        "> 阅读/练习列是**外链入口数**，不是本节专属资源数；整课/整章入口见“本节专属”列。",
        "",
        "## 逐节覆盖",
        "",
        "| 小节 | 状态 | 外链阅读 | 外链练习 | 本节专属阅读 | 本节专属练习 | 发布者 | 语言 | approved 站内带练 | 缺口 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ]
    for row in report["sections"]:
        gaps = "；".join(row["gaps"]) or "—"
        lines.append(
            f"| {row['section_code']} {row['section_title']} | {row['status']} | "
            f"{row['reading_count']} | {row['exercise_count']} | "
            f"{row['section_specific_readings']} | {row['section_specific_exercises']} | "
            f"{row['publisher_count']} | {'、'.join(row['languages']) or '—'} | "
            f"{row['approved_inline_practice']} | {gaps} |"
        )
    lines += [
        "",
        "## 来源许可",
        "",
        "| 来源 ID | 许可 | 决定 | 允许用途 | 版本 | 替代链接 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in report["sources"]:
        lines.append(
            f"| `{item['id']}` | {item['license_label']} | {item['decision']} | "
            f"{'、'.join(item['allowed_uses']) or '—'} | {item['version']} | "
            f"{item['alternate_url'] or '—'} |"
        )
    lines += [
        "",
        "## 判读规则",
        "",
        "- `ready`：至少一个外链阅读、一个外链练习、两个发布者、一个中文入口；只表示链接覆盖，不表示可站内教学。",
        "- `teaching_ready`：在 `ready` 基础上，还有 approved 站内带练和本节专属练习；当前只有少数小节满足。",
        "- `partial`：有入口但缺发布者、语言、练习或本节专属资源。",
        "- `missing`：没有阅读或练习入口。",
        "- `link_only`：只能保留原站链接；正文读取、入库、改编和正式验证需单独授权。",
        "- `approved`：仍需按具体条目核对题目/正文范围，不等于整站内容都可复用；公开 API 仍只暴露 link。",
        "",
    ]
    return "\n".join(lines)
