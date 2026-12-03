"""任务读取的扩展投影：诊断、辅导与决策；独立模块避免核心 read 反向依赖。"""
from __future__ import annotations

from sqlalchemy import select

from app.models.learning_run import LearningDiagnosis, LearningTutoring
from app.services.learning_agent_budget import tutoring_usage
from app.services.learning_run.checkpoint import LearningRunCheckpointMixin
from app.services.learning_run.common import LearningRunCommonMixin
from app.services.learning_run.projections import public_decisions, public_diagnosis, public_tutoring
from app.services.learning_run.run_read import LearningRunReadMixin
from app.services.planning_client import PlanningClient


class LearningRunReadEnrichedMixin(LearningRunReadMixin):
    async def read(self, db, student, run_id):
        result = await super().read(db, student, run_id)
        run = await self._run(db, student, run_id)
        activities = await self._activities(db, run)
        tutorings = (await db.execute(select(LearningTutoring).where(
            LearningTutoring.stu_id == student, LearningTutoring.run_id == run.id,
        ).order_by(LearningTutoring.started_at).execution_options(populate_existing=True))).scalars().all()
        diagnoses = (await db.execute(select(LearningDiagnosis).where(
            LearningDiagnosis.stu_id == student, LearningDiagnosis.run_id == run.id,
        ).order_by(LearningDiagnosis.started_at).execution_options(populate_existing=True))).scalars().all()
        decisions = await public_decisions(db, run)
        result.update(
            decisions=decisions,
            diagnoses=[public_diagnosis(row) for row in diagnoses],
            tutorings=[public_tutoring(row) for row in tutorings],
            tutoring_budget=tutoring_usage(run, tutorings, activities, result["agent_budget"]),
        )
        return result


class LearningRunReader(LearningRunCommonMixin, LearningRunCheckpointMixin, LearningRunReadEnrichedMixin):
    """只读组合入口：供诊断/辅导/决策服务复用，避免它们反向导入 facade。"""

    def __init__(self, planner=None):
        self.planner = planner or PlanningClient()
