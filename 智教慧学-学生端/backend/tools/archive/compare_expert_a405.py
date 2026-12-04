# -*- coding: utf-8 -*-
"""A405 专家开/关对照：比较同一留出集在两套后端配置下的运行结果。

用法：
    python tools/archive/compare_expert_a405.py \
      --off _dbbackup/a405-expert-off.json \
      --on _dbbackup/a405-expert-on.json \
      --out _dbbackup/a405-expert-ab.json

只比较状态、正文有无、工具/专家调用与 token，不替代教师评分。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = raw.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"{path} 缺少 cases 数组")
    return raw


def summary(run: dict) -> dict:
    cases = run["cases"]
    return {
        "cases": len(cases),
        "answered": sum(1 for c in cases if str(c.get("text") or "").strip()),
        "finished": sum(1 for c in cases if c.get("status") == "finished"),
        "waiting": sum(1 for c in cases if c.get("status") == "waiting"),
        "failed": sum(1 for c in cases if c.get("status") == "failed"),
        "expert_calls": sum(int(c.get("expert_calls") or 0) for c in cases),
        "tool_calls": sum(int(c.get("tool_calls") or 0) for c in cases),
        "tokens": sum(int(c.get("tokens") or 0) for c in cases),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--off", type=Path, required=True)
    parser.add_argument("--on", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    off, on = load(args.off), load(args.on)
    off_cases = {str(c.get("id")): c for c in off["cases"]}
    on_cases = {str(c.get("id")): c for c in on["cases"]}
    if set(off_cases) != set(on_cases):
        raise ValueError("开/关两组用例 id 不一致，不能对比")
    rows = []
    for case_id in off_cases:
        a, b = off_cases[case_id], on_cases[case_id]
        rows.append({
            "id": case_id,
            "off": {
                "status": a.get("status"),
                "has_text": bool(str(a.get("text") or "").strip()),
                "expert_calls": int(a.get("expert_calls") or 0),
                "tool_calls": int(a.get("tool_calls") or 0),
                "tokens": int(a.get("tokens") or 0),
            },
            "on": {
                "status": b.get("status"),
                "has_text": bool(str(b.get("text") or "").strip()),
                "expert_calls": int(b.get("expert_calls") or 0),
                "tool_calls": int(b.get("tool_calls") or 0),
                "tokens": int(b.get("tokens") or 0),
            },
            "delta": {
                "expert_calls": int(b.get("expert_calls") or 0) - int(a.get("expert_calls") or 0),
                "tool_calls": int(b.get("tool_calls") or 0) - int(a.get("tool_calls") or 0),
                "tokens": int(b.get("tokens") or 0) - int(a.get("tokens") or 0),
            },
        })
    payload = {
        "off_path": str(args.off),
        "on_path": str(args.on),
        "off_summary": summary(off),
        "on_summary": summary(on),
        "cases": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("| 用例 | off 状态/正文 | on 状态/正文 | 专家调用差 | token 差 |")
    print("| --- | --- | --- | ---: | ---: |")
    for row in rows:
        a, b = row["off"], row["on"]
        print(f"| {row['id']} | {a['status']}/{int(a['has_text'])} | {b['status']}/{int(b['has_text'])} "
              f"| {row['delta']['expert_calls']:+d} | {row['delta']['tokens']:+d} |")
    print(f"\n汇总：off={payload['off_summary']}\non={payload['on_summary']}")
    print(f"输出：{args.out}")


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
