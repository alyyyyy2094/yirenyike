"""AI 数据库访问公共层（AM-06）

`app.db.dsn` 是 AI 侧唯一的连接串构造入口；后续 asyncpg 池与 psycopg3
连接工厂也收口在本包，避免业务模块各写一份 host/port/password 拼装。
"""
from app.db.dsn import age_conninfo, pgvector_dsn

__all__ = ["age_conninfo", "pgvector_dsn"]
