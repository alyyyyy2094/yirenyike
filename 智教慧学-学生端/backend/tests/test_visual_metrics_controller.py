"""独立复算重叠任务的首跑、稳定性、缺失及修复分母。"""
from tools.visual_metrics import build_report


def test_interleaved_batch():
    manifest = [dict(id=str(i), key=i < 10, group="合成") for i in range(60)]
    outcomes = ["first"] * 36 + ["recovered"] * 15 + ["partial"] * 6 + ["failed"] * 3
    rows = [dict(id=str(i), run=r, outcome=outcomes[i] if r == 1 else "first",
                 repair=i >= 36, start_ms=i, elapsed_ms=i + 1,
                 prompt_tokens=1, completion_tokens=2, unknown_calls=0)
            for i in range(60) for r in ([1, 2, 3] if i < 10 else [1])]
    report = build_report(manifest, list(reversed(rows)))
    first = report["first_run"]["total"]
    assert first["repair_success_rate"] == 15 / 24
    assert first["timing"]["p95_ms"] == 57
    assert first["timing"]["median_ms"] == 30.5
    assert first["timing"]["wall_clock_ms"] == 119
    assert report["metrics_gates_passed"] and not report["release_pass"]
    assert report["repeats"]["total"]["denominator"] == 20
    rows[1]["outcome"] = rows[2]["outcome"] = "failed"
    assert not build_report(manifest, rows)["gates"]["key_stability"]["passed"]
    missing = build_report(manifest, rows[1:])
    assert missing["first_run"]["total"]["denominator"] == 60
    assert not missing["gates"]["batch_evidence"]["passed"]
