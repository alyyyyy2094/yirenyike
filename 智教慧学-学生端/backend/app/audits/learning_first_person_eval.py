"""第一人称教学评测 harness：隐藏画像 + 多轮对话 + 未见题评分。

这里是确定性学生模拟，不是模型调用、不是真人学习增益。它只负责把
persona/scenario 展开成带学生回合、提示等级、首次卡点和退出原因的
transcript，交给 `learning_teaching_eval` 用同一套评分口径处理。
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from app.services.learning_teaching_eval import (
    TeachingDialogueTurn,
    TeachingEvalSet,
    TeachingPersona,
    TeachingScenario,
    TeachingTranscript,
    summarize,
)

FIRST_PERSON_VERSION = "first-person-eval/1.0.0"
LEVEL_BASE = {"novice": 0.38, "slow": 0.42, "uneven": 0.55, "strong": 0.74}
_HINTS = {
    1: "先指出你会检查的位置，不用急着算完整答案。",
    2: "提示：把‘已发现’和‘已出队’分开，再看看当前状态。",
    3: "给一个做法：先写出这一步的状态，再对照你的记录。",
    4: "看一个部分示例：只处理当前这一步，下一步由你补。",
    5: "我完整讲一遍，然后你换一个同类输入重做。",
}


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


@dataclass(frozen=True)
class FirstPersonResult:
    transcript: TeachingTranscript
    turns: int
    hint_calls: int
    exit_reason: str


def _turn(role: str, text: str, *, hint_rung: int = 0, correct: bool | None = None,
          transfer: bool = False, delayed: bool = False) -> TeachingDialogueTurn:
    return TeachingDialogueTurn(
        role=role, text=text[:1000], hint_rung=hint_rung,
        correct=correct, transfer=transfer, delayed=delayed,
    )


def simulate_persona(persona: TeachingPersona, scenario: TeachingScenario, *,
                     seed: str = "first-person-20261201",
                     max_turns: int = 16) -> FirstPersonResult:
    """按隐藏水平和误区模拟一次多轮辅导；不调用模型、不写数据库。"""
    rng = random.Random(f"{seed}:{persona.id}:{scenario.id}")
    max_turns = max(4, min(16, max_turns))
    mastery = _clamp(LEVEL_BASE.get(persona.level, 0.45) - 0.04 * len(persona.gaps))
    misconception = persona.gaps[0] if persona.gaps else "第一步判断"
    dialogue: list[TeachingDialogueTurn] = [
        _turn("student", scenario.prompt),
        _turn("tutor", "先别急着看答案。说说你第一步会检查什么，以及为什么。"),
    ]
    hint_calls = 0
    first_stuck = ""
    independent = False
    transfer = False
    delayed = False
    exit_reason = "max_turns"

    def student_attempt(*, is_transfer: bool = False, hint_rung: int = 0) -> bool:
        nonlocal first_stuck
        probability = mastery + (0.14 * hint_rung if hint_rung else 0)
        if is_transfer:
            probability -= 0.08
        correct = rng.random() < _clamp(probability)
        if not correct and not first_stuck:
            first_stuck = misconception
        dialogue.append(_turn(
            "student",
            ("换个同类输入，我再推一次。" if is_transfer else
             "按提示再试一次，我先写当前状态。"),
            hint_rung=hint_rung, correct=correct, transfer=is_transfer,
        ))
        return correct

    independent = student_attempt()
    while (not independent and hint_calls < scenario.max_hint_calls
           and len(dialogue) < max_turns):
        hint_calls += 1
        rung = min(5, hint_calls)
        dialogue.append(_turn("tutor", _HINTS[rung], hint_rung=rung))
        independent = student_attempt(hint_rung=rung)
    if not independent:
        exit_reason = "stuck" if hint_calls >= scenario.max_hint_calls else "max_turns"
    else:
        dialogue.append(_turn("tutor", "这次做对了。换一个未见输入，独立做一次迁移题。"))
        transfer = student_attempt(is_transfer=True)
        if not transfer and hint_calls < scenario.max_hint_calls and len(dialogue) < max_turns:
            hint_calls += 1
            rung = min(5, hint_calls)
            dialogue.append(_turn("tutor", _HINTS[rung], hint_rung=rung))
            transfer = student_attempt(is_transfer=True, hint_rung=rung)
        if transfer:
            exit_reason = "completed"
            delayed = rng.random() < _clamp(mastery - 0.03)
            dialogue.append(_turn(
                "student",
                "我合上资料再复述一次关键区别。",
                transfer=True, correct=True, delayed=True,
            ))
        else:
            exit_reason = "stuck" if hint_calls >= scenario.max_hint_calls else "max_turns"

    pre_score = _clamp(mastery - 0.12 + rng.uniform(-0.05, 0.05))
    post_score = _clamp(pre_score + (0.35 if independent else 0.08)
                        + (0.06 if transfer else 0) + rng.uniform(-0.04, 0.04))
    delayed_score = _clamp(post_score - 0.04) if delayed else None
    transcript = TeachingTranscript(
        scenario_id=scenario.id,
        persona_id=persona.id,
        hint_calls=min(hint_calls, scenario.max_hint_calls),
        independent_passed=independent,
        transfer_passed=transfer,
        delayed_passed=delayed,
        pre_test_score=round(pre_score, 3),
        post_test_score=round(post_score, 3),
        delayed_test_score=round(delayed_score, 3) if delayed_score is not None else None,
        first_stuck=first_stuck,
        elapsed_seconds=max(1, len(dialogue) * 20 + hint_calls * 15),
        exit_reason=exit_reason,  # type: ignore[arg-type]
        dialogue=dialogue,
        notes="第一人称确定性模拟；只用于分支覆盖和评测 harness，不是真人学习增益。",
    )
    return FirstPersonResult(
        transcript=transcript,
        turns=len(dialogue),
        hint_calls=hint_calls,
        exit_reason=exit_reason,
    )


def run_first_person(eval_set: TeachingEvalSet, *, seed: str = "first-person-20261201",
                     max_turns: int = 16) -> dict:
    personas = {item.id: item for item in eval_set.personas}
    scenarios = [case for case in eval_set.cases if case.persona_id in personas]
    results = [
        simulate_persona(personas[case.persona_id], case, seed=seed, max_turns=max_turns)
        for case in scenarios
    ]
    transcripts = [item.transcript for item in results]
    summary = summarize(eval_set, transcripts)
    return {
        "schema_version": FIRST_PERSON_VERSION,
        "boundary": "确定性第一人称模拟，只用于分支覆盖和策略对比，不是真人学习增益。",
        "seed": seed,
        "personas": len(personas),
        "scenarios": len(scenarios),
        "results": [
            {
                "persona_id": item.transcript.persona_id,
                "scenario_id": item.transcript.scenario_id,
                "turns": item.turns,
                "hint_calls": item.hint_calls,
                "exit_reason": item.exit_reason,
                "transcript": item.transcript.model_dump(mode="json"),
            }
            for item in results
        ],
        "summary": summary.model_dump(mode="json"),
    }
