"""R1-J 与 R1-V 集成入口：仅 R1_COMPARE=1 时延迟导入 V，独立判据不接触生成回执。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest


GROUPS = ("original", "controls", "bound")
IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}
WIDTHS = (360, 390, 768, 960)
BASELINE = "a7418230e7b263af78ebf16de205833b2cf31561"
ARTIFACT_VERSION = "fifo-v1/"
STATES = ("", "D", "DE", "E", "EF", "F")
MAIN_PATHS = ("N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ")
SPECS = {
    "initial": ("", "initial", None),
    **{path: (path, "main", 2 if len(path) >= 3 else None) for path in MAIN_PATHS},
    "F": ("F", "prefix", None),
    "restore_nn": ("NN", "restore", 2),
    "NNNBN": ("NNNBN", "continuation", None),
    "NNZN": ("NNZN", "continuation", None),
}
EXPECTED_HASHES = {
    "original": ("e906d5a5241c09855c7779d9e2e3f24dd56fdf119efdde46108fa83cb087880f",
                 "18ff4d6e8ae4542862568e6d301365e2da4c1f11850b4c7f4114f8c7168d73e4"),
    "controls": ("3cff3b3276507b476d692613746bb29e5d63578b5a9d4c7c250534f1c0fb60fe",
                 "8bd221eb3d395f6ff2ebfbd39fc91d61a018fabb51090e9b1d3a0397f1244cf5"),
    "bound": ("022774bb59c51b7f8c720208e72875d117b4bba7d3534b46ee94d86a3e2d446a",
              "151e4dec163bd1bca13b9b006f18748d64df33837545e5695d08d2e51ec59ea5"),
}
VERSION_FIELDS = ("version", "baseline", "fragment_sha256", "assembled_sha256")
VERDICTS = ("pass", "fail", "insufficient", "unsafe")


def _decode_source(value):
    """支持 R1_SOURCE 为路径或外层 JSON 字符串；解析内部 JSON 取 html。"""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少 R1_SOURCE")
    candidate = Path(value)
    text = candidate.read_text(encoding="utf-8") if candidate.is_file() else value
    try:
        current = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("R1_SOURCE 不是合法 JSON") from exc
    for _ in range(4):
        if isinstance(current, str):
            try:
                current = json.loads(current)
            except json.JSONDecodeError as exc:
                raise ValueError("R1_SOURCE 内部 JSON 非法") from exc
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
    raise ValueError("R1_SOURCE 中未找到 html")


def _write_new_file(directory, name, text):
    with open(directory / name, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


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


def _unique(items):
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def _sha_bytes(text):
    data = text.encode("utf-8")
    return hashlib.sha256(data).hexdigest(), len(data)


def _expected_identity(group):
    pair = EXPECTED_HASHES.get(group) if isinstance(EXPECTED_HASHES, dict) else None
    fragment, assembled = pair if isinstance(pair, (tuple, list)) and len(pair) == 2 else (None, None)
    return {
        "version": "fifo-v1/" + group,
        "baseline": BASELINE,
        "fragment_sha256": fragment,
        "assembled_sha256": assembled,
    }


def _expected_points(spec, width):
    path, _, restore = SPECS[spec]
    index = 0
    yield f"{spec}|{width}|0|initial", index
    for step, op in enumerate(path, 1):
        index = {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[op]
        yield f"{spec}|{width}|{step}|click", index
        if restore == step:
            yield f"{spec}|{width}|{step}|restore", index


def _state_view(index):
    queue = STATES[index]
    return {
        "actual_index": index,
        "actual_queue": list(queue),
        "done": index == 5,
        "visible": "队列：" + (queue or "空"),
    }


def _build_artifact(group, fragment, assembled):
    fragment_sha, fragment_bytes = _sha_bytes(fragment)
    assembled_sha, assembled_bytes = _sha_bytes(assembled)
    return {
        "version": ARTIFACT_VERSION + group,
        "baseline": BASELINE,
        "fragment_sha256": fragment_sha,
        "assembled_sha256": assembled_sha,
        "fragment_bytes": fragment_bytes,
        "assembled_bytes": assembled_bytes,
    }


def _assemble(fragment):
    from app.services import visual_pipeline as pipeline
    return pipeline.workspace_trace(fragment, True)


def _summary_for(rows):
    counts = {key: 0 for key in VERDICTS}
    main = []
    for row in rows:
        verdict = row.get("verdict")
        counts[verdict if verdict in counts else "insufficient"] += 1
        if row.get("kind") == "main":
            main.append(row)
    first = next((row for row in rows if row.get("verdict") != "pass"), None)
    return {
        "rows": len(rows),
        "main_rows": len(main),
        "counts": counts,
        "manual_rows": sum(1 for row in rows if row.get("manual") is True),
        "first_failure": first.get("first_failure") if first else None,
        "main_combos": sorted({
            f"{row.get('path')}:{row.get('width')}"
            for row in main
            if isinstance(row.get("path"), str) and type(row.get("width")) is int
        }),
    }


_ROW_DEFAULTS = {
    "group": None, "spec": None, "path": None, "kind": None,
    "width": None, "step": None, "restore_after": None,
    "verdict": None, "manual": None, "queue": None, "visible": None,
    "actual_index": None, "actual_queue": None, "done": None,
    "explanation": None, "raw_line": None, "steps": [],
    "diagram": None, "evidence_keys": [], "captures": [],
    "reason": None, "failure": None, "first_failure": None,
}


def _normalize_rows(group, raw_rows, errors, pending, structural):
    if not isinstance(raw_rows, list):
        errors.append(f"{group} 判据输出不是列表（实为 {type(raw_rows).__name__}）")
        structural.append(f"{group} 判据输出结构错误")
        return []
    rows = []
    for index, raw in enumerate(raw_rows, 1):
        if not isinstance(raw, dict):
            errors.append(f"{group} 第 {index} 行不是对象（实为 {type(raw).__name__}）")
            structural.append(f"{group} 行结构错误")
            raw = {}
        row = {}
        for key, value in _ROW_DEFAULTS.items():
            row[key] = list(value) if isinstance(value, list) else value
        row.update(raw)
        raw_group = raw.get("group")
        if raw_group is not None and raw_group != group:
            errors.append(f"{group} 第 {index} 行组名错绑：{raw_group!r}")
            structural.append(f"{group} 行组名错绑")
            row["group"] = raw_group
        else:
            row["group"] = group
        for field in ("steps", "evidence_keys", "captures"):
            if not isinstance(row.get(field), list):
                errors.append(f"{group} 第 {index} 行 {field} 不是列表（实为 {type(row.get(field)).__name__}）")
                structural.append(f"{group} 行 {field} 结构错误")
                row[field] = []
        verdict = row.get("verdict")
        if verdict not in VERDICTS:
            errors.append(f"{group} 第 {index} 行判词非法或缺失：{verdict!r}")
            structural.append(f"{group} 行判词非法或缺失")
            if not row.get("reason"):
                row["reason"] = f"判词非法或缺失：{verdict!r}"
            row["verdict"] = "insufficient"
        rows.append(row)
    return rows


def _validate_artifact(group, artifact, errors, pending, structural):
    expected = _expected_identity(group)
    if not isinstance(artifact, dict):
        pending.append(f"{group} 缺制品证据：artifact 缺失")
        structural.append(f"{group} 缺制品证据")
        return
    for field in VERSION_FIELDS:
        actual = artifact.get(field)
        if not actual:
            pending.append(f"{group} 缺制品字段 {field}")
            structural.append(f"{group} 缺制品字段")
        elif actual != expected.get(field):
            errors.append(f"{group} 制品不符 {field}：期望 {expected.get(field)}，实见 {actual}")
            structural.append(f"{group} 制品不符 {field}")


def _validate_row_artifact(group, supplied, artifact, label, errors, pending, structural):
    if not isinstance(supplied, dict):
        pending.append(f"{label} 行制品结构缺失或损坏")
        structural.append("行制品缺失")
        return
    for field in VERSION_FIELDS:
        value = supplied.get(field)
        if not value:
            pending.append(f"{label} 行制品缺字段 {field}")
            structural.append("行制品缺字段")
        elif isinstance(artifact, dict) and value != artifact.get(field):
            errors.append(f"{label} 行与组摘要不一致：{field}")
            structural.append("行与组摘要不一致")


def _check_component(verdict, manual, claimed_pass, label, what, errors, pending, structural, missing_ok=False):
    if verdict == "pass":
        pass
    elif verdict in ("fail", "unsafe"):
        if claimed_pass:
            errors.append(f"{label} 伪造通过：{what}失败或违规（{verdict}）")
            structural.append(f"{label} 伪造通过：{what}失败或违规")
        else:
            errors.append(f"{label} {what}失败或违规：{verdict}")
            structural.append(f"{label} {what}失败或违规")
    elif verdict is None and missing_ok:
        pass
    elif claimed_pass:
        errors.append(f"{label} 伪造通过：{what}未通过（{verdict!r}）")
        structural.append(f"{label} 伪造通过：{what}未通过")
    else:
        pending.append(f"{label} {what}证据不足（{verdict!r}）")
    if manual is True:
        if claimed_pass:
            errors.append(f"{label} 伪造通过：{what}仍待人工核查")
            structural.append(f"{label} 伪造通过：{what}待人工")
        else:
            pending.append(f"{label} {what}待人工核查")
    elif manual is not False and manual is not None:
        errors.append(f"{label} {what}人工标记非法：{manual!r}")
        structural.append(f"{label} {what}人工标记非法")


def _validate_group(group, rows, artifact, errors, pending, structural):
    seen = {}
    main_combos = set()
    for index, row in enumerate(rows, 1):
        raw_spec = row.get("spec")
        width = row.get("width")
        label = f"{group}/第{index}行"
        if isinstance(raw_spec, str):
            label = f"{group}/{raw_spec}/{width}"
        verdict = row.get("verdict")
        claimed_pass = verdict == "pass"
        if "artifact" in row:
            _validate_row_artifact(group, row.get("artifact"), artifact, label, errors, pending, structural)
        else:
            row["artifact"] = artifact
        spec_ok = (isinstance(raw_spec, str) and raw_spec in SPECS
                   and type(width) is int and width in WIDTHS)
        if not spec_ok:
            errors.append(f"{label} 未冻结用例（spec={raw_spec!r}, width={width!r}）")
            structural.append(f"{label} 未冻结用例")
        if row.get("group") != group:
            errors.append(f"{label} 用例错绑：组名 {row.get('group')!r} != {group}")
            structural.append(f"{label} 用例错绑：组名")
        if spec_ok:
            path, kind, restore = SPECS[raw_spec]
            expected_binding = (group, path, kind, len(path), restore)
            actual_binding = (row.get("group"), row.get("path"), row.get("kind"),
                              row.get("step"), row.get("restore_after"))
            if actual_binding != expected_binding:
                errors.append(f"{label} 用例错绑：期望 {expected_binding!r}，实见 {actual_binding!r}")
                structural.append(f"{label} 用例错绑")
            seen[(raw_spec, width)] = seen.get((raw_spec, width), 0) + 1
            if row.get("kind") == "main" and isinstance(row.get("path"), str):
                main_combos.add((row.get("path"), width))
        manual = row.get("manual")
        if claimed_pass:
            if manual is not False:
                if manual is True:
                    errors.append(f"{label} 伪造通过：仍待人工核查")
                    structural.append(f"{label} 伪造通过：待人工")
                else:
                    errors.append(f"{label} 伪造通过：缺少人工标记")
                    structural.append(f"{label} 伪造通过：缺少人工标记")
        else:
            _check_component(verdict, manual, False, label, "行", errors, pending, structural)
        if claimed_pass and row.get("failure"):
            errors.append(f"{label} 伪造通过：存在失败记录")
            structural.append(f"{label} 伪造通过：存在失败记录")
        diagram = row.get("diagram")
        if isinstance(diagram, dict):
            _check_component(diagram.get("verdict"), diagram.get("manual"), claimed_pass,
                             label, "图示", errors, pending, structural)
        else:
            if claimed_pass:
                errors.append(f"{label} 伪造通过：缺少图示证据")
                structural.append(f"{label} 伪造通过：缺图示证据")
            else:
                pending.append(f"{label} 图示证据缺失")
                structural.append(f"{label} 图示证据缺失")
        steps = row.get("steps") if isinstance(row.get("steps"), list) else []
        expected_ops = list(enumerate(SPECS[raw_spec][0], 1)) if spec_ok else []
        actual_ops = []
        for step in steps:
            if not isinstance(step, dict):
                errors.append(f"{label} 步骤结构错误（{type(step).__name__}）")
                structural.append(f"{label} 步骤结构错误")
                continue
            actual_ops.append((step.get("step"), step.get("op")))
        if spec_ok and actual_ops != expected_ops:
            message = f"{label} 步骤不完整或操作序号不符"
            if claimed_pass:
                errors.append(f"{label} 伪造通过：{message}")
                structural.append(f"{label} 伪造通过：步骤不符")
            else:
                pending.append(message)
                structural.append(f"{label} 步骤不完整或操作序号不符")
        for step in steps:
            if not isinstance(step, dict):
                continue
            step_label = f"{label} 第{step.get('step')}步"
            _check_component(step.get("verdict"), step.get("manual"), claimed_pass,
                             step_label, "步骤", errors, pending, structural)
            step_diagram = step.get("diagram")
            if isinstance(step_diagram, dict):
                _check_component(step_diagram.get("verdict"), step_diagram.get("manual"), claimed_pass,
                                 step_label, "步骤图示", errors, pending, structural)
            elif claimed_pass:
                errors.append(f"{step_label} 伪造通过：缺少步骤图示")
                structural.append(f"{step_label} 伪造通过：缺步骤图示")
            else:
                pending.append(f"{step_label} 步骤图示证据缺失")
                structural.append(f"{step_label} 步骤图示证据缺失")
        if not spec_ok:
            continue
        points = list(_expected_points(raw_spec, width))
        keys = [key for key, _ in points]
        row_keys = row.get("evidence_keys") if isinstance(row.get("evidence_keys"), list) else []
        captures = row.get("captures") if isinstance(row.get("captures"), list) else []
        if row_keys != keys:
            if claimed_pass:
                errors.append(f"{label} 伪造通过：证据键缺失或错绑")
                structural.append(f"{label} 证据键缺失或错绑")
            elif not row_keys or (len(row_keys) < len(keys) and row_keys == keys[:len(row_keys)]):
                pending.append(f"{label} 路径取证缺失（{len(row_keys)}/{len(keys)}）")
                structural.append(f"{label} 路径取证缺失")
            else:
                errors.append(f"{label} 路径证据键错绑")
                structural.append(f"{label} 路径证据键错绑")
        capture_keys = [item.get("key") if isinstance(item, dict) else None for item in captures]
        if capture_keys != keys:
            if claimed_pass:
                errors.append(f"{label} 伪造通过：路径观测缺失或错绑")
                structural.append(f"{label} 路径观测缺失或错绑")
            elif not captures or (len(capture_keys) < len(keys)
                                  and capture_keys == keys[:len(capture_keys)]):
                pending.append(f"{label} 路径观测缺失（{len(captures)}/{len(keys)}）")
                structural.append(f"{label} 路径观测缺失")
            else:
                errors.append(f"{label} 路径证据观测错绑")
                structural.append(f"{label} 路径证据观测错绑")
        for position, capture in enumerate(captures):
            capture_label = f"{label}#观测{position + 1}"
            if not isinstance(capture, dict):
                errors.append(f"{capture_label} 观测结构错误（{type(capture).__name__}）")
                structural.append(f"{capture_label} 观测结构错误")
                continue
            expected_key, expected_index = points[position] if position < len(points) else (None, None)
            if expected_key is not None and capture.get("key") != expected_key:
                errors.append(f"{capture_label} 观测键错绑")
                structural.append(f"{capture_label} 观测键错绑")
            _check_component(capture.get("verdict"), None, claimed_pass,
                             capture_label, "观测", errors, pending, structural)
            capture_diagram = capture.get("diagram")
            if isinstance(capture_diagram, dict):
                _check_component(capture_diagram.get("verdict"), capture_diagram.get("manual"), claimed_pass,
                                 capture_label, "观测图示", errors, pending, structural)
            elif claimed_pass:
                errors.append(f"{capture_label} 伪造通过：缺少观测图示")
                structural.append(f"{capture_label} 伪造通过：缺观测图示")
            else:
                pending.append(f"{capture_label} 观测图示证据缺失")
                structural.append(f"{capture_label} 观测图示证据缺失")
            if expected_index is not None:
                state = _state_view(expected_index)
                mismatched = []
                if type(capture.get("actual_index")) is not int or capture.get("actual_index") != state["actual_index"]:
                    mismatched.append("actual_index")
                if capture.get("actual_queue") != state["actual_queue"]:
                    mismatched.append("actual_queue")
                if capture.get("done") is not state["done"]:
                    mismatched.append("done")
                if capture.get("visible") != state["visible"]:
                    mismatched.append("visible")
                if mismatched:
                    detail = ",".join(mismatched)
                    if claimed_pass:
                        errors.append(f"{capture_label} 伪造通过：观测状态不符（{detail}）")
                        structural.append(f"{capture_label} 伪造通过：观测状态不符")
                    else:
                        pending.append(f"{capture_label} 观测状态与期望不一致（{detail}）")
                        structural.append(f"{capture_label} 观测状态与期望不一致")
        final_index = points[-1][1]
        final_state = _state_view(final_index)
        row_state = {
            "actual_index": row.get("actual_index"),
            "actual_queue": row.get("actual_queue"),
            "done": row.get("done"),
            "visible": row.get("visible"),
        }
        mismatched = []
        if type(row_state["actual_index"]) is not int or row_state["actual_index"] != final_state["actual_index"]:
            mismatched.append("actual_index")
        if row_state["actual_queue"] != final_state["actual_queue"]:
            mismatched.append("actual_queue")
        if row_state["done"] is not final_state["done"]:
            mismatched.append("done")
        if row_state["visible"] != final_state["visible"]:
            mismatched.append("visible")
        if mismatched:
            detail = ",".join(mismatched)
            if claimed_pass:
                errors.append(f"{label} 伪造通过：终点状态不符（{detail}）")
                structural.append(f"{label} 伪造通过：终点状态不符")
            else:
                pending.append(f"{label} 终点状态与期望不一致（{detail}）")
                structural.append(f"{label} 终点状态与期望不一致")
        if captures and isinstance(captures[-1], dict):
            last = captures[-1]
            for field in ("actual_index", "actual_queue", "done", "visible"):
                if last.get(field) != row_state.get(field):
                    errors.append(f"{label} 最终观测与行终点不一致（{field}）")
                    structural.append(f"{label} 最终观测与行终点不一致")
                    break
    required = {(name, width) for name in SPECS for width in WIDTHS}
    for case, count in sorted(seen.items(), key=lambda item: str(item[0])):
        if count > 1:
            errors.append(f"{group} 重复用例 {group}/{case[0]}/{case[1]} 出现 {count} 次")
            structural.append(f"{group} 重复用例")
    missing = sorted(required - set(seen))
    if missing:
        pending.append(f"{group} 缺用例 {len(missing)} 项，首个 {group}/{missing[0][0]}/{missing[0][1]}")
        structural.append(f"{group} 缺用例 {len(missing)} 项")
    extra = sorted(set(seen) - required, key=str)
    if extra:
        errors.append(f"{group} 多余用例 {len(extra)} 项")
        structural.append(f"{group} 多余用例")
    expected_main = {
        (SPECS[name][0], width)
        for name in SPECS if SPECS[name][1] == "main"
        for width in WIDTHS
    }
    missing_main = sorted(expected_main - main_combos)
    if missing_main:
        pending.append(f"{group} 缺主组合 {len(missing_main)} 项，首个 {missing_main[0][0]}:{missing_main[0][1]}")
        structural.append(f"{group} 缺主组合 {len(missing_main)} 项")
    extra_main = sorted(main_combos - expected_main)
    if extra_main:
        errors.append(f"{group} 多余主组合 {len(extra_main)} 项")
        structural.append(f"{group} 多余主组合")
    summary = _summary_for(rows)
    if summary["rows"] != 56:
        pending.append(f"{group} 行数 {summary['rows']} != 56")
        structural.append(f"{group} 行数不符 56")
    if summary["main_rows"] != 36:
        pending.append(f"{group} 主表行数 {summary['main_rows']} != 36")
        structural.append(f"{group} 主表行数不符 36")
    if len(summary["main_combos"]) != 36:
        pending.append(f"{group} 唯一主组合 {len(summary['main_combos'])} != 36")
        structural.append(f"{group} 唯一主组合不符 36")
    if summary["manual_rows"] != 0:
        pending.append(f"{group} 存在待人工记录 {summary['manual_rows']} 行")
    if summary["first_failure"]:
        pending.append(f"{group} 摘要存在未闭合失败")
        structural.append(f"{group} 摘要存在未闭合失败")


def _write_outputs(out_dir, source_html, results, artifacts, errors, pending, structural,
                   group_errors, group_pending):
    directory = Path(out_dir)
    if directory.exists():
        raise FileExistsError("R1_OUT 必须为新目录")
    directory.mkdir(parents=True, exist_ok=False)
    errors = _unique(errors)
    pending = _unique(pending)
    structural = _unique(structural)
    decision = "NO-GO" if errors else ("待核" if pending else "GO")
    source_sha, source_bytes = _sha_bytes(source_html)
    summaries = {}
    verdict_rows = []
    manual_items = []
    auto_rejected = []
    for group in GROUPS:
        rows = results[group]
        artifact = artifacts.get(group)
        header = _summary_for(rows)
        header["artifact"] = artifact
        header["errors"] = _unique(group_errors.get(group, []))
        header["pending"] = _unique(group_pending.get(group, []))
        if isinstance(artifact, dict):
            header["fragment"] = {
                "sha256": artifact.get("fragment_sha256"),
                "bytes": artifact.get("fragment_bytes"),
            }
            header["assembled"] = {
                "sha256": artifact.get("assembled_sha256"),
                "bytes": artifact.get("assembled_bytes"),
            }
        else:
            header["fragment"] = None
            header["assembled"] = None
        summaries[group] = header
        for row in rows:
            verdict_rows.append(_dumps({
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
            }))
            if row.get("manual") is True:
                manual_items.append({
                    "group": group,
                    "spec": row.get("spec"),
                    "path": row.get("path"),
                    "width": row.get("width"),
                    "step": row.get("step"),
                    "kind": row.get("kind"),
                    "queue": row.get("queue"),
                    "visible": row.get("visible"),
                    "explanation": row.get("explanation"),
                    "reason": row.get("reason"),
                    "diagram": row.get("diagram"),
                    "check": "隔离目检横排顺序、单双角色位置、遮挡与可点击性，禁止凭截图摘要、隐藏文本或状态放行",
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
    first_row = None
    for group in GROUPS:
        for row in results[group]:
            if row.get("verdict") != "pass":
                first_row = row
                break
        if first_row is not None:
            break
    first_failure = None
    if isinstance(first_row, dict):
        first_failure = {
            "group": first_row.get("group"),
            "spec": first_row.get("spec"),
            "path": first_row.get("path"),
            "width": first_row.get("width"),
            "step": first_row.get("step"),
            "verdict": first_row.get("verdict"),
            "reason": first_row.get("reason"),
            "failure": first_row.get("first_failure") or first_row.get("failure"),
        }
    totals = {
        key: sum(summaries[group]["counts"][key] for group in GROUPS)
        for key in VERDICTS
    }
    summary = {
        "schema": "r1_compare.v1",
        "source": {"sha256": source_sha, "bytes": source_bytes},
        "groups": summaries,
        "totals": totals,
        "structural_errors": structural,
        "first_failure": first_failure,
        "decision": decision,
        "errors": errors,
        "pending": pending,
    }
    _write_new_file(directory, "summary.json", _dumps(summary, indent=2) + "\n")
    _write_new_file(
        directory, "observations.json",
        _dumps({
            "schema": "r1_observations.v1",
            "source": summary["source"],
            "groups": results,
            "decision": decision,
            "errors": errors,
            "pending": pending,
            "structural_errors": structural,
        }, indent=2) + "\n",
    )
    _write_new_file(directory, "verdicts.jsonl", "\n".join(verdict_rows) + ("\n" if verdict_rows else ""))
    _write_new_file(
        directory, "manual_checklist.json",
        _dumps({
            "schema": "r1_manual_checklist.v1",
            "manual_required": manual_items,
            "auto_rejected_diagram": auto_rejected,
            "decision": decision,
            "errors": errors,
        }, indent=2) + "\n",
    )
    return summary


@pytest.mark.skipif(os.getenv("R1_COMPARE") != "1", reason="需主控显式开启 R1_COMPARE=1")
def test_r1_compare_groups():
    source_html = _decode_source(os.environ.get("R1_SOURCE", ""))
    out_dir = os.environ.get("R1_OUT", "")
    if not out_dir:
        raise AssertionError("缺少 R1_OUT")
    directory = Path(out_dir)
    if directory.exists():
        raise FileExistsError("R1_OUT 必须为新目录")
    collect_only = os.getenv("R2_COLLECT_ONLY") == "1"
    pre_errors = []
    pre_pending = []
    pre_structural = []
    execution_failure = None
    product = None
    judge_module = None
    try:
        import r1_judge
        import r1_view
        judge_module = r1_judge
        product = r1_view.build(source_html)
    except Exception as exc:
        execution_failure = exc
        pre_errors.append(f"执行异常：build 不可用 {type(exc).__name__}: {exc}")
        pre_structural.append("执行异常：build")
        product = {}
    fragments = {}
    if execution_failure is None:
        if not isinstance(product, dict):
            pre_errors.append(f"r1_view.build 未返回对象（实为 {type(product).__name__}）")
            pre_structural.append("产物结构错误")
            product = {}
        extra_groups = [key for key in product if key not in GROUPS]
        if extra_groups:
            pre_errors.append("多余分组：" + "、".join(str(key) for key in extra_groups))
            pre_structural.append("多余分组")
        for group in GROUPS:
            if group not in product:
                pre_pending.append(f"缺少分组：{group}")
                pre_structural.append("缺组")
                continue
            value = product[group]
            if not isinstance(value, str):
                pre_errors.append(f"{group} 片段不是字符串（实为 {type(value).__name__}）")
                pre_structural.append("片段结构错误")
                continue
            fragments[group] = value
    source_sha, _ = _sha_bytes(source_html)
    expected_original = _expected_identity("original").get("fragment_sha256")
    if source_sha != expected_original:
        pre_errors.append(f"原件摘要不符：期望 {expected_original}，实测 {source_sha}")
        pre_structural.append("原件摘要不符")
    if "original" in fragments and fragments["original"] != source_html:
        pre_errors.append("original 片段与解码原件不一致")
        pre_structural.append("原件被改写")
    results_raw = {}
    if execution_failure is None:
        for group in GROUPS:
            if group not in fragments:
                results_raw[group] = []
                continue
            try:
                rows = judge_module.evaluate(fragments[group], dict(IDS))
            except Exception as exc:
                execution_failure = exc
                pre_errors.append(f"执行异常：{group} 判据异常 {type(exc).__name__}: {exc}")
                pre_structural.append("执行异常：evaluate")
                results_raw[group] = []
                continue
            results_raw[group] = rows
    artifacts = {}
    for group in GROUPS:
        fragment = fragments.get(group)
        if not isinstance(fragment, str):
            artifacts[group] = None
            continue
        try:
            assembled = _assemble(fragment)
        except Exception as exc:
            pre_pending.append(f"{group} 装配证据缺失：{type(exc).__name__}: {exc}")
            pre_structural.append("装配缺失")
            fragment_sha, fragment_bytes = _sha_bytes(fragment)
            artifacts[group] = {
                "version": ARTIFACT_VERSION + group,
                "baseline": BASELINE,
                "fragment_sha256": fragment_sha,
                "assembled_sha256": None,
                "fragment_bytes": fragment_bytes,
                "assembled_bytes": None,
            }
            continue
        if not isinstance(assembled, str):
            pre_errors.append(f"{group} 装配结果不是字符串（实为 {type(assembled).__name__}）")
            pre_structural.append("装配结构错误")
            fragment_sha, fragment_bytes = _sha_bytes(fragment)
            artifacts[group] = {
                "version": ARTIFACT_VERSION + group,
                "baseline": BASELINE,
                "fragment_sha256": fragment_sha,
                "assembled_sha256": None,
                "fragment_bytes": fragment_bytes,
                "assembled_bytes": None,
            }
            continue
        artifacts[group] = _build_artifact(group, fragment, assembled)
    normalized = {}
    group_errors = {}
    group_pending = {}
    for group in GROUPS:
        errors = []
        pending = []
        structure = []
        rows = _normalize_rows(group, results_raw.get(group, []), errors, pending, structure)
        artifact = artifacts.get(group)
        _validate_artifact(group, artifact, errors, pending, structure)
        _validate_group(group, rows, artifact, errors, pending, structure)
        normalized[group] = rows
        group_errors[group] = errors
        group_pending[group] = pending
        pre_structural.extend(structure)
    all_errors = pre_errors + [item for group in GROUPS for item in group_errors[group]]
    all_pending = pre_pending + [item for group in GROUPS for item in group_pending[group]]
    all_structural = pre_structural
    summary = _write_outputs(
        directory, source_html, normalized, artifacts,
        all_errors, all_pending, all_structural, group_errors, group_pending,
    )
    if execution_failure is not None:
        raise execution_failure
    if collect_only:
        print("仅收集，候选未判定")
        return summary
    if summary["decision"] != "GO":
        detail = summary["errors"] or summary["pending"]
        raise AssertionError("联跑门槛未通过：" + summary["decision"] + "：" + "；".join(detail[:5]))
    return summary


def main():
    if os.getenv("R1_COMPARE") != "1":
        raise SystemExit("仅 R1_COMPARE=1 时启用")
    test_r1_compare_groups()


if __name__ == "__main__":
    main()
