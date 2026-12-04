"""规范化写入口 facade：直接 REST 与 P5 正式命令共用同一策略和原服务。

它不复制判分、账本或状态机，只负责：
- 统一检查 `policy.py` 中的正式写策略；
- 把任务/练习写操作路由到原服务；
- 让 P5 正式命令和直接 REST 调用同一方法，避免两套判断漂移。
"""
from __future__ import annotations

from functools import wraps

from fastapi import HTTPException

from app.core.unit_of_work import UnitOfWork
from app.schemas.learning_goal import ConfirmGoal
from app.schemas.learning_run import (
    ControlRun, CreateRun, RunCommand, SubmitAttempt, WarmupCheck,
)
from app.services.learning_confirmed_goal import confirm_goal
from app.services.learning_receipt_service import LearningReceiptService
from app.services.learning_run_service import LearningRunService
from app.services.practice_service import PracticeService
from app.services.teaching_runtime.policy import policy_for


def write_entry(action: str):
    """把一个正式写方法包成事务边界；已有外层 UoW 时自动加入。"""
    def decorate(fn):
        @wraps(fn)
        async def wrapper(self, *args, **kwargs):
            self._check(action)
            async with UnitOfWork.join(self.db):
                return await fn(self, *args, **kwargs)
        return wrapper
    return decorate


class LearningWriteEntry:
    """正式写入口；调用方必须持有当前学生身份和同一数据库会话。"""

    def __init__(self, db, *, runs: LearningRunService | None = None,
                 receipts: LearningReceiptService | None = None):
        self.db = db
        self.runs = runs or LearningRunService()
        self.receipts = receipts or LearningReceiptService()

    @staticmethod
    def _check(action: str) -> None:
        policy = policy_for(action)
        if policy is None:
            raise HTTPException(500, f"写入口未登记策略：{action}")
        if not policy.formal_write or policy.read_only:
            raise HTTPException(500, f"写入口策略不是正式写：{action}")

    @write_entry("run:create")
    async def create_run(self, student: int, data: CreateRun):
        return await self.runs.create(self.db, student, data)

    @write_entry("run:control")
    async def control_run(self, student: int, run_id: str, data: ControlRun):
        return await self.runs.control(self.db, student, run_id, data)

    @write_entry("run:enter")
    async def enter_activity(self, student: int, activity_id: str, data: RunCommand):
        return await self.runs.enter(self.db, student, activity_id, data)

    @write_entry("run:acknowledge")
    async def acknowledge_activity(self, student: int, activity_id: str, data: RunCommand):
        return await self.runs.acknowledge(self.db, student, activity_id, data)

    @write_entry("run:submit")
    async def submit_attempt(self, student: int, attempt_id: str, data: SubmitAttempt):
        return await self.runs.submit(self.db, student, attempt_id, data)

    @write_entry("run:help")
    async def help_attempt(self, student: int, attempt_id: str, data: RunCommand):
        return await self.runs.help(self.db, student, attempt_id, data)

    @write_entry("run:replace")
    async def replace_attempt(self, student: int, attempt_id: str, data: RunCommand):
        return await self.runs.replace_assisted_check(self.db, student, attempt_id, data)

    @write_entry("run:retry_practice")
    async def retry_practice(self, student: int, attempt_id: str, data: RunCommand):
        return await self.runs.retry_practice(self.db, student, attempt_id, data)

    @write_entry("run:warmup_check")
    async def warmup_check(self, student: int, activity_id: str, data: WarmupCheck):
        return await self.runs.warmup_check(self.db, student, activity_id, data)

    @write_entry("goal:confirm")
    async def confirm_goal(self, student: int, session_id: str, data: ConfirmGoal):
        return await confirm_goal(self.db, student, session_id, data)

    @write_entry("practice:submit")
    async def submit_practice(self, student: int, data, request_id: str | None = None):
        if request_id is not None:
            outcome = await self.receipts.submit_practice(self.db, student, request_id, data)
            return {**outcome["result"], "receipt": outcome["receipt"]}
        return await PracticeService().submit_exercise(student, data, self.db)
