"""R1-J 与 R1-V 集成入口：仅 R1_COMPARE=1 时延迟导入 V，独立判据不接触生成回执。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest


GROUPS = ("original", "controls", "bound")
IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}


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


def _summary_for(rows):
    counts = {"pass": 0, "fail": 0, "insufficient": 0, "unsafe": 0}
    for row in rows:
        counts[row["verdict"]] += 1
    main = [row for row in rows if row.get("kind") == "main"]
    first = next((row for row in rows if row["verdict"] != "pass"), None)
    return {
        "rows": len(rows),
        "main_rows": len(main),
        "counts": counts,
        "manual_rows": sum(1 for row in rows if row.get("manual") is True),
        "first_failure": first.get("first_failure") if first else None,
        "main_combos": sorted({
            f"{row['path']}:{row['width']}"
            for row in main
            if isinstance(row.get("path"), str) and isinstance(row.get("width"), int)
        }),
    }


def _write_outputs(out_dir, source_html, results):
    directory = Path(out_dir)
    if directory.exists():
        raise FileExistsError("R1_OUT 必须为新目录")
    directory.mkdir(parents=True, exist_ok=False)
    summaries = {}
    observations = {}
    verdict_rows = []
    manual_items = []
    auto_rejected = []
    for group in GROUPS:
        rows = results[group]
        summaries[group] = _summary_for(rows)
        observations[group] = rows
        for row in rows:
            verdict_rows.append(json.dumps({
                "group": group,
                "path": row["path"],
                "width": row["width"],
                "step": row["step"],
                "kind": row["kind"],
                "verdict": row["verdict"],
                "reason": row["reason"],
                "failure": row.get("failure"),
                "first_failure": row.get("first_failure"),
            }, ensure_ascii=False, allow_nan=False))
            if row.get("manual") is True:
                manual_items.append({
                    "group": group,
                    "path": row["path"],
                    "width": row["width"],
                    "step": row["step"],
                    "kind": row["kind"],
                    "queue": row["queue"],
                    "visible": row["visible"],
                    "explanation": row["explanation"],
                    "reason": row["reason"],
                    "diagram": row.get("diagram"),
                    "check": "隔离目检横排顺序、单双角色位置、遮挡与可点击性，禁止凭截图摘要、隐藏文本或状态放行",
                })
            diagram = row.get("diagram")
            if isinstance(diagram, dict) and diagram.get("verdict") == "fail":
                auto_rejected.append({
                    "group": group,
                    "path": row["path"],
                    "width": row["width"],
                    "step": row["step"],
                    "reason": diagram.get("reason"),
                })
    digest = hashlib.sha256(source_html.encode("utf-8")).hexdigest()
    summary = {
        "schema": "r1_compare.v1",
        "source": {"sha256": digest, "bytes": len(source_html.encode("utf-8"))},
        "groups": summaries,
        "totals": {key: sum(summaries[group]["counts"][key] for group in GROUPS)
                   for key in ("pass", "fail", "insufficient", "unsafe")},
        "first_failure": next((row for group in GROUPS
                               for row in results[group] if row["verdict"] != "pass"), None),
    }
    first = summary["first_failure"]
    if isinstance(first, dict):
        summary["first_failure"] = {
            "group": first.get("group"),
            "path": first.get("path"),
            "width": first.get("width"),
            "step": first.get("step"),
            "verdict": first.get("verdict"),
            "reason": first.get("reason"),
            "failure": first.get("first_failure") or first.get("failure"),
        }
    _write_new_file(
        directory, "summary.json",
        json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    )
    _write_new_file(
        directory, "observations.json",
        json.dumps({
            "schema": "r1_observations.v1",
            "source": summary["source"],
            "groups": observations,
        }, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    )
    _write_new_file(directory, "verdicts.jsonl", "\n".join(verdict_rows) + "\n")
    _write_new_file(
        directory, "manual_checklist.json",
        json.dumps({
            "schema": "r1_manual_checklist.v1",
            "manual_required": manual_items,
            "auto_rejected_diagram": auto_rejected,
        }, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    )
    return summary


@pytest.mark.skipif(os.getenv("R1_COMPARE") != "1", reason="需主控显式开启 R1_COMPARE=1")
def test_r1_compare_groups():
    source_html = _decode_source(os.environ.get("R1_SOURCE", ""))
    import r1_judge
    import r1_view

    product = r1_view.build(source_html)
    if not isinstance(product, dict) or set(product) != set(GROUPS):
        raise AssertionError("r1_view.build 未返回恰好 original/controls/bound 三片段")
    if any(not isinstance(product[group], str) for group in GROUPS):
        raise AssertionError("r1_view.build 片段必须为字符串")
    results = {}
    for group in GROUPS:
        rows = r1_judge.evaluate(product[group], dict(IDS))
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise AssertionError("独立判据输出格式错误")
        results[group] = [dict(row, group=group) for row in rows]
    out_dir = os.environ.get("R1_OUT", "")
    if not out_dir:
        raise AssertionError("缺少 R1_OUT")
    _write_outputs(out_dir, source_html, results)


if __name__ == "__main__":
    if os.getenv("R1_COMPARE") != "1":
        raise SystemExit("仅 R1_COMPARE=1 时启用")
    test_r1_compare_groups()
