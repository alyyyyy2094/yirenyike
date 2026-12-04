"""依赖/前提边语义校验清单（只读）。

用法（ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_dependency_semantics.py
    .venv/Scripts/python.exe scripts/audits/audit_dependency_semantics.py \
        --input snapshot.json --json-out ../tmp/dep.json --md-out ../tmp/dep.md

默认读取 AGE 默认图；当前课程覆盖表与 A 预标表按仓库相对路径加载。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.dependency_semantics import (  # noqa: E402
    audit_dependencies,
    load_overrides,
    parse_baseline_markdown,
    render_markdown,
)

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OVERRIDES = ROOT / "docs/audits/kg-baseline-2026-11-29/dependency-overrides-2026-11-30.json"
DEFAULT_BASELINE = ROOT / "docs/audits/kg-baseline-2026-11-29/annotator-A.md"


def _load_input(path: str) -> tuple[dict[str, Any], str | None]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"nodes": [], "edges": data}, None
    if not isinstance(data, dict):
        raise SystemExit("输入 JSON 必须是对象或边数组")
    return {"nodes": data.get("nodes") or [], "edges": data.get("edges") or []}, data.get("graph_name")


def _load_db(graph_name: str | None) -> tuple[dict[str, Any], str | None]:
    from app.kg_pipeline.queries import get_full_graph

    return get_full_graph(graph_name), graph_name


def _write(path: str | None, text: str) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="依赖/前提边语义校验清单")
    parser.add_argument("--input", help="离线读口快照 JSON（nodes/edges）")
    parser.add_argument("--graph", help="AGE 图名；不传时用默认图")
    parser.add_argument("--overrides", default=str(DEFAULT_OVERRIDES), help="课程覆盖表 JSON")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="A 预标 Markdown")
    parser.add_argument("--json-out", help="JSON 报告输出路径")
    parser.add_argument("--md-out", help="Markdown 清单输出路径")
    parser.add_argument("--quiet", action="store_true", help="不向 stdout 打印 Markdown")
    args = parser.parse_args()

    if args.input:
        data, graph_name = _load_input(args.input)
    else:
        data, graph_name = _load_db(args.graph)

    overrides = load_overrides(args.overrides) if Path(args.overrides).exists() else {}
    baseline = parse_baseline_markdown(args.baseline) if Path(args.baseline).exists() else {}
    report = audit_dependencies(
        data.get("nodes") or [],
        data.get("edges") or [],
        overrides=overrides,
        baseline=baseline,
        graph_name=graph_name,
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    markdown = render_markdown(report)
    _write(args.json_out, payload + "\n")
    _write(args.md_out, markdown)
    if not args.quiet:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
        print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
