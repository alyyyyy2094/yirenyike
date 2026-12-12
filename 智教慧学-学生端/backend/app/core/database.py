"""数据库连接与会话管理"""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.engine import make_url

from app.core.config import settings

# 无时区时间列采用UTC；不能让PG服务器本地时区改变now()落库日期。
# 只设置本应用asyncpg会话，不修改数据库/实例配置，SQLite测试保持原行为。
connect_args = ({"server_settings": {"timezone": "UTC"}}
                if make_url(settings.DATABASE_URL).drivername == "postgresql+asyncpg" else {})
# 云端沙箱可在响应结束后挂起，避免未完成的只读事务长期阻塞迁移。
if settings.AGENTARTS_WORKSPACE_RUNTIME and connect_args:
    connect_args["server_settings"].update(
        application_name="agentarts-workspace", idle_in_transaction_session_timeout="300000",
    )
engine = create_async_engine(
    settings.DATABASE_URL, echo=settings.DEBUG, connect_args=connect_args,
    pool_pre_ping=settings.AGENTARTS_WORKSPACE_RUNTIME,
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with async_session() as session:
        yield session
