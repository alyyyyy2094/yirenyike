"""教学效果评测骨架：按场景评分提示依赖、独立通过、迁移和延迟保持。

不调用模型、不模拟学生；真实评测由外部脚本或人工填入 Transcript。
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

EVAL_VERSION = "teaching-eval/1.0.0"


class TeachingScenario(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    tags: list[str] = Field(min_length=1, max_length=8)
    prompt: str = Field(min_length=1, max_length=500)
    max_hint_calls: int = Field(default=1, ge=0, le=10)
    required: list[str] = Field(default_factory=lambda: ["independent"], max_length=5)


class TeachingEvalSet(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    schema_version: str = EVAL_VERSION
    created_at: str = ""
    boundary: str = ""
    cases: list[TeachingScenario] = Field(min_length=8, max_length=100)


class TeachingTranscript(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    scenario_id: str
    hint_calls: int = Field(default=0, ge=0)
    independent_passed: bool = False
    transfer_passed: bool = False
    delayed_passed: bool = False
    first_stuck: str = ""
    elapsed_seconds: int = Field(default=0, ge=0)
    notes: str = ""


class TeachingEvalResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    scenario_id: str
    passed: bool
    failures: list[str] = Field(default_factory=list)


class TeachingEvalSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int
    passed: int
    failed: int
    failures: list[TeachingEvalResult] = Field(default_factory=list)


def load_eval_set(path: str | Path) -> TeachingEvalSet:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        data = TeachingEvalSet.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"教学评测集格式错误：{exc}") from exc
    ids = [item.id for item in data.cases]
    if len(ids) != len(set(ids)):
        raise ValueError("教学评测集存在重复 ID")
    return data


def score_transcript(scenario: TeachingScenario, transcript: TeachingTranscript) -> TeachingEvalResult:
    if transcript.scenario_id != scenario.id:
        return TeachingEvalResult(
            scenario_id=scenario.id, passed=False,
            failures=[f"记录场景 {transcript.scenario_id} 与评测场景不一致"],
        )
    failures: list[str] = []
    if transcript.hint_calls > scenario.max_hint_calls:
        failures.append(f"提示次数 {transcript.hint_calls} 超过上限 {scenario.max_hint_calls}")
    if "independent" in scenario.required and not transcript.independent_passed:
        failures.append("未独立通过")
    if "transfer" in scenario.required and not transcript.transfer_passed:
        failures.append("变式迁移未通过")
    if "delayed" in scenario.required and not transcript.delayed_passed:
        failures.append("隔日复验未通过")
    return TeachingEvalResult(
        scenario_id=scenario.id, passed=not failures, failures=failures,
    )


def summarize(eval_set: TeachingEvalSet, transcripts: list[TeachingTranscript]) -> TeachingEvalSummary:
    by_id = {item.id: item for item in eval_set.cases}
    results: list[TeachingEvalResult] = []
    for transcript in transcripts:
        scenario = by_id.get(transcript.scenario_id)
        if scenario is None:
            results.append(TeachingEvalResult(
                scenario_id=transcript.scenario_id, passed=False, failures=["场景不在评测集内"],
            ))
        else:
            results.append(score_transcript(scenario, transcript))
    passed = sum(1 for item in results if item.passed)
    return TeachingEvalSummary(
        total=len(results), passed=passed, failed=len(results) - passed,
        failures=[item for item in results if not item.passed],
    )
