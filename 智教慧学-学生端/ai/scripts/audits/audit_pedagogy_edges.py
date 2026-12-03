"""导出 pedagogy 层语义边，供逐条复核（只读）。

输出每条边的端点、关系、描述、证据、置信度和复核状态，并给出汇总。
不写图、不判断语义对错；复核结论由人/AI 子 Agent 在单独决策文件中给出，
再用 ``apply_edge_review.py`` 或 ``add_kg_edges.py`` 执行。

用法：
    python scripts/audits/audit_pedagogy_edges.py --json-out ../tmp/pedagogy.json \
        --md-out ../tmp/pedagogy.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.edge_relations import expand_edges  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.relation_specs import evidence_of  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

SEMANTIC_RELATIONS = {"依赖", "前提", "使用", "实现", "应用", "基于"}


def build_report(graph_name: str) -> dict:
    graph = get_full_graph(graph_name)
    nodes = {str(node.get("id")): node for node in graph.get("nodes") or []}
    edges = expand_edges(graph.get("edges") or [])
    rows = []
    for edge in edges:
        if str(edge.get("layer") or "") != "pedagogy":
            continue
        relation = str(edge.get("relationship_name") or "")
        if relation not in SEMANTIC_RELATIONS:
            continue
        source = nodes.get(str(edge.get("source")), {})
        target = nodes.get(str(edge.get("target")), {})
        rows.append({
            "source": str(edge.get("source") or ""),
            "source_name": str(source.get("name") or edge.get("source") or ""),
            "source_type": str(source.get("type") or ""),
            "target": str(edge.get("target") or ""),
            "target_name": str(target.get("name") or edge.get("target") or ""),
            "target_type": str(target.get("type") or ""),
            "relation": relation,
            "description": str(edge.get("description") or ""),
            "evidence_present": bool(evidence_of(edge)),
            "evidence_text": str(edge.get("evidence_text") or ""),
            "source_chunk_id": str(edge.get("source_chunk_id") or ""),
            "confidence": str(edge.get("confidence") or ""),
            "review_status": str(edge.get("review_status") or ""),
        })
    rows.sort(key=lambda item: (not item["evidence_present"], item["relation"],
                                item["source_name"], item["target_name"]))
    summary = {
        "graph_name": graph_name,
        "pedagogy_edges": len(rows),
        "with_evidence": sum(1 for row in rows if row["evidence_present"]),
        "without_evidence": sum(1 for row in rows if not row["evidence_present"]),
        "by_relation": dict(sorted(Counter(row["relation"] for row in rows).items())),
    }
    return {"summary": summary, "edges": rows}


def render_markdown(report: dict) -> str:
    summary = report["summary"]
    lines = [
        "# pedagogy 语义边复核清单（只读）",
        "",
        "> 类型：审计附件 | 状态：待复核 | 创建：2026-12-01 | 更新：2026-12-01 | 负责人：项目维护者",
        "> 边界：只列 pedagogy 层语义边，不代表语义正确；复核前不能升级为 fact。",
        "",
        f"- 图：`{summary['graph_name']}`",
        f"- pedagogy 语义边：{summary['pedagogy_edges']}（有证据 {summary['with_evidence']} / 空证据 {summary['without_evidence']}）",
        f"- 按关系：{summary['by_relation']}",
        "",
        "| # | 边 | 关系 | 证据 | chunk | 置信 | 复核 | 描述 |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for index, row in enumerate(report["edges"], 1):
        edge = f"{row['source_name']} → {row['target_name']}"
        evidence = "有" if row["evidence_present"] else "空"
        desc = row["description"].replace("|", "\\|").replace("\n", " ")[:80]
        lines.append(
            f"| {index} | {edge} | {row['relation']} | {evidence} | "
            f"{row['source_chunk_id']} | {row['confidence']} | {row['review_status']} | {desc} |"
        )
    lines.extend([
        "",
        "## 复核建议",
        "",
        "- 有证据且直接支持关系：`fix_evidence` 原引文 + `review_status=reviewed` → fact。",
        "- 证据只支持部分或关系过宽：先改关系/目标，再补引文。",
        "- 外部算法/笔记且教材无直接句：保留 pedagogy，标 `source_kind=external_note`。",
        "- 关系重复或明显错误：`delete`，并在决策 JSON 留理由。",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()
    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    report = build_report(graph_name)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
