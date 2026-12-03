# -*- coding: utf-8 -*-
"""只读导出知识图谱的先修边快照，供 47 小节矩阵做逐节核对。

读取当前数据结构图谱中关系名为“依赖/前提”的边，按源/目标节点的
`primary_section_uid` 映射到小节。无法映射到 `x.y` 小节的边单列在
`unmapped`，不猜测归属。不写数据库、不调用模型。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/audits/export_graph_prerequisites.py \
        --output ../docs/engineering/coverage/graph-prerequisites-2026-12-02.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import asyncpg

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

DEFAULT_URL = "postgresql://chuma:chuma@127.0.0.1:5432/chuma"
SECTION_RE = re.compile(r"^(\d+\.\d+)\s+(.+)$")
GRAPH_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _plain(value) -> str:
    text = str(value)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] == '"' else text


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", DEFAULT_URL)
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _graph_literal(name: str) -> str:
    if not GRAPH_NAME_RE.fullmatch(name):
        raise ValueError(f"图谱名不安全：{name}")
    return f"'{name}'"


def _section(code: str) -> dict | None:
    match = SECTION_RE.match(_plain(code).strip())
    if not match:
        return None
    return {"code": match.group(1), "name": _plain(code).strip()}


async def build() -> dict:
    connection = await asyncpg.connect(_database_url())
    try:
        await connection.execute("SET search_path = ag_catalog, public")
        version = await connection.fetchval("SELECT version_num FROM alembic_version")
        course = await connection.fetchrow(
            "SELECT course_id, course_name, kg_id FROM courses WHERE course_name = '数据结构' LIMIT 1"
        )
        if course is None:
            raise ValueError("未找到数据结构课程")
        graph = await connection.fetchrow(
            "SELECT id, graph_name FROM kg_graphs WHERE id = $1", course["kg_id"]
        )
        if graph is None:
            raise ValueError("课程未绑定图谱")
        graph_ref = _graph_literal(graph["graph_name"])

        rows = await connection.fetch(
            f"""
            SELECT source::text AS source, target::text AS target, rel::text AS rel,
                   source_section::text AS source_section,
                   target_section::text AS target_section
            FROM cypher({graph_ref}, $$
                MATCH (s:Entity)-[r:RELATION]->(n:Entity)
                WHERE r.relationship_name IN ['依赖', '前提']
                RETURN s.name AS source, n.name AS target,
                       r.relationship_name AS rel,
                       s.primary_section_uid AS source_section,
                       n.primary_section_uid AS target_section
            $$) AS (
                source agtype, target agtype, rel agtype,
                source_section agtype, target_section agtype
            )
            """
        )
        sections: dict[str, dict] = {}
        unmapped: list[dict] = []
        for row in rows:
            source = _plain(row["source"]).strip()
            target = _plain(row["target"]).strip()
            relation = _plain(row["rel"]).strip()
            source_section = _section(row["source_section"])
            target_section = _section(row["target_section"])
            if source_section is None or target_section is None:
                unmapped.append({
                    "source": source,
                    "target": target,
                    "relation": relation,
                    "source_primary_section": _plain(row["source_section"]).strip(),
                    "target_primary_section": _plain(row["target_section"]).strip(),
                })
                continue
            item = sections.setdefault(target_section["code"], {
                "section_code": target_section["code"],
                "section_name": target_section["name"],
                "incoming": [],
            })
            item["incoming"].append({
                "source_section": source_section["code"],
                "source_section_name": source_section["name"],
                "source": source,
                "target": target,
                "relation": relation,
            })
        for item in sections.values():
            item["incoming"].sort(key=lambda row: (
                [int(part) for part in row["source_section"].split(".")],
                row["source"],
                row["target"],
            ))
        return {
            "schema_version": "graph-prerequisites/1.0.0",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "database": {
                "alembic_version": version,
                "course_id": course["course_id"],
                "course_name": course["course_name"],
                "kg_id": course["kg_id"],
                "graph_id": graph["id"],
                "graph_name": graph["graph_name"],
            },
            "summary": {
                "edges": len(rows),
                "mapped_edges": sum(len(item["incoming"]) for item in sections.values()),
                "unmapped_edges": len(unmapped),
                "sections_with_incoming": len(sections),
            },
            "sections": sections,
            "unmapped": unmapped,
            "note": (
                "只读快照；按 primary_section_uid 映射到 x.y 小节。"
                "图谱边存在不等于教师确认或教材前置核对完成。"
            ),
        }
    finally:
        await connection.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, help="写入 JSON 的路径")
    args = parser.parse_args()
    report = asyncio.run(build())
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = report["summary"]
    print(
        f"先修边 {summary['edges']} 条：映射 {summary['mapped_edges']}、"
        f"未映射 {summary['unmapped_edges']}、覆盖 {summary['sections_with_incoming']} 节；"
        f"写入 {path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
