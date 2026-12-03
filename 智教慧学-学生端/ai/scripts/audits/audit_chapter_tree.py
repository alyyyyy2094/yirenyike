"""章节树体检：扫描基准图中被 ≥2 个顶层章"包含"的知识点（跨章共享清单）。

背景（2026-10-09 题库章节污染治理）：题库/复习路径按"知识点整棵章子树、多章并集"
归属，笔记合并若用"包含"边收编了其他章已有知识点，题会跨章同现（实测：笔记
"二叉树的退化"收编第 2 章"链表"，链表题混进树章模块）。合并写入层已加收编拦截
（storage_append.write_append，annexation_blocked），本脚本用于存量体检——
列出所有跨章共享知识点，人工判断哪些是合理引用（如平衡二叉树挂第5/7章）、
哪些是污染需要删边。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_chapter_tree.py [graph_name]
不传 graph_name 时解析默认图（kg_graphs 表）。只读不改图。
"""
import sys

from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeStorage, _escape


def audit(graph_name: str | None = None) -> None:
    storage = AgeStorage(graph_name=graph_name)
    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH (top:Entity {{type:'Chapter'}})-[:RELATION {{relationship_name:'包含'}}]->(mid)"
                f"-[:RELATION*0..3 {{relationship_name:'包含'}}]->(k) "
                f"WHERE top.name STARTS WITH '第' "
                f"RETURN k.name, collect(DISTINCT top.name) "
                f"$$) AS (node agtype, chapters agtype);"
            )
            shared: dict[str, list[str]] = {}
            for row in cur.fetchall():
                node = _strip_agtype(row[0])
                chapters_raw = _strip_agtype(row[1]) or "[]"
                import json

                try:
                    chapters = json.loads(chapters_raw)
                except (TypeError, ValueError):
                    chapters = [chapters_raw]
                top_levels = sorted({c for c in chapters if str(c).startswith("第")})
                if len(top_levels) >= 2:
                    shared[node] = top_levels
        print(f"[audit] graph={storage._graph_name}")
        print(f"[audit] 被 ≥2 个顶层章包含的知识点：{len(shared)} 个")
        for node in sorted(shared):
            print(f"  {node}  <-  {' / '.join(shared[node])}")
        print(
            "[audit] 判读提示：跨学科/跨章真实共享（如 平衡二叉树 第5/7章、栈 第1/3/6章）属合理引用；\n"
            "        同名异义合并或笔记收编带入的（如 链表 同时挂树章）属污染——\n"
            "        删除对应『包含』边即可，题库/复习路径归属自动恢复。"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    audit(sys.argv[1] if len(sys.argv) > 1 else None)
