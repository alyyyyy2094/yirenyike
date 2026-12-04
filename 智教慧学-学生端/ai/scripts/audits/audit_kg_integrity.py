"""图谱完整性只读审计脚本。

用法（ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_kg_integrity.py
    .venv/Scripts/python.exe scripts/audits/audit_kg_integrity.py --graph kg_xxx --json-out audit.json
    .venv/Scripts/python.exe scripts/audits/audit_kg_integrity.py --input snapshot.json --md-out audit.md

默认从 AGE 读当前默认图；``--input`` 可离线审计读口/导出快照。只读，不写图。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.integrity_audit import audit_integrity, render_markdown  # noqa: E402


def _load_input(path: str) -> tuple[dict[str, Any], str | None]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"nodes": [], "edges": data}, None
    if not isinstance(data, dict):
        raise SystemExit("输入 JSON 必须是对象或边数组")
    nodes = data.get("nodes") or []
    edges = data.get("edges") or []
    graph_name = data.get("graph_name") or data.get("name")
    return {"nodes": nodes, "edges": edges}, graph_name


def _load_db(graph_name: str | None) -> tuple[dict[str, Any], str | None]:
    from app.kg_pipeline.queries import get_full_graph

    data = get_full_graph(graph_name)
    return data, graph_name


def _write(path: str | None, text: str) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="图谱完整性只读审计")
    parser.add_argument("--input", help="离线读口快照 JSON（nodes/edges）")
    parser.add_argument("--graph", help="AGE 图名；不传时用默认图")
    parser.add_argument("--json-out", help="JSON 报告输出路径")
    parser.add_argument("--md-out", help="Markdown 报告输出路径")
    parser.add_argument("--quiet", action="store_true", help="不向 stdout 打印 Markdown")
    args = parser.parse_args()

    if args.input:
        data, graph_name = _load_input(args.input)
    else:
        data, graph_name = _load_db(args.graph)

    report = audit_integrity(data.get("nodes") or [], data.get("edges") or [], graph_name=graph_name)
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
