"""存量孤儿图体检工具（只读；STATUS 已知问题 5 配套，2026-10-10）

背景：删图链路早期实现不校验 ai 清理结果就删除 kg_graphs 行，AGE 侧可能残留
"有图数据、无注册记录"的孤儿图。删除链路已于 2026-10-10 改为"清理失败保留记录
可重试"（backend/app/api/knowledge.py），本工具用于体检与清理历史遗留孤儿。

用法（Git Bash，ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_orphan_graphs.py            # 只读列出
    .venv/Scripts/python.exe scripts/audits/audit_orphan_graphs.py --drop <图名> --yes

孤儿判定：ag_catalog.ag_graph 存在同名图、而 kg_graphs 表无同 graph_name 行。
注意 kg_graphs 中 pending/failed 状态的行不算孤儿方向的反例——本工具只关心
"AGE 有、表没有"的方向；"表有、AGE 没有"由构建对账逻辑处理，不在此列。
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from psycopg import sql  # noqa: E402

from app.kg_pipeline.age_client import GRAPH_NAME_RE, connect_age  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="AGE 孤儿图体检")
    parser.add_argument("--drop", metavar="图名", help="删除指定孤儿图（须同时给 --yes）")
    parser.add_argument("--yes", action="store_true", help="确认执行删除")
    args = parser.parse_args()

    conn = connect_age()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM ag_catalog.ag_graph ORDER BY name")
            age_graphs = {row[0] for row in cur.fetchall()}
            cur.execute("SELECT graph_name FROM kg_graphs")
            registered = {row[0] for row in cur.fetchall()}

        orphans = sorted(g for g in age_graphs if g not in registered)
        missing = sorted(g for g in registered if g not in age_graphs)

        print(f"AGE 图总数: {len(age_graphs)}，注册记录: {len(registered)}")
        if orphans:
            print("孤儿图（AGE 有、kg_graphs 无记录）:")
            for name in orphans:
                print(f"  - {name}")
        else:
            print("无孤儿图 ✓")
        if missing:
            print("对账提示（kg_graphs 有、AGE 无图；多为 pending/failed 构建残留，非本工具范围）:")
            for name in missing:
                print(f"  - {name}")

        if args.drop:
            if not args.yes:
                sys.exit("拒绝执行：删除须同时传 --yes 确认")
            if not GRAPH_NAME_RE.match(args.drop or ""):
                sys.exit(f"非法图谱名: {args.drop!r}")
            if args.drop not in orphans:
                sys.exit(f"'{args.drop}' 不在孤儿清单中（不存在或仍有注册记录），拒绝删除")
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("SELECT * FROM ag_catalog.drop_graph({}, true)").format(
                        sql.Literal(args.drop)
                    )
                )
            print(f"已删除孤儿图: {args.drop}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
