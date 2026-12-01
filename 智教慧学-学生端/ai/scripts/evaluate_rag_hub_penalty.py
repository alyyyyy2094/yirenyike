"""评估 RAG 图信号融合的枢纽偏好与惩罚（只读，不写库）。

用 27 张事实卡的教材证据 chunk 作为弱相关性标签：对每个概念用向量检索
取 top-30，再按现有融合公式与不同枢纽惩罚 α 重排，统计 top-1/3/5 命中、
MRR 和 top-5 平均度因子。指标只说明“概念证据是否还在前列”，不是真人
相关性标注，也不能外推教学质量。

用法：
    python scripts/evaluate_rag_hub_penalty.py --json-out ../tmp/rag-hub-eval.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_pgvector_dsn, settings  # noqa: E402
from app.engines.rag.embedding import EmbeddingClient  # noqa: E402
from app.kg_pipeline.edge_relations import expand_edges  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
CARD_FILES = (
    REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-core-2026-11-30.json",
    REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-p0-2026-12-01.json",
    REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-p1-2026-12-01.json",
)
DEFAULT_ALPHAS = (0.0, 0.1, 0.2, 0.3, 0.5)


def load_cases() -> list[dict[str, Any]]:
    cases = []
    for path in CARD_FILES:
        data = json.loads(path.read_text(encoding="utf-8"))
        for card in data.get("cards") or []:
            gold = sorted({
                int(item["chunk_id"])
                for item in card.get("evidence") or []
                if item.get("chunk_id") is not None
            })
            if card.get("node") and gold:
                cases.append({"concept": card["node"], "gold": gold})
    return cases


def build_degrees(graph: dict[str, Any]) -> tuple[dict[str, int], int]:
    degrees: dict[str, int] = {}
    node_name = {str(node.get("id")): str(node.get("name") or node.get("id"))
                 for node in graph.get("nodes") or []}
    for edge in expand_edges(graph.get("edges") or []):
        for nid in (edge.get("source"), edge.get("target")):
            name = node_name.get(str(nid), str(nid))
            degrees[name] = degrees.get(name, 0) + 1
    return degrees, max(degrees.values()) if degrees else 0


def degree_factor(entities: list[str], degrees: dict[str, int], max_degree: int) -> float:
    if not entities or max_degree <= 0:
        return 0.0
    avg = sum(degrees.get(entity, 0) for entity in entities) / len(entities)
    return math.log(avg + 1) / math.log(max_degree + 1)


def _metadata(row: Any) -> dict[str, Any]:
    meta = row["metadata"]
    if isinstance(meta, str):
        try:
            return json.loads(meta)
        except ValueError:
            return {}
    return meta or {}


def _score(cosine: float, factor: float, penalty: float) -> float:
    return cosine * (
        1 + settings.RAG_FUSION_ALPHA * factor - penalty * factor
    )


async def run(limit: int, alphas: tuple[float, ...], graph_id: int = 6) -> dict[str, Any]:
    cases = load_cases()
    graph = get_full_graph()
    degrees, max_degree = build_degrees(graph)
    embedder = EmbeddingClient(
        query_prefix="Represent this sentence for searching relevant passages: ",
    )
    import asyncpg

    conn = await asyncpg.connect(get_pgvector_dsn())
    results: dict[float, dict[str, Any]] = {
        alpha: {"hit1": 0, "hit3": 0, "hit5": 0, "mrr": 0.0,
                "degree_sum": 0.0, "cosine_sum": 0.0, "gold_rank": []}
        for alpha in alphas
    }
    per_case = []
    try:
        for case in cases:
            vector = await embedder.encode(case["concept"])
            rows = await conn.fetch(
                """
                SELECT id, chunk_text, metadata, embedding <=> $1::vector AS distance
                FROM document_chunks
                WHERE embedding IS NOT NULL AND is_public = true
                  AND kg_graph_id = $3
                ORDER BY distance ASC
                LIMIT $2
                """,
                str(vector),
                limit,
                graph_id,
            )
            candidates = []
            for row in rows:
                meta = _metadata(row)
                entities = [str(item) for item in (meta.get("entities") or [])]
                cosine = 1.0 - float(row["distance"])
                factor = degree_factor(entities, degrees, max_degree)
                candidates.append({
                    "id": int(row["id"]),
                    "cosine": cosine,
                    "factor": factor,
                })
            for alpha in alphas:
                ranked = sorted(
                    candidates,
                    key=lambda item: _score(item["cosine"], item["factor"], alpha),
                    reverse=True,
                )
                top5 = ranked[:5]
                rank = next(
                    (index for index, item in enumerate(ranked, 1) if item["id"] in case["gold"]),
                    None,
                )
                bucket = results[alpha]
                if rank == 1:
                    bucket["hit1"] += 1
                if rank and rank <= 3:
                    bucket["hit3"] += 1
                if rank and rank <= 5:
                    bucket["hit5"] += 1
                if rank:
                    bucket["mrr"] += 1.0 / rank
                bucket["degree_sum"] += sum(item["factor"] for item in top5) / len(top5)
                bucket["cosine_sum"] += sum(item["cosine"] for item in top5) / len(top5)
                if rank:
                    bucket["gold_rank"].append(rank)
            per_case.append({
                "concept": case["concept"],
                "gold": case["gold"],
                "top_ids": [item["id"] for item in candidates[:5]],
                "degrees": [round(item["factor"], 4) for item in candidates[:5]],
            })
    finally:
        await conn.close()

    total = len(cases)
    summary = {}
    for alpha, bucket in results.items():
        summary[str(alpha)] = {
            "cases": total,
            "hit@1": bucket["hit1"],
            "hit@3": bucket["hit3"],
            "hit@5": bucket["hit5"],
            "mrr": round(bucket["mrr"] / total, 4) if total else 0.0,
            "mean_top5_degree_factor": round(bucket["degree_sum"] / total, 4) if total else 0.0,
            "mean_top5_cosine": round(bucket["cosine_sum"] / total, 4) if total else 0.0,
            "median_gold_rank": (
                sorted(bucket["gold_rank"])[len(bucket["gold_rank"]) // 2]
                if bucket["gold_rank"] else None
            ),
        }
    return {
        "cases": total,
        "limit": limit,
        "graph_id": graph_id,
        "fusion_alpha": settings.RAG_FUSION_ALPHA,
        "summary": summary,
        "cases_detail": per_case,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# RAG 枢纽惩罚评估（只读）",
        "",
        f"- 样本：{report['cases']} 个事实卡概念；图 id={report.get('graph_id')}；"
        f"检索 top-{report['limit']}；融合增益 α={report['fusion_alpha']}",
        "- 标签：事实卡引用的教材 chunk；只说明证据是否留在前列，不是真人相关性标注。",
        "",
        "| 惩罚 α | hit@1 | hit@3 | hit@5 | MRR | top-5 平均度因子 | top-5 平均余弦 | 中位命中秩 |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for alpha, row in report["summary"].items():
        lines.append(
            f"| {alpha} | {row['hit@1']}/{row['cases']} | {row['hit@3']}/{row['cases']} | "
            f"{row['hit@5']}/{row['cases']} | {row['mrr']:.4f} | "
            f"{row['mean_top5_degree_factor']:.4f} | {row['mean_top5_cosine']:.4f} | "
            f"{row['median_gold_rank'] if row['median_gold_rank'] is not None else '—'} |"
        )
    lines.extend([
        "",
        "## 读法",
        "",
        "- 惩罚 α 越大，top-5 的平均度因子应下降；若 hit@5/MRR 同时下降，"
        "说明惩罚把核心教材 chunk 也压出了前列。",
        "- 本表只用于决定是否开启 `RAG_HUB_PENALTY_ALPHA`；"
        "真实问题、跨课程和弱网/生产环境仍需单独验证。",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--graph-id", type=int, default=6)
    parser.add_argument(
        "--alphas",
        default=",".join(str(value) for value in DEFAULT_ALPHAS),
        help="逗号分隔的惩罚系数",
    )
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()

    alphas = tuple(float(item) for item in args.alphas.split(",") if item.strip())
    report = asyncio.run(run(args.limit, alphas, args.graph_id))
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
