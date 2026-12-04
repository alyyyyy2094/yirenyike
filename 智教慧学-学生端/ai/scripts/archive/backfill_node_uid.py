"""为存量 AGE 图节点回填稳定 UID（uuid4），幂等：仅处理 n.uid 为空的节点。

用途：引入"节点稳定 UID"（改善项 6/7 地基）后的一次性存量修复。
新写入路径（graph_builder/storage/storage_append）已自动生成 uid，
本脚本只负责存量数据。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/archive/backfill_node_uid.py [graph_name]
不传 graph_name 时解析默认图（kg_graphs 表）。
"""
import sys
import uuid

from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeStorage, _escape


def backfill(graph_name: str | None = None) -> int:
    storage = AgeStorage(graph_name=graph_name)
    conn = storage._get_conn()
    filled = 0
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH (n:Entity) WHERE n.uid IS NULL RETURN n.id "
                f"$$) AS (id agtype);"
            )
            pending = [_strip_agtype(row[0]) for row in cur.fetchall()]
            for nid in pending:
                cur.execute(
                    f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                    f"MATCH (n:Entity {{id: '{_escape(nid)}'}}) "
                    f"SET n.uid = '{uuid.uuid4()}' "
                    f"$$) AS (n agtype);"
                )
                filled += 1
            print(f"[backfill] graph={storage._graph_name} 回填节点 uid: {filled}")
            return filled
    finally:
        conn.close()


if __name__ == "__main__":
    backfill(sys.argv[1] if len(sys.argv) > 1 else None)

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
