"""AI 侧数据库连接串唯一构造入口（AM-06）

约定：
- AGE 图、kg_graphs/courses/questions 等业务元数据、document_chunks/pgvector
  在同一个 PostgreSQL 实例；
- `AGE_*` 是唯一基础配置，`PGVECTOR_DSN` 只作为切片库的显式覆盖；
- psycopg3 使用 libpq conninfo（密码含空格/引号时由 make_conninfo 转义），
  asyncpg 使用 URL；业务模块不再手写第二份 f-string 拼接。
"""
from urllib.parse import quote

from app.config import settings


def age_conninfo() -> str:
    """返回 psycopg3/libpq 可用的 conninfo（AGE、业务元数据共用）。"""
    from psycopg.conninfo import make_conninfo

    return make_conninfo(
        host=settings.AGE_HOST,
        port=settings.AGE_PORT,
        dbname=settings.AGE_DB,
        user=settings.AGE_USER,
        password=settings.AGE_PASSWORD,
    )


def pgvector_dsn() -> str:
    """返回 asyncpg/psycopg 可用的 pgvector URL；PGVECTOR_DSN 优先。"""
    if settings.PGVECTOR_DSN:
        return settings.PGVECTOR_DSN
    user = quote(settings.AGE_USER or "", safe="")
    password = quote(settings.AGE_PASSWORD or "", safe="")
    database = quote(settings.AGE_DB or "", safe="")
    return (
        f"postgresql://{user}:{password}@{settings.AGE_HOST}:{settings.AGE_PORT}/{database}"
    )
