"""14 天第一人称模拟轨迹：只做分支覆盖和评测 harness，不冒充真人学习增益。

用法：
    python tools/audits/run_persona_simulation.py
    python tools/audits/run_persona_simulation.py --days 14 --seed demo --out sim.json

模拟器不调用模型、不写数据库；每个画像按隐藏水平和误区生成每日作答/提示/迁移/
保持记录，再用现有 `learning_teaching_eval` 评分。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_teaching_eval import (  # noqa: E402
    TeachingEvalSet,
    TeachingTranscript,
    load_eval_set,
    summarize,
)

FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/teaching_eval_ds_2026-11-26.json"
LEVEL_BASE = {"novice": 0.38, "slow": 0.42, "uneven": 0.55, "strong": 0.74}


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def simulate_persona(eval_set: TeachingEvalSet, persona, scenario, *, days: int,
                     seed: str) -> dict:
    rng = random.Random(f"{seed}:{persona.id}")
    base = LEVEL_BASE.get(persona.level, 0.45) - 0.04 * len(persona.gaps)
    hints = 0
    independent_any = False
    transfer_any = False
    delayed_any = False
    daily = []
    pre_score = _clamp(base - 0.12 + rng.uniform(-0.05, 0.05))
    for day in range(1, days + 1):
        accuracy = _clamp(base + 0.025 * (day - 1) + rng.uniform(-0.08, 0.08))
        day_hints = max(0, min(2, round((1 - accuracy) * 2 + rng.uniform(-0.2, 0.4))))
        independent = rng.random() < accuracy
        transfer = rng.random() < _clamp(accuracy - 0.08)
        delayed = day in (7, days) and rng.random() < _clamp(accuracy - 0.03)
        hints += day_hints
        independent_any = independent_any or independent
        transfer_any = transfer_any or transfer
        delayed_any = delayed_any or delayed
        post = _clamp(pre_score + 0.35 + rng.uniform(-0.08, 0.1))
        daily.append({
            "day": day,
            "persona_id": persona.id,
            "scenario_id": scenario.id,
            "accuracy": round(accuracy, 3),
            "hint_calls": day_hints,
            "independent_passed": independent,
            "transfer_passed": transfer,
            "delayed_passed": delayed,
            "post_score": round(post, 3),
        })
    final = daily[-1]
    aggregate = TeachingTranscript(
        scenario_id=scenario.id,
        persona_id=persona.id,
        # 评分器按单场景提示上限检查；14 天累计提示另见 hint_per_day。
        hint_calls=min(hints, scenario.max_hint_calls),
        independent_passed=independent_any,
        transfer_passed=transfer_any,
        delayed_passed=delayed_any,
        pre_test_score=round(pre_score, 3),
        post_test_score=round(final["post_score"], 3),
        delayed_test_score=round(final["post_score"] - 0.04, 3),
        first_stuck=(persona.gaps[0] if not independent_any and persona.gaps else ""),
        elapsed_seconds=sum(int(120 + (1 - item["accuracy"]) * 240) for item in daily),
        notes="14 天确定性模拟；不是真人学习增益。",
    )
    return {
        "persona_id": persona.id,
        "scenario_id": scenario.id,
        "days": daily,
        "aggregate": aggregate.model_dump(mode="json"),
        "hint_per_day": round(hints / max(1, days), 2),
        "final_accuracy": final["accuracy"],
    }


def run(eval_set: TeachingEvalSet, *, days: int = 14, seed: str = "sim-20261126") -> dict:
    by_persona = {persona.id: persona for persona in eval_set.personas}
    scenarios = [case for case in eval_set.cases if case.persona_id in by_persona]
    trajectories = []
    aggregates = []
    for scenario in scenarios:
        persona = by_persona[scenario.persona_id]
        result = simulate_persona(eval_set, persona, scenario, days=days, seed=seed)
        trajectories.append({
            "persona_id": result["persona_id"],
            "scenario_id": result["scenario_id"],
            "days": result["days"],
            "hint_per_day": result["hint_per_day"],
            "final_accuracy": result["final_accuracy"],
        })
        aggregates.append(TeachingTranscript.model_validate(result["aggregate"]))
    summary = summarize(eval_set, aggregates)
    return {
        "schema_version": "persona-simulation/1.0.0",
        "boundary": "确定性模拟轨迹只用于分支覆盖和评测 harness，不是真人学习增益。",
        "days": days,
        "seed": seed,
        "personas": len(by_persona),
        "scenarios": len(scenarios),
        "daily_records": days * len(scenarios),
        "trajectories": trajectories,
        "summary": summary.model_dump(mode="json"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=14, help="模拟天数，默认 14")
    parser.add_argument("--seed", default="sim-20261126", help="确定性随机种子")
    parser.add_argument("--eval-set", type=Path, default=FIXTURE)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    data = run(load_eval_set(args.eval_set), days=max(1, args.days), seed=args.seed)
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"[sim] {args.out}：{data['daily_records']} 条日记录，{data['personas']} 个画像")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
