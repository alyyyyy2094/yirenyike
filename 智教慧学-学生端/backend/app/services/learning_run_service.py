"""确定性任务控制器 facade（2026-12-03 拆分为 learning_run 包）。

实现按职责放在 `app.services.learning_run`；本模块保留 `LearningRunService` 组合入口、
模块级 `now`/`uid`/`EFFECTS` 与过渡 `DeferredCommitSession`（新代码用
`app.core.unit_of_work`），API 无需感知内部拆分。
"""
from __future__ import annotations

from app.services.consolidation_service import ReviewService
from app.services.learning_run.attempt import LearningRunAttemptMixin
from app.services.learning_run.checkpoint import LearningRunCheckpointMixin
from app.services.learning_run.common import (DeferredCommitSession, EFFECTS, LearningRunCommonMixin, now, uid)
from app.services.learning_run.recovery import LearningRunRecoveryMixin
from app.services.learning_run.run_control import LearningRunControlMixin
from app.services.learning_run.run_create import LearningRunCreateMixin
from app.services.learning_run.run_read_enriched import LearningRunReadEnrichedMixin
from app.services.planning_client import PlanningClient

__all__ = ["LearningRunService", "DeferredCommitSession", "EFFECTS", "now", "uid", "ReviewService"]


class LearningRunService(
    LearningRunCommonMixin,
    LearningRunReadEnrichedMixin,
    LearningRunCreateMixin,
    LearningRunControlMixin,
    LearningRunCheckpointMixin,
    LearningRunAttemptMixin,
    LearningRunRecoveryMixin,
):
    def __init__(self, planner=None):
        self.planner = planner or PlanningClient()
