"""数据库连接与会话管理"""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.engine import make_url

from app.core.config import settings

# 无时区时间列采用UTC；不能让PG服务器本地时区改变now()落库日期。
# 只设置本应用asyncpg会话，不修改数据库/实例配置，SQLite测试保持原行为。
connect_args = ({"server_settings": {"timezone": "UTC"}}
                if make_url(settings.DATABASE_URL).drivername == "postgresql+asyncpg" else {})
engine = create_async_engine(settings.DATABASE_URL, echo=settings.DEBUG, connect_args=connect_args)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with async_session() as session:
        yield session
