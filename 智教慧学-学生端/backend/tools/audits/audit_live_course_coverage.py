# -*- coding: utf-8 -*-
"""只读导出当前数据库的课程覆盖快照（P0/A004 实库核对）。

读取 alembic 版本、课程/图谱、47 小节 UID、Chapter 扩展节点、包含/先修边、
教材切片可见性、题库可见性与审核资源计数。不写数据库、不调用模型。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/audits/audit_live_course_coverage.py \
        --output ../docs/engineering/coverage/live-course-snapshot-2026-11-19.json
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

from app.services.learning_capabilities import CAPABILITIES

SECTION_RE = re.compile(r"^(\d+)\.(\d+)\s+(.+)$")
CHAPTER_RE = re.compile(r"^第(\d+)章\s+(.+)$")
DEFAULT_URL = "postgresql://chuma:chuma@127.0.0.1:5432/chuma"
GRAPH_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _plain(value) -> str:
    text = str(value)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] == '"' else text


def _int(value) -> int:
    return int(_plain(value))


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", DEFAULT_URL)
    return url.replace("postgresql+asyncpg://", "postgresql://")


def _graph_literal(name: str) -> str:
    if not GRAPH_NAME_RE.fullmatch(name):
        raise ValueError(f"图谱名不安全：{name}")
    return f"'{name}'"


def _section_nodes() -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for capability in CAPABILITIES:
        if len(capability.section_names) != 1:
            continue
        name = capability.section_names[0]
        match = SECTION_RE.match(name)
        if not match:
            continue
        rows[f"{match.group(1)}.{match.group(2)}"] = {
            "capability": capability,
            "section_name": name,
            "practice_nodes": list(dict.fromkeys((name, *capability.practice_node_names))),
        }
    if len(rows) != 47:
        raise ValueError(f"能力注册表应有 47 小节，实际 {len(rows)}")
    return rows


async def build() -> dict:
    connection = await asyncpg.connect(_database_url())
    try:
        await connection.execute("SET search_path = ag_catalog, public")
        version = await connection.fetchval("SELECT version_num FROM alembic_version")
        course = await connection.fetchrow(
            "SELECT course_id, course_name, kg_id FROM courses WHERE course_name = '数据结构' LIMIT 1")
        if course is None:
            raise ValueError("未找到数据结构课程")
        graph = await connection.fetchrow(
            "SELECT id, graph_name FROM kg_graphs WHERE id = $1", course["kg_id"])
        if graph is None:
            raise ValueError("课程未绑定图谱")
        graph_name = graph["graph_name"]
        graph_ref = _graph_literal(graph_name)

        chapter_rows = await connection.fetch(
            f"""
            SELECT uid::text AS uid, name::text AS name
            FROM cypher({graph_ref}, $$
                MATCH (n:Entity) WHERE n.type = 'Chapter'
                RETURN n.uid, n.name
            $$) AS (uid agtype, name agtype)
            """)
        chapters = {row["name"]: row["uid"] for row in chapter_rows}
        duplicate_chapter_names = len(chapter_rows) - len(chapters)
        chapter_meta = {}
        extensions = []
        for name, uid in chapters.items():
            match = CHAPTER_RE.match(name)
            if match:
                chapter_meta[match.group(1)] = {"name": name, "uid": uid}
            elif not SECTION_RE.match(name):
                extensions.append({"name": name, "uid": uid})

        relation_rows = await connection.fetch(
            f"""
            SELECT rel::text AS rel, n::text AS n
            FROM cypher({graph_ref}, $$
                MATCH ()-[r:RELATION]->() RETURN r.relationship_name, count(*)
            $$) AS (rel agtype, n agtype)
            """)
        relation_names = {_plain(row["rel"]): _int(row["n"]) for row in relation_rows}

        containment_rows = await connection.fetch(
            f"""
            SELECT uid::text AS uid, n::text AS n
            FROM cypher({graph_ref}, $$
                MATCH (s:Entity)-[r:RELATION]->(n:Entity)
                WHERE s.type = 'Chapter' AND r.relationship_name = '包含'
                RETURN s.uid, count(n)
            $$) AS (uid agtype, n agtype)
            """)
        containment = {row["uid"]: _int(row["n"]) for row in containment_rows}

        prerequisite_rows = await connection.fetch(
            f"""
            SELECT uid::text AS uid, n::text AS n
            FROM cypher({graph_ref}, $$
                MATCH (s:Entity)-[r:RELATION]->(n:Entity)
                WHERE s.type = 'Chapter' AND r.relationship_name IN ['依赖', '前提']
                RETURN s.uid, count(n)
            $$) AS (uid agtype, n agtype)
            """)
        prerequisites = {row["uid"]: _int(row["n"]) for row in prerequisite_rows}

        sections = []
        missing = []
        for code, item in sorted(_section_nodes().items(), key=lambda pair: [int(x) for x in pair[0].split(".")]):
            name = item["section_name"]
            uid = chapters.get(name)
            if uid is None:
                missing.append({"code": code, "name": name, "reason": "图中无同名 Chapter 节点"})
                continue
            chapter_code = code.split(".")[0]
            chunk_pattern = f"%> {name}"
            textbook = await connection.fetchrow(
                """
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE owner_id IS NULL AND is_public) AS visible,
                       count(*) FILTER (WHERE owner_id IS NULL AND NOT is_public) AS shared_hidden,
                       count(*) FILTER (WHERE owner_id IS NOT NULL) AS private,
                       count(*) FILTER (WHERE metadata->>'chapter_path' LIKE $1) AS anchored
                FROM document_chunks
                WHERE kg_graph_id = $2
                  AND metadata->>'chapter_path' LIKE $1
                """, chunk_pattern, graph["id"])
            questions = await connection.fetchrow(
                """
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE owner_id IS NULL AND is_public) AS visible,
                       count(*) FILTER (WHERE owner_id IS NULL AND NOT is_public) AS shared_hidden,
                       count(*) FILTER (WHERE owner_id IS NOT NULL) AS private
                FROM questions
                WHERE course_id = $1 AND kg_id = $2 AND kg_node_name = ANY($3::text[])
                """, course["course_id"], course["kg_id"], item["practice_nodes"])
            sections.append({
                "code": code,
                "name": name,
                "uid": uid,
                "chapter_code": chapter_code,
                "chapter_uid": chapter_meta.get(chapter_code, {}).get("uid"),
                "containment_targets": containment.get(uid, 0),
                "prerequisite_edges": prerequisites.get(uid, 0),
                "textbook": {
                    "chunk_count": textbook["total"],
                    "visible_chunk_count": textbook["visible"],
                    "shared_hidden_chunk_count": textbook["shared_hidden"],
                    "private_chunk_count": textbook["private"],
                    "anchored_chunk_count": textbook["anchored"],
                },
                "questions": {
                    "total": questions["total"],
                    "visible": questions["visible"],
                    "shared_hidden": questions["shared_hidden"],
                    "private": questions["private"],
                    "practice_nodes": item["practice_nodes"],
                },
            })

        resources = await connection.fetchrow(
            """
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE reviewed) AS reviewed,
                   count(*) FILTER (WHERE scope LIKE 'node:%') AS section_scoped,
                   count(*) FILTER (WHERE code LIKE 'general:%') AS general
            FROM learning_resources
            """)
        counts = {}
        for table in ("students", "questions", "document_chunks", "learning_resources",
                      "learning_topics", "learning_runs", "learning_catalogs",
                      "learning_goal_sessions", "learning_study_plans"):
            counts[table] = await connection.fetchval(f"SELECT count(*) FROM {table}")
        question_visibility = await connection.fetchrow(
            """
            SELECT count(*) FILTER (WHERE owner_id IS NULL AND is_public) AS public,
                   count(*) FILTER (WHERE owner_id IS NULL AND NOT is_public) AS shared_hidden,
                   count(*) FILTER (WHERE owner_id IS NOT NULL) AS private
            FROM questions
            """)
        chunk_visibility = await connection.fetchrow(
            """
            SELECT count(*) FILTER (WHERE owner_id IS NULL AND is_public) AS public,
                   count(*) FILTER (WHERE owner_id IS NULL AND NOT is_public) AS shared_hidden,
                   count(*) FILTER (WHERE owner_id IS NOT NULL) AS private
            FROM document_chunks
            """)
        return {
            "snapshot_version": "live-course-snapshot/1.0.0",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "database": {
                "alembic_version": version,
                "course_id": course["course_id"],
                "course_name": course["course_name"],
                "kg_id": course["kg_id"],
                "graph_id": graph["id"],
                "graph_name": graph_name,
            },
            "counts": counts,
            "visibility": {
                "questions": dict(question_visibility),
                "document_chunks": dict(chunk_visibility),
            },
            "graph": {
                "chapter_nodes": len(chapters),
                "section_nodes": len(sections),
                "chapter_containers": len(chapter_meta),
                "extension_nodes": len(extensions),
                "duplicate_chapter_names": duplicate_chapter_names,
                "relations": sum(relation_names.values()),
                "relation_names": relation_names,
                "extensions": extensions,
            },
            "resources": dict(resources),
            "sections": sections,
            "missing_sections": missing,
            "warnings": [
                *(["存在同名 Chapter 节点，按名字映射可能覆盖。"] if duplicate_chapter_names else []),
                "题库按 kg_node_name 与方法练习节点匹配；仅按 kg_node_uid 挂接的题未计入。",
                "教材切片按 metadata.chapter_path 后缀匹配小节名；未锚定切片不计入本节。",
                "先修边当前统计关系名 '依赖'/'前提'，方向和粒度仍需教师审校。",
            ],
        }
    finally:
        await connection.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    data = asyncio.run(build())
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已导出 {len(data['sections'])} 个小节实库快照 -> {path}")
    if data["missing_sections"]:
        print(f"缺失 {len(data['missing_sections'])} 个小节：{data['missing_sections']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
