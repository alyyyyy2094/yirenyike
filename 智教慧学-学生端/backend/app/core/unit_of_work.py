"""统一事务边界（AM-03）。

约定：

1. 业务 service 只接收 ``AsyncSession``，用 ``flush()`` 暴露待提交状态，不自行
   ``commit()``/``rollback()``；
2. HTTP 写入口、回执协调器和后台 worker 用 ``UnitOfWork`` 包住一组写操作，正常
   退出时统一提交，异常时整组回滚；
3. 需要“先持久化、后恢复”的多阶段写（学习回执）用 ``checkpoint()`` 显式提交阶段
   结果，恢复语义仍由回执状态机负责；
4. 尚未完成所有权迁移的旧 service 如必须复用，交给它 ``deferred``（commit 降级为
   flush）。这是过渡适配器，新代码不得使用。

同一会话同一时刻只允许一个 ``UnitOfWork``；嵌套会直接报错，避免两个提交者互相
覆盖。这里不做请求级全局中间件：事务范围必须由具体写入口显式声明，避免把外部
模型/HTTP 调用包进数据库事务。
"""
from __future__ import annotations

import contextvars
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession


class UnitOfWorkError(RuntimeError):
    """事务所有权使用错误（嵌套、越界提交等）。"""


_current: contextvars.ContextVar["UnitOfWork | None"] = contextvars.ContextVar(
    "current_unit_of_work", default=None,
)


class DeferredSession:
    """过渡适配器：把旧 service 的 ``commit()`` 降级为 ``flush()``。

    AM-03 只允许在尚未迁移完成的旧服务边界内使用；新代码应直接接收 session 并只
    调用 ``flush()``。旧服务若显式 ``rollback()``，这里仍透传给真实会话，表示整组
    效果失败，由外层 ``UnitOfWork`` 统一收尾。
    """

    __slots__ = ("_session",)

    def __init__(self, session: AsyncSession):
        self._session = session

    @property
    def session(self) -> AsyncSession:
        """兼容旧 DeferredSession 的 ``.session`` 访问。"""
        return self._session

    def __getattr__(self, name):
        return getattr(self._session, name)

    async def commit(self) -> None:
        await self._session.flush()


class UnitOfWork:
    """一个会话上的唯一提交者。"""

    def __init__(self, session: AsyncSession):
        self.session = session
        self._token: contextvars.Token | None = None
        self._entered = False
        self._finished = False
        self._checkpoints = 0

    @property
    def deferred(self) -> DeferredSession:
        """供未迁移旧服务使用的过渡会话。"""
        return DeferredSession(self.session)

    @property
    def checkpoints(self) -> int:
        return self._checkpoints

    @classmethod
    @asynccontextmanager
    async def join(cls, session: AsyncSession) -> AsyncIterator["UnitOfWork"]:
        """加入当前会话已有的事务；没有则新建一个。

        与直接构造 ``UnitOfWork`` 不同，``join`` 用于同一调用链内部的组合：
        外层已经持有提交权时只复用，不产生第二个提交者；独立调用时才自行提交。
        """
        current = _current.get()
        if current is not None:
            if current.session is not session:
                raise UnitOfWorkError("不支持跨会话组合 UnitOfWork；请拆成独立写入口")
            yield current
            return
        async with cls(session) as uow:
            yield uow

    async def __aenter__(self) -> "UnitOfWork":
        if self._entered or self._finished:
            raise UnitOfWorkError("UnitOfWork 不能重复进入或复用")
        if (current := _current.get()) is not None:
            if current.session is self.session:
                raise UnitOfWorkError("同一会话不能嵌套 UnitOfWork")
            raise UnitOfWorkError("不支持跨会话嵌套 UnitOfWork；请拆成独立写入口")
        self._entered = True
        self._token = _current.set(self)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is None:
                try:
                    await self.session.commit()
                except BaseException:
                    # 提交失败也要把会话恢复到可继续使用的状态。
                    await self.session.rollback()
                    raise
            else:
                await self.session.rollback()
        finally:
            self._finished = True
            if self._token is not None:
                _current.reset(self._token)
                self._token = None
        return False

    async def checkpoint(self) -> None:
        """显式提交阶段结果（如回执先落库、效果后恢复）。"""
        self._ensure_active()
        await self.session.commit()
        self._checkpoints += 1

    async def flush(self) -> None:
        self._ensure_active()
        await self.session.flush()

    async def rollback(self) -> None:
        self._ensure_active()
        await self.session.rollback()

    @asynccontextmanager
    async def savepoint(self) -> AsyncIterator[None]:
        """保存点：单个效果失败只回滚该效果，不污染外层事务。"""
        self._ensure_active()
        async with self.session.begin_nested():
            yield

    def _ensure_active(self) -> None:
        if not self._entered or self._finished:
            raise UnitOfWorkError("UnitOfWork 未进入或已结束")


def current_unit_of_work() -> UnitOfWork | None:
    """返回当前上下文中的提交者（只读诊断用）。"""
    return _current.get()


def _real_session(session: AsyncSession) -> AsyncSession:
    return session.session if isinstance(session, DeferredSession) else session


async def commit_or_flush(session: AsyncSession) -> None:
    """服务层唯一允许的提交出口。

    外层存在 ``UnitOfWork`` 时降级为 ``flush``，把提交权留给写入口；独立调用
    （测试、脚本、尚未包 UoW 的旧入口）保持原有提交语义，避免行为回退。
    """
    if isinstance(session, DeferredSession):
        # 过渡适配器本身就是“commit 降级为 flush”。
        await session.commit()
        return
    real = _real_session(session)
    uow = _current.get()
    if uow is None:
        await real.commit()
        return
    if uow.session is not real:
        raise UnitOfWorkError("服务与会话不属于当前 UnitOfWork")
    await real.flush()


async def reset_session_after_error(session: AsyncSession) -> None:
    """独立服务的错误恢复：无外层 UoW 时回滚，有外层时拒绝局部回滚。

    UnitOfWork 内应使用 ``uow.savepoint()`` 隔离单个效果；直接回滚会把整组
    已完成的写入一起丢掉，因此这里显式报错而不是静默降级。
    """
    if isinstance(session, DeferredSession):
        real = session.session
        uow = _current.get()
        if uow is not None and uow.session is real:
            raise UnitOfWorkError("UnitOfWork 内不允许 service 局部 rollback；请使用 savepoint")
        await real.rollback()
        return
    real = _real_session(session)
    uow = _current.get()
    if uow is None:
        await real.rollback()
        return
    if uow.session is not real:
        raise UnitOfWorkError("服务与会话不属于当前 UnitOfWork")
    raise UnitOfWorkError("UnitOfWork 内不允许 service 局部 rollback；请使用 savepoint")


async def checkpoint_or_commit(session: AsyncSession) -> None:
    """显式阶段边界：有外层 UoW 时 checkpoint，否则保持提交。

    用于“先持久化曝光/回执，再调用外部模型或继续恢复”的既有语义，不能被
    普通 flush 合并掉。
    """
    if isinstance(session, DeferredSession):
        real = session.session
        uow = _current.get()
        if uow is not None and uow.session is real:
            await uow.checkpoint()
            return
        await session.commit()
        return
    real = _real_session(session)
    uow = _current.get()
    if uow is None:
        await real.commit()
        return
    if uow.session is not real:
        raise UnitOfWorkError("服务与会话不属于当前 UnitOfWork")
    await uow.checkpoint()
