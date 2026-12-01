"""规范化写入口 facade：直接 REST 与 P5 正式命令共用同一策略和原服务。

它不复制判分、账本或状态机，只负责：
- 统一检查 `policy.py` 中的正式写策略；
- 把任务/练习写操作路由到原服务；
- 让 P5 正式命令和直接 REST 调用同一方法，避免两套判断漂移。
"""
from __future__ import annotations

from fastapi import HTTPException

from app.schemas.learning_goal import ConfirmGoal
from app.schemas.learning_run import (
    ControlRun, CreateRun, RunCommand, SubmitAttempt, WarmupCheck,
)
from app.services.learning_confirmed_goal import confirm_goal
from app.services.learning_receipt_service import LearningReceiptService
from app.services.learning_run_service import LearningRunService
from app.services.practice_service import PracticeService
from app.services.teaching_runtime.policy import policy_for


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

    async def create_run(self, student: int, data: CreateRun):
        self._check("run:create")
        return await self.runs.create(self.db, student, data)

    async def control_run(self, student: int, run_id: str, data: ControlRun):
        self._check("run:control")
        return await self.runs.control(self.db, student, run_id, data)

    async def enter_activity(self, student: int, activity_id: str, data: RunCommand):
        self._check("run:enter")
        return await self.runs.enter(self.db, student, activity_id, data)

    async def acknowledge_activity(self, student: int, activity_id: str, data: RunCommand):
        self._check("run:acknowledge")
        return await self.runs.acknowledge(self.db, student, activity_id, data)

    async def submit_attempt(self, student: int, attempt_id: str, data: SubmitAttempt):
        self._check("run:submit")
        return await self.runs.submit(self.db, student, attempt_id, data)

    async def help_attempt(self, student: int, attempt_id: str, data: RunCommand):
        self._check("run:help")
        return await self.runs.help(self.db, student, attempt_id, data)

    async def replace_attempt(self, student: int, attempt_id: str, data: RunCommand):
        self._check("run:replace")
        return await self.runs.replace_assisted_check(self.db, student, attempt_id, data)

    async def retry_practice(self, student: int, attempt_id: str, data: RunCommand):
        self._check("run:retry_practice")
        return await self.runs.retry_practice(self.db, student, attempt_id, data)

    async def warmup_check(self, student: int, activity_id: str, data: WarmupCheck):
        self._check("run:warmup_check")
        return await self.runs.warmup_check(self.db, student, activity_id, data)

    async def confirm_goal(self, student: int, session_id: str, data: ConfirmGoal):
        self._check("goal:confirm")
        return await confirm_goal(self.db, student, session_id, data)

    async def submit_practice(self, student: int, data, request_id: str | None = None):
        self._check("practice:submit")
        if request_id is not None:
            outcome = await self.receipts.submit_practice(self.db, student, request_id, data)
            return {**outcome["result"], "receipt": outcome["receipt"]}
        return await PracticeService().submit_exercise(student, data, self.db)
