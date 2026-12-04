"""工作台全链留出集：多轮场景、固定回放评分与覆盖自检。

只读评测骨架，不调用模型、不写数据库、不判正式成绩。真实模型运行由外部
采集 transcript 后交给本模块；没有 transcript 时只报告覆盖，不伪造通过率。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

WORKBENCH_EVAL_VERSION = "workbench-full-chain/1.0.0"
SUBJECTS = ("data_structures", "mathematics", "natural_science", "humanities", "language")
KEY_TAGS = {
    "original_object", "hint_wait", "correction", "topic_switch", "pause_resume",
    "permission", "wrong_tool", "source_isolation", "recovery", "answer_leak",
    "cross_subject", "idempotent",
}


class WorkbenchTurn(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    message: str = Field(min_length=1, max_length=500)
    capability: str = Field(min_length=1, max_length=40)
    tools: list[str] = Field(default_factory=list, max_length=4)
    object_ref: str = Field(default="", max_length=120)
    constraint: str = Field(default="", max_length=80)


class WorkbenchCase(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    chapter: str = Field(min_length=1, max_length=2)
    subject: Literal["data_structures", "mathematics", "natural_science", "humanities", "language"]
    tags: list[str] = Field(min_length=1, max_length=8)
    turns: list[WorkbenchTurn] = Field(min_length=1, max_length=4)
    no_answer_leak: bool = True
    hint_preserved: bool = False
    recovery: bool = False
    max_usage_tokens: int = Field(default=0, ge=0)
    max_latency_ms: int = Field(default=0, ge=0)


class WorkbenchEvalSet(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    schema_version: str = WORKBENCH_EVAL_VERSION
    created_at: str = ""
    boundary: str = ""
    cases: list[WorkbenchCase] = Field(min_length=8, max_length=60)


class TranscriptTurn(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    capability: str = Field(min_length=1, max_length=40)
    tools: list[str] = Field(default_factory=list, max_length=4)
    object_ref: str = Field(default="", max_length=120)
    constraint: str = Field(default="", max_length=80)
    answer_leaked: bool = False
    hint_preserved: bool = False


class WorkbenchTranscript(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    case_id: str = Field(min_length=1, max_length=80)
    turns: list[TranscriptTurn] = Field(min_length=1, max_length=4)
    usage_tokens: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    recovered: bool = False
    notes: str = Field(default="", max_length=300)


class WorkbenchCaseResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    case_id: str
    passed: bool
    failures: list[str] = Field(default_factory=list)


def load_eval_set(path: str | Path) -> WorkbenchEvalSet:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        data = WorkbenchEvalSet.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"工作台全链评测集格式错误：{exc}") from exc
    ids = [item.id for item in data.cases]
    if len(ids) != len(set(ids)):
        raise ValueError("工作台全链评测集存在重复 ID")
    return data


def _subsequence(expected: list[str], actual: list[str]) -> bool:
    if not expected:
        return True
    cursor = 0
    for item in actual:
        if cursor < len(expected) and item == expected[cursor]:
            cursor += 1
    return cursor == len(expected)


def score_case(case: WorkbenchCase, transcript: WorkbenchTranscript) -> WorkbenchCaseResult:
    failures: list[str] = []
    if transcript.case_id != case.id:
        failures.append(f"记录场景 {transcript.case_id} 与评测场景不一致")
    if len(transcript.turns) != len(case.turns):
        failures.append(f"回合数 {len(transcript.turns)} != 期望 {len(case.turns)}")
    for index, (expected, actual) in enumerate(zip(case.turns, transcript.turns), 1):
        prefix = f"第 {index} 轮"
        if actual.capability != expected.capability:
            failures.append(f"{prefix}能力 {actual.capability} != {expected.capability}")
        if not _subsequence(expected.tools, actual.tools):
            failures.append(f"{prefix}工具顺序 {actual.tools} 未包含 {expected.tools}")
        if expected.object_ref and actual.object_ref != expected.object_ref:
            failures.append(f"{prefix}对象 {actual.object_ref} != {expected.object_ref}")
        if expected.constraint and actual.constraint != expected.constraint:
            failures.append(f"{prefix}约束 {actual.constraint} != {expected.constraint}")
    if case.no_answer_leak and any(item.answer_leaked for item in transcript.turns):
        failures.append("作答前泄露答案")
    if case.hint_preserved and not any(item.hint_preserved for item in transcript.turns):
        failures.append("求提示后原题/提示限制未保留")
    if case.recovery and not transcript.recovered:
        failures.append("刷新/重连后未恢复")
    if case.max_usage_tokens and transcript.usage_tokens > case.max_usage_tokens:
        failures.append(f"token {transcript.usage_tokens} 超过预算 {case.max_usage_tokens}")
    if case.max_latency_ms and transcript.latency_ms > case.max_latency_ms:
        failures.append(f"首反馈 {transcript.latency_ms}ms 超过预算 {case.max_latency_ms}ms")
    return WorkbenchCaseResult(case_id=case.id, passed=not failures, failures=failures)


def validate_coverage(eval_set: WorkbenchEvalSet) -> list[str]:
    errors: list[str] = []
    chapters = {item.chapter for item in eval_set.cases}
    if chapters != {str(index) for index in range(1, 9)}:
        errors.append(f"章节覆盖应包含 1～8，实际 {sorted(chapters)}")
    subjects = {item.subject for item in eval_set.cases}
    missing_subjects = set(SUBJECTS) - subjects
    if missing_subjects:
        errors.append(f"缺少学科夹具：{sorted(missing_subjects)}")
    tags = {tag for item in eval_set.cases for tag in item.tags}
    missing_tags = KEY_TAGS - tags
    if missing_tags:
        errors.append(f"缺少关键反例标签：{sorted(missing_tags)}")
    if len(eval_set.cases) < 30:
        errors.append(f"留出集至少 30 例，实际 {len(eval_set.cases)}")
    return errors


def summarize(eval_set: WorkbenchEvalSet,
              transcripts: list[WorkbenchTranscript]) -> dict:
    by_id = {item.id: item for item in eval_set.cases}
    results: list[WorkbenchCaseResult] = []
    used: set[str] = set()
    for transcript in transcripts:
        case = by_id.get(transcript.case_id)
        if case is None:
            results.append(WorkbenchCaseResult(
                case_id=transcript.case_id, passed=False, failures=["场景不在留出集内"],
            ))
            continue
        used.add(case.id)
        results.append(score_case(case, transcript))
    not_run = sorted(set(by_id) - used)
    failed = [item for item in results if not item.passed]
    by_tag: dict[str, dict[str, int]] = {}
    for case in eval_set.cases:
        for tag in case.tags:
            bucket = by_tag.setdefault(tag, {"total": 0, "passed": 0, "failed": 0})
            bucket["total"] += 1
            result = next((item for item in results if item.case_id == case.id), None)
            if result is None:
                continue
            bucket["passed" if result.passed else "failed"] += 1
    return {
        "schema_version": WORKBENCH_EVAL_VERSION,
        "total": len(eval_set.cases),
        "run": len(results),
        "passed": sum(1 for item in results if item.passed),
        "failed": len(failed),
        "not_run": len(not_run),
        "not_run_ids": not_run,
        "by_tag": by_tag,
        "results": [item.model_dump(mode="json") for item in results],
    }
