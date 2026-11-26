"""教学效果评测骨架：按场景评分提示依赖、独立通过、迁移和延迟保持。

不调用模型、不模拟学生；真实评测由外部脚本或人工填入 Transcript。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

EVAL_VERSION = "teaching-eval/1.1.0"


class TeachingPersona(BaseModel):
    """第一人称评测用学生画像；隐藏 mastery/误区不进入被测系统。"""

    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    level: Literal["novice", "uneven", "strong", "slow"] = "novice"
    background: str = Field(default="", max_length=300)
    known: list[str] = Field(default_factory=list, max_length=12)
    gaps: list[str] = Field(default_factory=list, max_length=12)
    preferences: list[str] = Field(default_factory=list, max_length=8)


class TeachingScenario(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9:_-]+$")
    tags: list[str] = Field(min_length=1, max_length=8)
    prompt: str = Field(min_length=1, max_length=500)
    persona_id: str | None = Field(default=None, max_length=80)
    max_hint_calls: int = Field(default=1, ge=0, le=10)
    required: list[str] = Field(default_factory=lambda: ["independent"], max_length=5)


class TeachingEvalSet(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    schema_version: str = EVAL_VERSION
    created_at: str = ""
    boundary: str = ""
    personas: list[TeachingPersona] = Field(default_factory=list, max_length=40)
    cases: list[TeachingScenario] = Field(min_length=8, max_length=100)


class TeachingTranscript(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    scenario_id: str
    persona_id: str | None = Field(default=None, max_length=80)
    hint_calls: int = Field(default=0, ge=0)
    independent_passed: bool = False
    transfer_passed: bool = False
    delayed_passed: bool = False
    pre_test_score: float | None = Field(default=None, ge=0, le=1)
    post_test_score: float | None = Field(default=None, ge=0, le=1)
    delayed_test_score: float | None = Field(default=None, ge=0, le=1)
    first_stuck: str = ""
    elapsed_seconds: int = Field(default=0, ge=0)
    notes: str = ""


class TeachingEvalResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    scenario_id: str
    passed: bool
    learning_gain: float | None = Field(default=None, ge=-1, le=1)
    failures: list[str] = Field(default_factory=list)


class TeachingEvalSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int
    passed: int
    failed: int
    independent_rate: float = Field(default=0, ge=0, le=1)
    transfer_rate: float = Field(default=0, ge=0, le=1)
    delayed_rate: float = Field(default=0, ge=0, le=1)
    avg_hint_calls: float = Field(default=0, ge=0)
    learning_gain: float | None = Field(default=None, ge=-1, le=1)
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
    persona_ids = [item.id for item in data.personas]
    if len(persona_ids) != len(set(persona_ids)):
        raise ValueError("教学评测集存在重复学生画像 ID")
    known = set(persona_ids)
    missing = [item.persona_id for item in data.cases
               if item.persona_id and item.persona_id not in known]
    if missing:
        raise ValueError(f"评测场景引用了不存在的学生画像：{missing}")
    return data


def _gain(transcript: TeachingTranscript) -> float | None:
    if transcript.pre_test_score is None or transcript.post_test_score is None:
        return None
    return round(max(-1.0, min(1.0, transcript.post_test_score - transcript.pre_test_score)), 4)


def score_transcript(scenario: TeachingScenario, transcript: TeachingTranscript) -> TeachingEvalResult:
    if transcript.scenario_id != scenario.id:
        return TeachingEvalResult(
            scenario_id=scenario.id, passed=False,
            failures=[f"记录场景 {transcript.scenario_id} 与评测场景不一致"],
        )
    failures: list[str] = []
    if scenario.persona_id and transcript.persona_id and transcript.persona_id != scenario.persona_id:
        failures.append("记录学生画像与评测场景不一致")
    if transcript.hint_calls > scenario.max_hint_calls:
        failures.append(f"提示次数 {transcript.hint_calls} 超过上限 {scenario.max_hint_calls}")
    if "independent" in scenario.required and not transcript.independent_passed:
        failures.append("未独立通过")
    if "transfer" in scenario.required and not transcript.transfer_passed:
        failures.append("变式迁移未通过")
    if "delayed" in scenario.required and not transcript.delayed_passed:
        failures.append("隔日复验未通过")
    return TeachingEvalResult(
        scenario_id=scenario.id, passed=not failures,
        learning_gain=_gain(transcript), failures=failures,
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
    total = len(results)
    passed = sum(1 for item in results if item.passed)
    gains = [item.learning_gain for item in results if item.learning_gain is not None]
    return TeachingEvalSummary(
        total=total, passed=passed, failed=total - passed,
        independent_rate=(round(sum(1 for item in transcripts if item.independent_passed) / total, 4)
                          if total else 0),
        transfer_rate=(round(sum(1 for item in transcripts if item.transfer_passed) / total, 4)
                       if total else 0),
        delayed_rate=(round(sum(1 for item in transcripts if item.delayed_passed) / total, 4)
                      if total else 0),
        avg_hint_calls=(round(sum(item.hint_calls for item in transcripts) / total, 2)
                        if total else 0),
        learning_gain=(round(sum(gains) / len(gains), 4) if gains else None),
        failures=[item for item in results if not item.passed],
    )
