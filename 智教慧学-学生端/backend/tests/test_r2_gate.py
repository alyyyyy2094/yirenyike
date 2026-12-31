"""R2-G 联跑门槛离线自测：合成行、临时目录与进程内替身，不调用浏览器或模型。"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

import test_r1_compare as gate


GROUPS = ("original", "controls", "bound")
IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}
WIDTHS = (360, 390, 768, 960)
STATES = ("", "D", "DE", "E", "EF", "F")
SPECS = (
    ("initial", "", "initial", None),
    ("N", "N", "main", None),
    ("NN", "NN", "main", None),
    ("NNN", "NNN", "main", 2),
    ("NNNN", "NNNN", "main", 2),
    ("NNNNN", "NNNNN", "main", 2),
    ("NNNB", "NNNB", "main", 2),
    ("NF", "NF", "main", None),
    ("FB", "FB", "main", None),
    ("NNZ", "NNZ", "main", 2),
    ("F", "F", "prefix", None),
    ("restore_nn", "NN", "restore", 2),
    ("NNNBN", "NNNBN", "continuation", None),
    ("NNZN", "NNZN", "continuation", None),
)
BASELINE = "a7418230e7b263af78ebf16de205833b2cf31561"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _move(index, op):
    return {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[op]


def _points(name, path, restore, width):
    index = 0
    yield f"{name}|{width}|0|initial", index
    for step, op in enumerate(path, 1):
        index = _move(index, op)
        yield f"{name}|{width}|{step}|click", index
        if restore == step:
            yield f"{name}|{width}|{step}|restore", index


def _state(index):
    queue = STATES[index]
    return {
        "actual_index": index,
        "actual_queue": list(queue),
        "done": index == 5,
        "visible": "队列：" + (queue or "空"),
    }


def _diagram():
    return {"verdict": "pass", "reason": "", "manual": False, "cells": [], "markers": [], "controls": []}


def _row(name, path, kind, restore, width):
    points = list(_points(name, path, restore, width))
    steps = []
    index = 0
    for step, op in enumerate(path, 1):
        index = _move(index, op)
        state = _state(index)
        steps.append({
            "step": step,
            "op": op,
            "index": state["actual_index"],
            "expected_index": state["actual_index"],
            "queue": state["actual_queue"],
            "actual_queue": state["actual_queue"],
            "done": state["done"],
            "visible": state["visible"],
            "explanation": "",
            "raw_line": None,
            "verdict": "pass",
            "reason": "",
            "diagram": _diagram(),
        })
    final = _state(points[-1][1])
    captures = []
    for key, index in points:
        state = _state(index)
        captures.append({
            "key": key,
            "verdict": "pass",
            "diagram": _diagram(),
            "visible": state["visible"],
            "actual_queue": state["actual_queue"],
            "actual_index": state["actual_index"],
            "done": state["done"],
        })
    return {
        "spec": name,
        "path": path,
        "kind": kind,
        "width": width,
        "step": len(path),
        "restore_after": restore,
        "queue": final["actual_queue"],
        "visible": final["visible"],
        "actual_index": final["actual_index"],
        "actual_queue": final["actual_queue"],
        "done": final["done"],
        "explanation": "",
        "raw_line": None,
        "verdict": "pass",
        "reason": "",
        "manual": False,
        "diagram": _diagram(),
        "steps": steps,
        "evidence_keys": [key for key, _ in points],
        "captures": captures,
        "failure": None,
        "first_failure": None,
    }


def _full_rows():
    return [_row(name, path, kind, restore, width)
            for name, path, kind, restore in SPECS for width in WIDTHS]


def _full_results():
    return {group: _full_rows() for group in GROUPS}


def _find(rows, name, width):
    return next(row for row in rows if row["spec"] == name and row["width"] == width)


def _setup(monkeypatch, tmp_path, *, rows=None, collect_only=True, drop_groups=(),
           version=None, assemble=None, expected_assemble=None, build_error=None):
    source = "<!doctype html><p>synthetic r2 gate source</p>"
    product_data = {
        "original": source,
        "controls": source + "<!--controls-->",
        "bound": source + "<!--bound-->",
    }
    for group in drop_groups:
        product_data.pop(group, None)
    nominal_assemble = expected_assemble or (lambda fragment: fragment + "<!--assembled-->")
    actual_assemble = assemble or nominal_assemble
    if version is not None:
        monkeypatch.setattr(gate, "ARTIFACT_VERSION", version)
    expected_hashes = {}
    for group in GROUPS:
        fragment = product_data.get(group)
        if isinstance(fragment, str):
            try:
                assembled = nominal_assemble(fragment)
            except Exception:
                assembled = ""
            expected_hashes[group] = (
                _sha(fragment),
                _sha(assembled) if isinstance(assembled, str) else "",
            )
        else:
            expected_hashes[group] = ("", "")
    monkeypatch.setattr(gate, "EXPECTED_HASHES", expected_hashes)
    calls = {"build": [], "evaluate": [], "assemble": []}

    def fake_build(raw):
        calls["build"].append(raw)
        if build_error is not None:
            raise build_error
        return copy.deepcopy(product_data)

    fragment_to_group = {}
    for group in GROUPS:
        fragment = product_data.get(group)
        if isinstance(fragment, str) and fragment not in fragment_to_group:
            fragment_to_group[fragment] = group
    rows_map = _full_results() if rows is None else rows

    def fake_evaluate(fragment, ids):
        calls["evaluate"].append((fragment, copy.deepcopy(ids)))
        group = fragment_to_group.get(fragment)
        value = rows_map.get(group, []) if isinstance(rows_map, dict) else []
        if callable(value):
            return value(fragment, ids)
        return copy.deepcopy(value)

    view_module = types.ModuleType("r1_view")
    view_module.build = fake_build
    judge_module = types.ModuleType("r1_judge")
    judge_module.evaluate = fake_evaluate
    monkeypatch.setitem(sys.modules, "r1_view", view_module)
    monkeypatch.setitem(sys.modules, "r1_judge", judge_module)

    def fake_assemble(fragment):
        calls["assemble"].append(fragment)
        return actual_assemble(fragment)

    monkeypatch.setattr(gate, "_assemble", fake_assemble)
    reply = tmp_path / "reply.json"
    reply.write_text(json.dumps({"html": source}), encoding="utf-8")
    out_dir = tmp_path / "out"
    monkeypatch.setenv("R1_COMPARE", "1")
    monkeypatch.setenv("R1_SOURCE", str(reply))
    monkeypatch.setenv("R1_OUT", str(out_dir))
    if collect_only:
        monkeypatch.setenv("R2_COLLECT_ONLY", "1")
    else:
        monkeypatch.delenv("R2_COLLECT_ONLY", raising=False)
    return {
        "source": source,
        "product": product_data,
        "rows": rows_map,
        "out_dir": out_dir,
        "calls": calls,
    }


def _load(out_dir):
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    observations = json.loads((out_dir / "observations.json").read_text(encoding="utf-8"))
    verdicts = [
        json.loads(line)
        for line in (out_dir / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    manual = json.loads((out_dir / "manual_checklist.json").read_text(encoding="utf-8"))
    return summary, observations, verdicts, manual


@pytest.mark.parametrize("collect_only", [True, False])
def test_full_valid_168_rows_can_pass(monkeypatch, tmp_path, capsys, collect_only):
    env = _setup(monkeypatch, tmp_path, collect_only=collect_only)
    gate.test_r1_compare_groups()
    output = capsys.readouterr().out
    if collect_only:
        assert "仅收集，候选未判定" in output
    else:
        assert "仅收集，候选未判定" not in output
    out = env["out_dir"]
    for name in ("summary.json", "observations.json", "verdicts.jsonl", "manual_checklist.json"):
        assert (out / name).is_file()
    summary, observations, verdicts, manual = _load(out)
    assert summary["decision"] == "GO"
    assert summary["errors"] == []
    assert summary["pending"] == []
    assert summary["structural_errors"] == []
    assert summary["totals"] == {"pass": 168, "fail": 0, "insufficient": 0, "unsafe": 0}
    assert len(verdicts) == 168
    assert manual["manual_required"] == []
    assert manual["auto_rejected_diagram"] == []
    assert env["calls"]["build"] == [env["source"]]
    assert [call[0] for call in env["calls"]["evaluate"]] == [env["product"][g] for g in GROUPS]
    assert [call[1] for call in env["calls"]["evaluate"]] == [IDS, IDS, IDS]
    for group in GROUPS:
        header = summary["groups"][group]
        assert header["rows"] == 56
        assert header["main_rows"] == 36
        assert len(header["main_combos"]) == 36
        assert header["manual_rows"] == 0
        assert header["first_failure"] is None
        fragment = env["product"][group]
        assembled = fragment + "<!--assembled-->"
        artifact = header["artifact"]
        assert artifact["version"] == "fifo-v1/" + group
        assert artifact["baseline"] == BASELINE
        assert artifact["fragment_sha256"] == _sha(fragment)
        assert artifact["assembled_sha256"] == _sha(assembled)
        assert artifact["fragment_bytes"] == len(fragment.encode("utf-8"))
        assert artifact["assembled_bytes"] == len(assembled.encode("utf-8"))
        rows = observations["groups"][group]
        assert len(rows) == 56
        for row in rows:
            assert row["artifact"]["version"] == "fifo-v1/" + group
            assert row["artifact"]["fragment_sha256"] == artifact["fragment_sha256"]
            assert row["artifact"]["assembled_sha256"] == artifact["assembled_sha256"]


@pytest.mark.parametrize("collect_only", [True, False])
def test_empty_table_rejected(monkeypatch, tmp_path, capsys, collect_only):
    env = _setup(monkeypatch, tmp_path, rows={g: [] for g in GROUPS}, collect_only=collect_only)
    if collect_only:
        gate.test_r1_compare_groups()
        assert "仅收集，候选未判定" in capsys.readouterr().out
    else:
        with pytest.raises(AssertionError):
            gate.test_r1_compare_groups()
    summary, observations, verdicts, manual = _load(env["out_dir"])
    assert summary["decision"] != "GO"
    assert summary["totals"]["pass"] == 0
    assert summary["structural_errors"]
    assert any("缺用例" in item for item in summary["pending"])
    assert all(summary["groups"][g]["rows"] == 0 for g in GROUPS)
    assert all(observations["groups"][g] == [] for g in GROUPS)
    assert verdicts == []
    assert manual["manual_required"] == []


def test_same_count_duplicates_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["original"][1] = copy.deepcopy(rows["original"][0])
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert summary["groups"]["original"]["rows"] == 56
    assert any("重复用例" in item for item in summary["errors"])


def test_missing_group_rejected(monkeypatch, tmp_path):
    env = _setup(monkeypatch, tmp_path, drop_groups=("bound",))
    gate.test_r1_compare_groups()
    summary, observations, _, _ = _load(env["out_dir"])
    assert summary["decision"] != "GO"
    assert any("缺少分组" in item for item in summary["pending"])
    assert any("缺组" in item for item in summary["structural_errors"])
    assert summary["groups"]["bound"]["rows"] == 0
    assert observations["groups"]["bound"] == []


def test_wrong_group_row_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["controls"][0]["group"] = "bound"
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("组名" in item for item in summary["errors"])


def test_only_appended_row_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["bound"].append(copy.deepcopy(rows["bound"][0]))
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] != "GO"
    assert summary["groups"]["bound"]["rows"] == 57
    assert any("重复用例" in item for item in summary["errors"])
    assert any("行数 57" in item for item in summary["pending"])


def test_appended_unknown_row_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["original"].append({"spec": "EXTRA", "width": 360, "verdict": "pass"})
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("未冻结用例" in item for item in summary["errors"])


def test_path_evidence_mismatch_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    target = _find(rows["bound"], "NN", 360)
    other = _find(rows["bound"], "NNN", 360)
    target["evidence_keys"] = list(other["evidence_keys"])
    target["captures"] = copy.deepcopy(other["captures"])
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("证据" in item or "观测" in item for item in summary["errors"])


def test_missing_restore_capture_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    target = _find(rows["bound"], "restore_nn", 360)
    target["captures"].pop()
    target["evidence_keys"].pop()
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("取证" in item or "观测" in item or "证据" in item for item in summary["errors"])


def test_missing_step_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    target = _find(rows["original"], "NNN", 390)
    target["steps"].pop()
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("步骤" in item for item in summary["errors"])


def test_missing_width_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["controls"] = [row for row in rows["controls"] if row["width"] != 960]
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] != "GO"
    assert summary["groups"]["controls"]["rows"] == 42
    assert any("缺用例" in item or "行数 42" in item for item in summary["pending"])


def test_manual_pass_row_rejected_and_preserved(monkeypatch, tmp_path):
    rows = _full_results()
    target = rows["original"][5]
    target["manual"] = True
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, observations, _, manual = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("人工" in item for item in summary["errors"] + summary["pending"])
    assert len(manual["manual_required"]) == 1
    assert manual["manual_required"][0]["spec"] == target["spec"]
    assert any(row.get("manual") is True for row in observations["groups"]["original"])


def test_manual_insufficient_pending_preserved(monkeypatch, tmp_path):
    rows = _full_results()
    target = rows["bound"][7]
    target["verdict"] = "insufficient"
    target["manual"] = True
    target["first_failure"] = {"reason": "待人工目检"}
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, manual = _load(env["out_dir"])
    assert summary["decision"] == "待核"
    assert summary["totals"]["insufficient"] == 1
    assert len(manual["manual_required"]) == 1
    assert manual["manual_required"][0]["spec"] == target["spec"]


def test_unsafe_verdict_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["bound"][3]["verdict"] = "unsafe"
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert summary["totals"]["unsafe"] == 1
    assert any("unsafe" in item for item in summary["errors"])


def test_forged_pass_with_step_failure_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["controls"][10]["steps"][0]["verdict"] = "fail"
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("步骤" in item and "伪造" in item for item in summary["errors"])


def test_damaged_rows_keep_readable_reason(monkeypatch, tmp_path, capsys):
    rows = {
        "original": [{"spec": "NN", "width": 360}],
        "controls": [{"verdict": "pass"}],
        "bound": "not-a-list",
    }
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    assert "仅收集，候选未判定" in capsys.readouterr().out
    summary, observations, verdicts, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert summary["errors"] and all(isinstance(item, str) for item in summary["errors"])
    assert summary["pending"] and all(isinstance(item, str) for item in summary["pending"])
    assert summary["structural_errors"]
    assert observations["groups"]["bound"] == []
    assert len(verdicts) == 2


def test_evaluate_exception_keeps_reports(monkeypatch, tmp_path):
    rows = _full_results()

    def boom(fragment, ids):
        raise RuntimeError("模拟判据异常")

    rows["bound"] = boom
    env = _setup(monkeypatch, tmp_path, rows=rows, collect_only=True)
    with pytest.raises(RuntimeError):
        gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("执行异常" in item for item in summary["errors"])
    assert any("模拟判据异常" in item for item in summary["errors"])


def test_build_exception_keeps_reports(monkeypatch, tmp_path):
    env = _setup(monkeypatch, tmp_path, build_error=ValueError("模拟构建异常"), collect_only=True)
    with pytest.raises(ValueError):
        gate.test_r1_compare_groups()
    summary, observations, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("执行异常" in item for item in summary["errors"])
    assert all(observations["groups"][g] == [] for g in GROUPS)


@pytest.mark.parametrize("collect_only", [True, False])
def test_existing_output_directory_rejected(monkeypatch, tmp_path, collect_only):
    env = _setup(monkeypatch, tmp_path, collect_only=collect_only)
    out = env["out_dir"]
    out.mkdir(parents=True)
    marker = out / "marker.txt"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        gate.test_r1_compare_groups()
    assert marker.read_text(encoding="utf-8") == "keep"
    assert not (out / "summary.json").exists()
    assert not (out / "observations.json").exists()


def test_version_conflict_rejected(monkeypatch, tmp_path):
    env = _setup(monkeypatch, tmp_path, version="fifo-v2/")
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("version" in item for item in summary["errors"])


def test_assembled_conflict_rejected(monkeypatch, tmp_path):
    env = _setup(monkeypatch, tmp_path, assemble=lambda fragment: fragment + "<!--tampered-->")
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("assembled_sha256" in item for item in summary["errors"])


def test_row_group_digest_mismatch_rejected(monkeypatch, tmp_path):
    rows = _full_results()
    rows["original"][0]["artifact"] = {
        "version": "fifo-v1/original",
        "baseline": BASELINE,
        "fragment_sha256": "0" * 64,
        "assembled_sha256": "0" * 64,
    }
    env = _setup(monkeypatch, tmp_path, rows=rows)
    gate.test_r1_compare_groups()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert any("行与组摘要不一致" in item for item in summary["errors"])


def test_main_entry_nonzero_on_failing_candidate(monkeypatch, tmp_path):
    rows = _full_results()
    rows["original"][0]["verdict"] = "fail"
    env = _setup(monkeypatch, tmp_path, rows=rows, collect_only=False)
    with pytest.raises(AssertionError):
        gate.main()
    summary, _, _, _ = _load(env["out_dir"])
    assert summary["decision"] == "NO-GO"
    assert summary["totals"]["fail"] == 1


def test_main_requires_r1_compare(monkeypatch, tmp_path):
    monkeypatch.delenv("R1_COMPARE", raising=False)
    out = tmp_path / "out"
    monkeypatch.setenv("R1_OUT", str(out))
    with pytest.raises(SystemExit):
        gate.main()
    assert not out.exists()


def test_script_entry_disabled_and_bad_source(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    script = backend / "tests" / "test_r1_compare.py"
    env = dict(os.environ)
    env["R1_COMPARE"] = "0"
    env.pop("R2_COLLECT_ONLY", None)
    out = tmp_path / "out-disabled"
    env["R1_OUT"] = str(out)
    proc = subprocess.run(
        [sys.executable, "-B", str(script)],
        cwd=str(backend), env=env, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode != 0
    assert "仅 R1_COMPARE=1 时启用" in proc.stdout + proc.stderr
    assert not out.exists()
    env2 = dict(os.environ)
    env2["R1_COMPARE"] = "1"
    env2["R1_SOURCE"] = "not-json"
    out2 = tmp_path / "out-bad"
    env2["R1_OUT"] = str(out2)
    proc2 = subprocess.run(
        [sys.executable, "-B", str(script)],
        cwd=str(backend), env=env2, capture_output=True, text=True, timeout=60,
    )
    assert proc2.returncode != 0
    assert "R1_SOURCE" in proc2.stdout + proc2.stderr
    assert not out2.exists()


def test_pytest_entry_skips_without_r1_compare(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["R1_COMPARE"] = "0"
    env.pop("R2_COLLECT_ONLY", None)
    out = tmp_path / "out-skip"
    env["R1_OUT"] = str(out)
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q",
         "tests/test_r1_compare.py", "-rs"],
        cwd=str(backend), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0
    assert "skipped" in proc.stdout
    assert not out.exists()
