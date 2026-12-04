"""任务身份校验先于读取上游结果，失效/旧任务默认拒绝。"""
from fastapi import HTTPException
from sqlalchemy import select
from app.core.account_scope import actor_id
from app.core.database import async_session
from app.core.unit_of_work import commit_or_flush
from app.models.account_task import AccountTask


async def remember_task(kind: str, task_id: str | None, target_graph_id: int | None = None):
    if actor_id.get() is None:
        raise HTTPException(403, '任务缺少已认证账号')
    if not task_id:
        raise HTTPException(502, '上游缺少任务ID')
    async with async_session() as db:
        row = await db.get(AccountTask, (kind, task_id))
        if row is not None and (row.owner_id != actor_id.get() or row.target_graph_id != target_graph_id):
            raise HTTPException(409, '任务身份冲突')
        if row is None:
            db.add(AccountTask(kind=kind, task_id=task_id, owner_id=actor_id.get(), target_graph_id=target_graph_id))
            await commit_or_flush(db)


async def require_task(kind: str, task_id: str):
    async with async_session() as db:
        row = (await db.scalars(select(AccountTask).where(AccountTask.kind == kind,
            AccountTask.task_id == task_id, AccountTask.owner_id == actor_id.get()))).first()
    if row is None:
        raise HTTPException(404, '任务不存在或不属于当前账号')
    if kind.startswith('kg_'):
        if row.target_graph_id is None:
            raise HTTPException(404, '任务缺少有效图谱归属')
        from app.core.account_scope import require_graph
        async with async_session() as db:
            await require_graph(db, graph_id=row.target_graph_id, write=kind != 'kg_build')
    return row
