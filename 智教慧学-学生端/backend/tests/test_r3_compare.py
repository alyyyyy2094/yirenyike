"""R3 对照入口：读取真实片段与冻结清单，原样保存各组诊断并独立复核。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

GROUPS = ("fifo_local", "fifo_shared", "stack_local", "stack_shared")
BASELINE = "8057b4e70110b3dbeec4c27d421b60b8df0fd4bd"
VERDICTS = ("pass", "fail", "insufficient", "unsafe")


def _decode_source(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少 R3_SOURCE")
    candidate = Path(value)
    text = candidate.read_text(encoding="utf-8") if candidate.is_file() else value
    try:
        current = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("R3_SOURCE 不是合法 JSON") from exc
    for _ in range(4):
        if isinstance(current, str):
            try:
                current = json.loads(current)
            except json.JSONDecodeError as exc:
                raise ValueError("R3_SOURCE 内部 JSON 非法") from exc
            continue
        if isinstance(current, dict):
            if isinstance(current.get("html"), str):
                return current["html"]
            for nested in current.values():
                if not isinstance(nested, str):
                    continue
                try:
                    parsed = json.loads(nested)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict) and isinstance(parsed.get("html"), str):
                    return parsed["html"]
        break
    raise ValueError("R3_SOURCE 中未找到 html")


def _unique(items):
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def _clean(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return str(value)
        return value
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return str(value)


def _dumps(value, indent=None):
    return json.dumps(_clean(value), ensure_ascii=False, allow_nan=False, indent=indent)


def _write_new_file(directory, name, text):
    with open(directory / name, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _read_manifest(value):
    if not isinstance(value, str) or not value.strip():
        return None, None, "缺少 R3_MANIFEST"
    path = Path(value)
    if not path.is_file():
        return None, None, "R3_MANIFEST 文件不存在"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return None, None, f"R3_MANIFEST 不可读：{type(exc).__name__}"
    meta = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, meta, f"R3_MANIFEST 不是合法 JSON：{type(exc).__name__}"
    return manifest, meta, None


def _empty_group_entry(group):
    return {
        "version": "r3.v1/" + group,
        "baseline": BASELINE,
        "layers": None,
        "checks": {
            "placeholder_count": None,
            "injection_exact": None,
            "authored_equals_fragment": None,
            "helper_empty": None,
        },
        "rows": [],
        "errors": [],
        "pending": [],
        "structural": [],
    }


def _group_summary(entry):
    rows = entry["rows"]
    counts = {key: 0 for key in VERDICTS}
    main_rows = 0
    manual_rows = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        verdict = row.get("verdict")
        counts[verdict if verdict in counts else "insufficient"] += 1
        if row.get("kind") == "main":
            main_rows += 1
        if row.get("manual") is True:
            manual_rows += 1
    first = next((row for row in rows if isinstance(row, dict) and row.get("verdict") != "pass"), None)
    return {
        "rows": len(rows),
        "main_rows": main_rows,
        "counts": counts,
        "manual_rows": manual_rows,
        "first_failure": (first.get("first_failure") or first.get("failure")) if first else None,
        "layers": entry.get("layers"),
        "checks": entry.get("checks"),
        "errors": list(entry["errors"]),
        "pending": list(entry["pending"]),
        "structural": list(entry["structural"]),
    }


def run_compare():
    source_html = _decode_source(os.environ.get("R3_SOURCE", ""))
    out_dir = os.environ.get("R3_OUT", "")
    if not isinstance(out_dir, str) or not out_dir.strip():
        raise AssertionError("缺少 R3_OUT")
    directory = Path(out_dir)
    if directory.exists():
        raise FileExistsError("R3_OUT 必须为新目录")
    directory.mkdir(parents=True, exist_ok=False)
    import r1_judge
    import r3_judge
    try:
        import r1_view
    except Exception:
        r1_view = None
    source_sha, source_bytes = hashlib.sha256(source_html.encode("utf-8")).hexdigest(), len(source_html.encode("utf-8"))
    manifest, manifest_meta, manifest_problem = _read_manifest(os.environ.get("R3_MANIFEST", ""))
    groups = {group: _empty_group_entry(group) for group in GROUPS}
    pre_errors = []
    pre_pending = []
    pre_structural = []
    execution = "success"
    failure = None
    if manifest_problem:
        pre_pending.append(manifest_problem)
        pre_structural.append("清单不可用")
    r3_view = None
    try:
        import r3_view  # 仅在 R3_COMPARE=1 入口延迟导入 V
    except Exception as exc:
        execution = "failed"
        failure = exc
        pre_pending.append(f"执行异常：r3_view 不可用 {type(exc).__name__}: {exc}")
        pre_structural.append("执行异常：r3_view")
    product = None
    if r3_view is not None:
        try:
            product = r3_view.build(source_html)
        except Exception as exc:
            execution = "failed"
            failure = exc
            pre_pending.append(f"执行异常：build 不可用 {type(exc).__name__}: {exc}")
            pre_structural.append("执行异常：build")
    if product is not None:
        if not isinstance(product, dict):
            pre_pending.append(f"r3_view.build 未返回对象（实为 {type(product).__name__}）")
            pre_structural.append("产物结构错误")
            product = {}
        extra_groups = [key for key in product if key not in GROUPS]
        if extra_groups:
            pre_pending.append("多余分组：" + "、".join(str(key) for key in extra_groups))
            pre_structural.append("多余分组")
        for group in GROUPS:
            entry = groups[group]
            if group not in product:
                entry["pending"].append("缺少分组")
                entry["structural"].append("缺组")
                continue
            value = product[group]
            if not isinstance(value, dict):
                entry["pending"].append("分组不是对象")
                entry["structural"].append("分组结构错误")
                continue
            authored = value.get("authored")
            fragment = value.get("fragment")
            helper = value.get("helper")
            if not (isinstance(authored, str) and isinstance(fragment, str) and isinstance(helper, str)):
                entry["pending"].append("分组缺 authored/fragment/helper 字符串")
                entry["structural"].append("分组结构错误")
                continue
            assembled = None
            try:
                assembled = r3_judge.pipeline.workspace_trace(fragment, True)
                if not isinstance(assembled, str):
                    entry["pending"].append("装配结果不是字符串")
                    entry["structural"].append("装配结构错误")
                    assembled = None
            except Exception as exc:
                entry["pending"].append(f"装配证据缺失：{type(exc).__name__}: {exc}")
                entry["structural"].append("装配缺失")
            layers = {
                "authored": r3_judge.layer_meta(authored),
                "helper": r3_judge.layer_meta(helper),
                "fragment": r3_judge.layer_meta(fragment),
                "assembled": r3_judge.layer_meta(assembled) if isinstance(assembled, str) else None,
            }
            placeholder_count = authored.count(r3_judge.DISPLAY_PLACEHOLDER)
            checks = {
                "placeholder_count": placeholder_count,
                "injection_exact": fragment == authored.replace(r3_judge.DISPLAY_PLACEHOLDER, helper),
                "authored_equals_fragment": authored == fragment,
                "helper_empty": helper == "",
            }
            entry["layers"] = layers
            entry["checks"] = checks
            if group.endswith("_local"):
                if not (checks["authored_equals_fragment"] and checks["helper_empty"]):
                    entry["errors"].append("本地组须原样且 helper 为空串")
            else:
                if placeholder_count != 1:
                    entry["errors"].append("shared authored 须恰含一个声明占位")
                if not checks["injection_exact"]:
                    entry["errors"].append("shared 片段须只把单一占位替换为 helper")
            try:
                if group.startswith("fifo"):
                    rows = r1_judge.evaluate(fragment, dict(r3_judge.FIFO_IDS))
                else:
                    rows = r3_judge.evaluate_stack(fragment, dict(r3_judge.STACK_IDS))
            except Exception as exc:
                entry["pending"].append(f"判据异常：{type(exc).__name__}: {exc}")
                entry["structural"].append("判据异常")
                if failure is None:
                    failure = exc
                execution = "failed"
                rows = []
            if not isinstance(rows, list):
                entry["pending"].append(f"判据输出不是列表（实为 {type(rows).__name__}）")
                entry["structural"].append("判据输出结构错误")
                rows = []
            entry["rows"] = rows
    fifo_local = product.get("fifo_local") if isinstance(product, dict) else None
    if (isinstance(fifo_local, dict)
            and all(isinstance(fifo_local.get(key), str) for key in ("authored", "fragment", "helper"))):
        if r1_view is None:
            pre_pending.append("无法核对 FIFO local 冻结原片段：r1_view 不可用")
        else:
            try:
                frozen_controls = r1_view.build(source_html)["controls"]
            except Exception as exc:
                pre_pending.append(
                    f"无法核对 FIFO local 冻结原片段：{type(exc).__name__}: {exc}"
                )
            else:
                if (fifo_local["authored"] != frozen_controls
                        or fifo_local["fragment"] != frozen_controls
                        or fifo_local["helper"] != ""):
                    groups["fifo_local"]["errors"].append(
                        "fifo_local 须原样使用第 161 节原片段 controls"
                    )
    shared_layers = {}
    for group in ("fifo_shared", "stack_shared"):
        layers = groups[group].get("layers")
        if isinstance(layers, dict) and r3_judge._valid_layer(layers.get("helper")):
            shared_layers[group] = layers["helper"]
    if len(shared_layers) == 2 and not r3_judge._layer_equal(
            shared_layers["fifo_shared"], shared_layers["stack_shared"]):
        for group in ("fifo_shared", "stack_shared"):
            groups[group]["errors"].append("两个 shared 的 helper 不同字节")
    summary_groups = {}
    verdict_rows = []
    manual_items = []
    auto_rejected = []
    totals = {key: 0 for key in VERDICTS}
    for group in GROUPS:
        entry = groups[group]
        header = _group_summary(entry)
        summary_groups[group] = header
        for key in VERDICTS:
            totals[key] += header["counts"][key]
        for row in entry["rows"]:
            if not isinstance(row, dict):
                continue
            verdict_rows.append({
                "group": group,
                "spec": row.get("spec"),
                "path": row.get("path"),
                "width": row.get("width"),
                "step": row.get("step"),
                "kind": row.get("kind"),
                "verdict": row.get("verdict"),
                "reason": row.get("reason"),
                "failure": row.get("failure"),
                "first_failure": row.get("first_failure"),
            })
            if row.get("manual") is True:
                manual_items.append({
                    "group": group,
                    "spec": row.get("spec"),
                    "path": row.get("path"),
                    "width": row.get("width"),
                    "step": row.get("step"),
                    "kind": row.get("kind"),
                    "stack": row.get("stack"),
                    "actual_stack": row.get("actual_stack"),
                    "queue": row.get("queue"),
                    "visible": row.get("visible"),
                    "last": row.get("last"),
                    "actual_last": row.get("actual_last"),
                    "explanation": row.get("explanation"),
                    "reason": row.get("reason"),
                    "diagram": row.get("diagram"),
                    "check": "隔离目检栈底栈顶位置、同值按位置标角色、遮挡、可点击性与恢复后标签",
                })
            diagram = row.get("diagram")
            if isinstance(diagram, dict) and diagram.get("verdict") == "fail":
                auto_rejected.append({
                    "group": group,
                    "spec": row.get("spec"),
                    "path": row.get("path"),
                    "width": row.get("width"),
                    "step": row.get("step"),
                    "reason": diagram.get("reason"),
                })
    first_failure = None
    for group in GROUPS:
        row = next(
            (item for item in groups[group]["rows"] if isinstance(item, dict) and item.get("verdict") != "pass"),
            None,
        )
        if row is not None:
            first_failure = {
                "group": group,
                "spec": row.get("spec"),
                "path": row.get("path"),
                "width": row.get("width"),
                "step": row.get("step"),
                "verdict": row.get("verdict"),
                "reason": row.get("reason"),
                "failure": row.get("first_failure") or row.get("failure"),
            }
            break
    group_errors = {group: _unique(groups[group]["errors"]) for group in GROUPS}
    group_pending = {group: _unique(groups[group]["pending"]) for group in GROUPS}
    top_errors = _unique(pre_errors + [item for group in GROUPS for item in group_errors[group]])
    top_pending = _unique(pre_pending + [item for group in GROUPS for item in group_pending[group]])
    top_structural = _unique(
        pre_structural + [item for group in GROUPS for item in groups[group]["structural"]]
    )
    observations_groups = {}
    for group in GROUPS:
        observations_groups[group] = {
            **groups[group],
            "errors": group_errors[group],
            "pending": group_pending[group],
            "structural": list(groups[group]["structural"]),
            "first_failure": summary_groups[group]["first_failure"],
        }
    observations = {
        "schema": "r3_observations.v1",
        "execution": execution,
        "source": {"sha256": source_sha, "bytes": source_bytes},
        "manifest": manifest_meta,
        "groups": observations_groups,
        "errors": top_errors,
        "pending": top_pending,
        "structural_errors": top_structural,
    }
    summary = {
        "schema": "r3_summary.v1",
        "execution": execution,
        "source": {"sha256": source_sha, "bytes": source_bytes},
        "manifest": manifest_meta,
        "groups": summary_groups,
        "totals": totals,
        "errors": top_errors,
        "pending": top_pending,
        "structural_errors": top_structural,
        "first_failure": first_failure,
    }
    manual = {
        "schema": "r3_manual_checklist.v1",
        "manual_required": manual_items,
        "auto_rejected_diagram": auto_rejected,
        "errors": top_errors,
        "pending": top_pending,
    }
    _write_new_file(directory, "summary.json", _dumps(summary, indent=2) + "\n")
    _write_new_file(directory, "observations.json", _dumps(observations, indent=2) + "\n")
    _write_new_file(
        directory,
        "verdicts.jsonl",
        "\n".join(_dumps(item) for item in verdict_rows) + ("\n" if verdict_rows else ""),
    )
    _write_new_file(directory, "manual_checklist.json", _dumps(manual, indent=2) + "\n")
    report = {
        "execution": execution,
        "summary": json.loads((directory / "summary.json").read_text(encoding="utf-8")),
        "observations": json.loads((directory / "observations.json").read_text(encoding="utf-8")),
        "verdicts": [
            json.loads(line)
            for line in (directory / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ],
        "manual": json.loads((directory / "manual_checklist.json").read_text(encoding="utf-8")),
    }
    result = r3_judge.audit(report, manifest)
    decision_text = _dumps(result, indent=2) + "\n"
    _write_new_file(directory, "decision.json", decision_text)
    print(decision_text)
    if failure is not None:
        raise failure
    return result


@pytest.mark.skipif(os.getenv("R3_COMPARE") != "1", reason="需主控显式开启 R3_COMPARE=1")
def test_r3_compare_groups():
    run_compare()


def main():
    if os.getenv("R3_COMPARE") != "1":
        raise SystemExit("仅 R3_COMPARE=1 时启用")
    try:
        result = run_compare()
    except Exception:
        out = os.environ.get("R3_OUT", "")
        decision = Path(out) / "decision.json" if out.strip() else None
        if decision is not None and decision.is_file():
            print(decision.read_text(encoding="utf-8"))
        raise
    raise SystemExit({"GO": 0, "NO-GO": 1, "待核": 2}[result["decision"]])


if __name__ == "__main__":
    main()
