"""AI 数据库访问公共层（AM-06）

`app.db.dsn` 是唯一连接串构造入口，`app.db.pgvector` 提供进程级 asyncpg
池与单连接回退，`app.db.redis` 提供共享 Redis 客户端；业务模块不再各自
拼 DSN、建池或每请求 `from_url`。
"""
from app.db.dsn import age_conninfo, pgvector_dsn

__all__ = ["age_conninfo", "pgvector_dsn"]
