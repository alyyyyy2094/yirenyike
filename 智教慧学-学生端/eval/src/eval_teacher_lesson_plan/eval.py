"""Offline evaluator for the teacher lesson-plan generation contract.

The script follows the shape of the reference ``程序运行包/eval`` scripts,
but deliberately makes no network/model calls.  It accepts either the AI
worker response (``{"draft": ...}``) or the backend lesson-plan object
(``{"content": ...}``) and checks the parts that can be reproduced from
files: knowledge-point coverage, textbook evidence grounding, classroom
structure, the 45-minute budget, classroom Q&A, placeholders and PPTX export.

Example::

    python eval/src/eval_teacher_lesson_plan/eval.py \
      --input data/lesson_plan.json \
      --source data/textbook_section.txt \
      --pptx data/lesson-plan.pptx \
      --knowledge "图,节点,边,遍历" \
      --output eval/eval_data/教案/teacher_lesson_plan_eval.json

The output is JSON and records the reproducible checks and their results.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Iterable
from defusedxml import ElementTree as SafeElementTree
from xml.etree import ElementTree  # noqa: F401  -- 仅用于 ParseError 异常类型


EVALUATOR_VERSION = "teacher-lesson-plan-contract-v1"
DEFAULT_EXPECTED_DURATION = 45
DEFAULT_MIN_QA_PAIRS = 1
DEFAULT_COVERAGE_THRESHOLD = 0.80
DEFAULT_EVIDENCE_THRESHOLD = 0.90
DEFAULT_SCORE_THRESHOLD = 0.85

_PLACEHOLDER_PATTERNS = (
    re.compile(r"待补充|待完善|待填写|请填写|占位|占位符|无配图|纯文字版式", re.I),
    re.compile(r"\b(?:TBD|TODO|PLACEHOLDER|LOREM IPSUM)\b", re.I),
    re.compile(r"(?:任务|问题|活动)[\s\-]*[①②③④⑤1-5](?![\w一-龥])"),
)

_LAYOUT_TO_ROLE = {
    "title": "cover",
    "objectives": "breakdown",
    "review": "transition",
    "knowledge_map": "context",
    "concept": "statement",
    "comparison": "comparison",
    "example": "case",
    "difficulty_focus": "risks",
    "activity": "actions",
    "summary": "closing",
}


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _normalise(value: Any) -> str:
    """Normalise text for deterministic Chinese/English substring checks."""

    text = str(value or "").lower()
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _as_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _extract_draft(payload: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(draft, metadata)`` from the common API/task envelopes."""

    if not isinstance(payload, dict):
        raise ValueError("input JSON must be an object")
    metadata = payload
    for key in ("draft", "content", "lesson_plan", "plan"):
        candidate = payload.get(key)
        if isinstance(candidate, dict) and isinstance(candidate.get("slides"), list):
            return candidate, metadata
    if isinstance(payload.get("slides"), list):
        return payload, metadata
    raise ValueError("could not find a lesson-plan draft with a slides array")


def _slide_teaching(slide: dict[str, Any]) -> dict[str, Any]:
    teaching = slide.get("teaching")
    if isinstance(teaching, dict):
        return teaching
    presentation = ((slide.get("content") or {}).get("presentation") or {})
    teaching = presentation.get("teaching") if isinstance(presentation, dict) else None
    return teaching if isinstance(teaching, dict) else {}


def _slide_field(slide: dict[str, Any], name: str) -> Any:
    """Read both Dashi briefs and persisted LessonPlanSlide fields."""

    teaching = _slide_teaching(slide)
    if name in teaching:
        return teaching[name]
    aliases = {
        "objective": "learning_objective",
        "narrative_job": "narrative_job",
        "student_prompt": "student_prompt",
        "expected_answer": "expected_answer",
        "visual_type": "visual_type",
        "visual_description": "visual_description",
        "source_evidence": "source_evidence",
        "duration_minutes": "duration_minutes",
    }
    key = aliases.get(name, name)
    if key in slide:
        return slide.get(key, "")
    presentation = ((slide.get("content") or {}).get("presentation") or {})
    if isinstance(presentation, dict) and key in presentation:
        return presentation.get(key, "")
    return ""


def _slide_role(slide: dict[str, Any]) -> str:
    role = _text(slide.get("role")).lower()
    if role:
        return role
    return _LAYOUT_TO_ROLE.get(_text(slide.get("layout")).lower(), "")


def _slide_blob(slide: dict[str, Any]) -> str:
    return json.dumps(slide, ensure_ascii=False, default=str)


def _knowledge_points(metadata: dict[str, Any], supplied: Iterable[str] | None) -> list[str]:
    values: list[Any] = list(supplied or [])
    if not values:
        for container in (metadata, metadata.get("request", {})):
            if not isinstance(container, dict):
                continue
            for key in ("required_knowledge", "required_knowledge_points", "knowledge_points", "target_knowledge", "difficult_knowledge"):
                candidate = container.get(key)
                if isinstance(candidate, list):
                    values.extend(candidate)
                    break
            if values:
                break
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, dict):
            value = value.get("name") or value.get("label") or value.get("node_name")
        value = _text(value)
        key = _normalise(value)
        if len(key) >= 2 and key not in seen:
            result.append(value)
            seen.add(key)
    return result


def _source_text(metadata: dict[str, Any], explicit: str) -> str:
    if explicit:
        return explicit
    for container in (metadata, metadata.get("request", {}), metadata.get("source_manifest", {})):
        if not isinstance(container, dict):
            continue
        for key in ("source_text", "chapter_source", "text", "source"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _previous_source_text(metadata: dict[str, Any]) -> str:
    for container in (metadata, metadata.get("request", {}), metadata.get("source_manifest", {})):
        if not isinstance(container, dict):
            continue
        for key in ("previous_source_text", "previous_section_source", "previous_text"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _find_placeholders(value: Any) -> list[str]:
    text = json.dumps(value, ensure_ascii=False, default=str)
    hits: set[str] = set()
    for pattern in _PLACEHOLDER_PATTERNS:
        hits.update(match.group(0) for match in pattern.finditer(text))
    return sorted(hits)


def _inspect_pptx(path: Path | None, expected_count: int) -> dict[str, Any]:
    result: dict[str, Any] = {
        "provided": bool(path),
        "path": str(path) if path else "",
        "exists": bool(path and path.is_file()),
        "slide_count": 0,
        "expected_slide_count": expected_count,
        "all_slides_have_text": False,
        "passed": False,
        "errors": [],
    }
    if path is None:
        result["errors"] = ["pptx path was not provided"]
        return result
    if not path.is_file():
        result["errors"] = ["pptx file does not exist"]
        return result
    namespace = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    try:
        with zipfile.ZipFile(path) as archive:
            names = sorted(
                (name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)),
                key=lambda name: _as_int(re.search(r"slide(\d+)", name).group(1)),
            )
            result["slide_count"] = len(names)
            text_lengths: list[int] = []
            for name in names:
                root = SafeElementTree.fromstring(archive.read(name))
                text = "".join(node.text or "" for node in root.findall(".//a:t", namespace)).strip()
                text_lengths.append(len(_normalise(text)))
            result["all_slides_have_text"] = bool(text_lengths) and all(length >= 12 for length in text_lengths)
            result["passed"] = result["slide_count"] == expected_count and result["all_slides_have_text"]
    except (OSError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        result["errors"] = [f"invalid pptx: {exc}"]
    return result


def evaluate(
    payload: dict[str, Any],
    *,
    source_text: str = "",
    pptx_path: Path | None = None,
    supplied_knowledge: Iterable[str] | None = None,
    expected_slide_count: int | None = None,
    expected_duration: int = DEFAULT_EXPECTED_DURATION,
    min_qa_pairs: int = DEFAULT_MIN_QA_PAIRS,
) -> dict[str, Any]:
    draft, metadata = _extract_draft(payload)
    slides = [item for item in draft.get("slides", []) if isinstance(item, dict)]
    request = metadata.get("request") if isinstance(metadata.get("request"), dict) else {}
    expected_count = expected_slide_count or _as_int(
        metadata.get("slide_count") or request.get("slide_count"), len(slides)
    )
    source = _source_text(metadata, source_text)
    previous_source = _previous_source_text(metadata)
    knowledge = _knowledge_points(metadata, supplied_knowledge)
    slide_blobs = [_slide_blob(slide) for slide in slides]

    matched_knowledge = [
        term for term in knowledge if any(_normalise(term) in _normalise(blob) for blob in slide_blobs)
    ]
    coverage_available = bool(knowledge)
    coverage = len(matched_knowledge) / len(knowledge) if coverage_available else 0.0

    evidence_values: list[str] = []
    for slide in slides:
        raw = _slide_field(slide, "source_evidence")
        if isinstance(raw, list):
            evidence_values.extend(_text(item) for item in raw if _text(item))
    source_norm = _normalise(source)
    previous_norm = _normalise(previous_source)
    valid_evidence = []
    for slide in slides:
        raw_evidence = _slide_field(slide, "source_evidence")
        if not isinstance(raw_evidence, list):
            continue
        haystack = previous_norm if _slide_role(slide) == "transition" and previous_norm else source_norm
        for item in raw_evidence:
            item_text = _text(item)
            if item_text and haystack and _normalise(item_text) in haystack:
                valid_evidence.append(item_text)
    evidence_available = bool(evidence_values and (source.strip() or previous_source.strip()))
    evidence_rate = len(valid_evidence) / len(evidence_values) if evidence_available else 0.0

    durations = [_as_int(_slide_field(slide, "duration_minutes")) for slide in slides]
    duration_total = sum(durations)
    qa_pairs = sum(
        bool(_text(_slide_field(slide, "student_prompt")) and _text(_slide_field(slide, "expected_answer")))
        for slide in slides
    )
    roles = [_slide_role(slide) for slide in slides]
    role_groups = {
        "cover": bool(roles and roles[0] == "cover") and roles.count("cover") == 1,
        "knowledge_context": any(role in {"context", "relationship"} for role in roles),
        "example_or_process": any(role in {"process", "case"} for role in roles),
        "student_activity": "actions" in roles,
        "closing": bool(roles and roles[-1] in {"closing", "result"}),
    }
    placeholder_hits = _find_placeholders(draft)
    pptx = _inspect_pptx(pptx_path, expected_count)

    structure_passed = all(role_groups.values())
    checks = {
        "slide_count": {"actual": len(slides), "expected": expected_count, "passed": len(slides) == expected_count},
        "duration_45_minutes": {"actual": duration_total, "expected": expected_duration, "passed": duration_total == expected_duration},
        "classroom_qa": {"paired_slides": qa_pairs, "minimum": min_qa_pairs, "passed": qa_pairs >= min_qa_pairs},
        "placeholder_free": {"hits": placeholder_hits, "passed": not placeholder_hits},
        "required_structure": {"checks": role_groups, "passed": structure_passed},
        "pptx_export": pptx,
    }

    # Coverage/evidence are scored only when their fixtures are supplied.  A
    # A missing fixture is intentionally a failed gate rather than an assumed
    # 100%, which keeps this evaluator honest for real runs.
    structural_score = sum(bool(item["passed"]) for item in checks.values()) / len(checks)
    weighted_score = 0.30 * coverage + 0.25 * evidence_rate + 0.45 * structural_score
    passed = (
        coverage_available
        and evidence_available
        and coverage >= DEFAULT_COVERAGE_THRESHOLD
        and evidence_rate >= DEFAULT_EVIDENCE_THRESHOLD
        and all(bool(item["passed"]) for item in checks.values())
        and weighted_score >= DEFAULT_SCORE_THRESHOLD
    )
    return {
        "sample_id": str(metadata.get("lesson_plan_id") or metadata.get("task_id") or "single-input"),
        "metric": "教师教案生成契约通过率",
        "metric_key": "teacher_lesson_plan_contract_pass_rate",
        "status": "PASS" if passed else "FAIL",
        "contract_passed": passed,
        "overall_score": round(weighted_score, 4),
        "metrics": {
            "core_knowledge_coverage": {
                "value": round(coverage, 4),
                "matched": len(matched_knowledge),
                "required": len(knowledge),
                "available": coverage_available,
                "threshold": DEFAULT_COVERAGE_THRESHOLD,
                "matched_points": matched_knowledge,
            },
            "textbook_evidence_validity": {
                "value": round(evidence_rate, 4),
                "valid": len(valid_evidence),
                "total": len(evidence_values),
                "available": evidence_available,
                "threshold": DEFAULT_EVIDENCE_THRESHOLD,
            },
            "teaching_contract": {
                "slide_count": len(slides),
                "duration_minutes": duration_total,
                "qa_pairs": qa_pairs,
                "placeholder_hits": len(placeholder_hits),
                "structure_groups_passed": sum(role_groups.values()),
                "structure_groups_total": len(role_groups),
            },
        },
        "checks": checks,
        "evaluated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline teacher lesson-plan contract evaluator")
    parser.add_argument("--input", required=True, type=Path, help="lesson-plan JSON or API response JSON")
    parser.add_argument("--source", type=Path, help="UTF-8 textbook section text/JSON source")
    parser.add_argument("--pptx", type=Path, help="optional exported PPTX to inspect")
    parser.add_argument("--knowledge", action="append", default=[], help="required knowledge point; repeat or use comma-separated values")
    parser.add_argument("--expected-slide-count", type=int)
    parser.add_argument("--expected-duration", type=int, default=DEFAULT_EXPECTED_DURATION)
    parser.add_argument("--min-qa-pairs", type=int, default=DEFAULT_MIN_QA_PAIRS)
    parser.add_argument("--output", type=Path, help="output JSON path (default: timestamped eval/eval_data/教案 file)")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    payload = _read_json(args.input)
    source_text = ""
    if args.source:
        raw = args.source.read_text(encoding="utf-8")
        try:
            parsed = json.loads(raw)
            source_text = parsed if isinstance(parsed, str) else json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            source_text = raw
    knowledge = [term.strip() for value in args.knowledge for term in value.split(",") if term.strip()]
    result = evaluate(
        payload,
        source_text=source_text,
        pptx_path=args.pptx,
        supplied_knowledge=knowledge,
        expected_slide_count=args.expected_slide_count,
        expected_duration=args.expected_duration,
        min_qa_pairs=args.min_qa_pairs,
    )
    output = {
        "evaluator": EVALUATOR_VERSION,
        "metric": "教师教案生成契约通过率",
        "metric_key": "teacher_lesson_plan_contract_pass_rate",
        "input_file": str(args.input),
        "summary": {
            "sample_count": 1,
            "passed_count": int(result["contract_passed"]),
            "failed_count": int(not result["contract_passed"]),
            "pass_rate": 1.0 if result["contract_passed"] else 0.0,
            "mean_score": result["overall_score"],
        },
        "results": [result],
    }
    output_path = args.output or Path("eval/eval_data/教案") / f"teacher_lesson_plan_eval_{_dt.datetime.now():%Y%m%d_%H%M%S}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output["summary"], ensure_ascii=False))
    print(f"评估结果已保存至: {output_path}")


if __name__ == "__main__":
    main()
