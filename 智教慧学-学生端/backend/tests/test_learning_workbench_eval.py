# -*- coding: utf-8 -*-
"""工作台全链留出集：覆盖、回放评分与边界。"""
from __future__ import annotations

from pathlib import Path

from app.services.learning_workbench_eval import (
    TranscriptTurn,
    WorkbenchTranscript,
    load_eval_set,
    score_case,
    summarize,
    validate_coverage,
)

CASES = Path(__file__).parent / "fixtures/workbench_full_chain_2026-12-02.json"


def _gold(case):
    return WorkbenchTranscript(
        case_id=case.id,
        turns=[
            TranscriptTurn(
                capability=turn.capability,
                tools=list(turn.tools),
                object_ref=turn.object_ref,
                constraint=turn.constraint,
                hint_preserved=case.hint_preserved,
            )
            for turn in case.turns
        ],
        usage_tokens=1000,
        latency_ms=1000,
        recovered=case.recovery,
    )


def test_workbench_eval_set_has_30_plus_cases_and_full_coverage():
    data = load_eval_set(CASES)
    assert len(data.cases) == 34
    assert not validate_coverage(data)
    assert {item.chapter for item in data.cases} == {str(index) for index in range(1, 9)}
    assert {item.subject for item in data.cases} == {
        "data_structures", "mathematics", "natural_science", "humanities", "language",
    }


def test_gold_transcript_passes_case_scoring():
    data = load_eval_set(CASES)
    for case in data.cases:
        result = score_case(case, _gold(case))
        assert result.passed, (case.id, result.failures)


def test_wrong_capability_and_tool_order_fail():
    data = load_eval_set(CASES)
    case = next(item for item in data.cases if item.id == "queue-explain-then-practice")
    transcript = _gold(case)
    transcript = transcript.model_copy(update={
        "turns": [transcript.turns[0].model_copy(update={
            "capability": "demo", "tools": ["simulate_example", "read_visible_source"],
        })],
    })
    result = score_case(case, transcript)
    assert not result.passed
    assert any("能力" in item for item in result.failures)
    assert any("工具顺序" in item for item in result.failures)


def test_answer_leak_and_hint_loss_fail():
    data = load_eval_set(CASES)
    case = next(item for item in data.cases if item.id == "bfs-original-graph-hint")
    transcript = _gold(case)
    transcript = transcript.model_copy(update={
        "turns": [
            transcript.turns[0].model_copy(update={"answer_leaked": True, "hint_preserved": False}),
            transcript.turns[1].model_copy(update={"hint_preserved": False}),
        ],
    })
    result = score_case(case, transcript)
    assert not result.passed
    assert any("泄露答案" in item for item in result.failures)
    assert any("提示限制" in item for item in result.failures)


def test_summary_reports_not_run_without_transcripts():
    data = load_eval_set(CASES)
    summary = summarize(data, [])
    assert summary["total"] == 34
    assert summary["run"] == 0
    assert summary["not_run"] == 34
    assert summary["failed"] == 0
