"""显式目标库只读对账；不加载应用配置，不升级、stamp或修复数据。"""
import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


def catalog_value(value):
    """部分PG/驱动组合把系统目录char返回bytes，严格转为UTF-8文本。"""
    return value.decode("utf-8") if isinstance(value, bytes) else value


async def collect(conn):
    """调用方必须先开启只读事务；只输出结构与聚合数量，不输出学生内容。"""
    if await conn.scalar(text("SHOW transaction_read_only")) != "on":
        raise RuntimeError("对账必须在只读事务中执行")

    async def rows(sql):
        return [{key: catalog_value(value) for key, value in row.items()}
                for row in (await conn.execute(text(sql))).mappings()]

    report = {
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "expected_head": "024",
        "upgrade_authorized": False,
        "database": await rows("SELECT current_database() AS name, "
                               "inet_server_addr()::text AS address, inet_server_port() AS port, "
                               "current_setting('server_version') AS server_version"),
        "transaction_read_only": True,
        "extensions": await rows("SELECT extname, extversion FROM pg_extension ORDER BY extname"),
        "columns": await rows("SELECT table_name, column_name, data_type, udt_name, "
                              "is_nullable, column_default FROM information_schema.columns "
                              "WHERE table_schema='public' ORDER BY table_name, ordinal_position"),
        "constraints": await rows("SELECT c.relname AS table_name, k.conname AS name, "
                                  "k.contype AS type, pg_get_constraintdef(k.oid) AS definition "
                                  "FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid "
                                  "JOIN pg_namespace n ON n.oid=c.relnamespace "
                                  "WHERE n.nspname='public' ORDER BY c.relname,k.conname"),
        "indexes": await rows("SELECT tablename AS table_name,indexname AS name,indexdef AS definition "
                              "FROM pg_indexes WHERE schemaname='public' ORDER BY tablename,indexname"),
    }
    tables = {}
    for col in report["columns"]:
        tables.setdefault(col["table_name"], set()).add(col["column_name"])
    report["revisions"] = (
        [r["version_num"] for r in await rows("SELECT version_num FROM public.alembic_version ORDER BY version_num")]
        if "version_num" in tables.get("alembic_version", set()) else []
    )
    # 数量仅针对业务关键表；限定常量表名，避免客户端标识符拼接。
    report["row_counts"] = {}
    for table in ("students", "courses", "kg_graphs", "questions", "exercise_records",
                  "student_knowledge_mastery", "stuck_points", "review_items",
                  "daily_profiles", "daily_questions", "video_notes",
                  "review_grade_log", "study_time_log", "operation_questions", "operation_records",
                  "teachers", "classes", "teacher_class", "teacher_course", "interaction_messages",
                  "interaction_answers", "learning_nodes", "node_answer_events", "node_learning_states"):
        report["row_counts"][table] = (
            await conn.scalar(text(f'SELECT count(*) FROM public."{table}"')) if table in tables else None
        )
    report["mastery_pk"] = [r["name"] for r in await rows(
        "SELECT a.attname AS name FROM pg_constraint c "
        "JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace "
        "JOIN unnest(c.conkey) WITH ORDINALITY k(attnum,ord) ON true "
        "JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.attnum "
        "WHERE n.nspname='public' AND t.relname='student_knowledge_mastery' "
        "AND c.contype='p' ORDER BY k.ord")]
    report["embedding_type"] = catalog_value(await conn.scalar(text(
        "SELECT format_type(a.atttypid,a.atttypmod) FROM pg_attribute a "
        "JOIN pg_class t ON t.oid=a.attrelid JOIN pg_namespace n ON n.oid=t.relnamespace "
        "WHERE n.nspname='public' AND t.relname='document_chunks' AND a.attname='embedding' "
        "AND NOT a.attisdropped")))
    report["duplicate_card_groups"] = None
    if {"stu_id", "target_type", "kg_node_name"} <= tables.get("review_items", set()):
        report["duplicate_card_groups"] = await conn.scalar(text(
            "SELECT count(*) FROM (SELECT stu_id,kg_node_name FROM public.review_items "
            "WHERE target_type='card' AND kg_node_name IS NOT NULL "
            "GROUP BY stu_id,kg_node_name HAVING count(*)>1) d"))
    report["cross_course_mastery_groups"] = None
    if {"stu_id", "course_id", "kg_node_name"} <= tables.get("student_knowledge_mastery", set()):
        report["cross_course_mastery_groups"] = await conn.scalar(text(
            "SELECT count(*) FROM (SELECT stu_id,kg_node_name FROM public.student_knowledge_mastery "
            "GROUP BY stu_id,kg_node_name HAVING count(DISTINCT course_id)>1) d"))
    report["review_notes"] = [
        "报告不是升级许可；需与部署所用Git提交、历史迁移文件、备份副本共同核对。",
        "015/016及更早编号曾被B用于不同迁移；版本号不能单独证明结构来自主线。",
        "不自动stamp、删除重复闪卡、补历史UID或推断课程；原库升级需独立授权。",
        "public结构与数量核查不等于AGE图节点身份、RAG或模型/页面验收。",
    ]
    return report


async def audit(args):
    raw = os.environ.get("B_AUDIT_DATABASE_URL")
    if not raw:
        raise ValueError("须通过进程环境B_AUDIT_DATABASE_URL显式指定数据库；不读取.env")
    url = make_url(raw)
    if url.get_backend_name() != "postgresql":
        raise ValueError("只支持PostgreSQL")
    if (url.host, url.port, url.database) != (args.host, args.port, args.database):
        raise ValueError("连接目标与显式host/port/database不一致，拒绝连接")
    # 禁止连接参数另行覆盖目标或注入session设置。
    if url.query:
        raise ValueError("不接受URL附加参数，请使用明确的主机/端口/库名")
    engine = create_async_engine(url.set(drivername="postgresql+asyncpg"), connect_args={"timeout": 10})
    try:
        async with engine.connect() as conn:
            async with conn.begin():
                await conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                await conn.execute(text("SET LOCAL statement_timeout='30s'"))
                await conn.execute(text("SET LOCAL lock_timeout='3s'"))
                report = await collect(conn)
        output = Path(args.output)
        serialized = json.dumps(report, ensure_ascii=False, indent=2)
        # 不覆盖已有报告；连接凭据不进入报告。
        with output.open("x", encoding="utf-8") as handle:
            handle.write(serialized)
        print(f"只读对账报告已生成：{output.resolve()}")
        print(f"版本={report['revisions']}，掌握度主键={report['mastery_pk']}，"
              f"重复闪卡组={report['duplicate_card_groups']}；尚未批准升级")
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--output", required=True, help="仓库外的新JSON报告路径")
    args = parser.parse_args()
    try:
        asyncio.run(audit(args))
    except Exception as exc:
        # 驱动错误可能含连接信息，不打印异常正文或堆栈。
        parser.exit(1, f"对账未完成（{type(exc).__name__}），未生成成功报告；请核对目标、权限与超时。\n")


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
