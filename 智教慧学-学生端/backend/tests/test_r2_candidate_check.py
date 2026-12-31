"""独立检查器的离线反例，不依赖浏览器和模型。"""
import pytest

from tools import r2_candidate_check as gate


def reports():
    summary = {"decision": "GO", "source": {"sha256": gate.HASHES["original"][0]}, "groups": {}, "totals": {"pass": 168}}
    obs = {"decision": "GO", "source": dict(summary["source"]), "groups": {}}
    lines = []
    for group in gate.HASHES:
        summary["groups"][group] = dict(rows=56, main_rows=36, manual_rows=0,
                                        counts={"pass": 56}, artifact=gate.identity(group))
        rows = obs["groups"][group] = []
        for spec, (path, kind, restore) in gate.SPECS.items():
            for width in gate.WIDTHS:
                captures = []
                for key, index in gate.expected(spec, width):
                    q = gate.STATES[index]
                    captures.append(dict(key=key, verdict="pass", diagram=dict(verdict="pass"),
                                         actual_index=index, actual_queue=list(q), done=index == 5,
                                         visible="队列：" + (q or "空")))
                line = dict(group=group, spec=spec, path=path, kind=kind, width=width, step=len(path), verdict="pass")
                lines.append(line)
                steps = [dict(step=i, op=op, verdict="pass", diagram=dict(verdict="pass"))
                         for i, op in enumerate(path, 1)]
                row = dict(captures[-1], spec=spec, restore_after=restore, manual=False, steps=steps,
                           captures=captures, evidence_keys=[x["key"] for x in captures],
                           artifact=gate.identity(group))
                rows.append({**line, **row})
    return summary, obs, lines, dict(decision="GO", manual_required=[], auto_rejected_diagram=[])


def test_complete_and_execution_independent():
    data = reports()
    assert gate.audit(*data, "success")["decision"] == "GO"
    for execution in ("unknown", "failed"):
        assert gate.audit(*data, execution)["decision"] == "待核"


@pytest.mark.parametrize("field", ["version", "baseline", "fragment_sha256", "assembled_sha256"])
def test_wrong_artifact(field):
    data = reports()
    data[1]["groups"]["bound"][0]["artifact"][field] = "wrong"
    assert gate.audit(*data, "success")["decision"] == "NO-GO"


@pytest.mark.parametrize("verdict", ["fail", "unsafe", "insufficient"])
def test_nested_verdict(verdict):
    data = reports()
    data[1]["groups"]["controls"][-1]["captures"][0]["diagram"]["verdict"] = verdict
    result = gate.audit(*data, "success")
    assert result["execution"] == "success"
    assert result["decision"] == ("待核" if verdict == "insufficient" else "NO-GO")


@pytest.mark.parametrize("case", ["manual", "duplicate", "missing", "empty", "restore", "line", "artifact", "steps"])
def test_incomplete(case):
    data = reports()
    rows = data[1]["groups"]["original"]
    if case == "manual":
        data[3]["manual_required"].append({"width": 360})
    elif case == "duplicate":
        rows[-1] = rows[0]
    elif case == "missing":
        rows.pop()
    elif case == "empty":
        rows.clear()
    elif case == "restore":
        next(r for r in rows if r["spec"] == "restore_nn")["captures"].pop()
    elif case == "line":
        data[2].pop()
    elif case == "artifact":
        rows[0].pop("artifact")
    else:
        rows[-1]["steps"].clear()
    assert gate.audit(*data, "success")["decision"] == "待核"


def test_missing_report(tmp_path):
    assert gate.inspect(tmp_path, "success")["decision"] == "待核"


@pytest.mark.parametrize("case,decision", [("clean", "GO"), ("unsafe", "NO-GO"), ("manual", "待核")])
def test_auto_check_preserves_execution(monkeypatch, tmp_path, case, decision):
    directory = tmp_path / "new"

    def fake_run(cmd, **kwargs):
        directory.mkdir()
        summary, obs, lines, manual = reports()
        if case == "unsafe":
            obs["groups"]["original"][-1]["verdict"] = "unsafe"
        elif case == "manual":
            manual["manual_required"].append({"width": 360})
        for name, data in (("summary", summary), ("observations", obs), ("manual_checklist", manual)):
            (directory / (name + ".json")).write_text(gate.json.dumps(data), encoding="utf-8")
        (directory / "verdicts.jsonl").write_text("\n".join(map(gate.json.dumps, lines)), encoding="utf-8")
        return gate.subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(gate.subprocess, "run", fake_run)
    result = gate.run_comparison(directory)
    assert result["execution"] == "success" and result["decision"] == decision
    assert gate.json.loads((directory / "candidate_decision.json").read_text(encoding="utf-8")) == result
    assert gate.run_comparison(directory)["execution"] == "failed"


@pytest.mark.parametrize("case", ["summary", "observation", "manual", "group", "spec"])
def test_upstream_disagreement_blocks_go(case):
    data = reports()
    if case == "summary":
        data[0]["decision"] = "NO-GO"
    elif case == "observation":
        data[1]["structural_errors"] = ["多余分组"]
    elif case == "manual":
        data[3]["decision"] = "待核"
    elif case == "group":
        data[0]["groups"]["controls"]["errors"] = ["错绑"]
    else:
        data[2][0]["spec"] = "restore_nn"
    assert gate.audit(*data, "success")["decision"] != "GO"
