"""登录学生的真实持续学习任务接口；资源和结论均由服务端核验。"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.account_scope import visible
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning_run import LearningCatalog
from app.schemas.learning_run import CreateRun, ControlRun, RunBody, RunCommand, SubmitAttempt
from app.services.learning_run_service import LearningRunService

router = APIRouter()


@router.get("/catalogs")
async def catalogs(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Course.course_id, Course.course_name, LearningCatalog.revision)
        .join(LearningCatalog, LearningCatalog.course_id == Course.course_id)
        .join(KgGraph, KgGraph.id == Course.kg_id)
        .where(visible(Course, user["id"]), visible(KgGraph, user["id"]), KgGraph.status == "completed",
               Course.course_name == "数据结构", LearningCatalog.kg_id == Course.kg_id))).all()
    return [dict(course_id=r.course_id, course_name=r.course_name, catalog_version=r.revision,
                 scope="binary_tree.inorder", scope_label="独立完成二叉树中序遍历") for r in rows]


@router.get("/runs")
async def runs(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().list_runs(db, user["id"])


@router.post("/runs")
async def create_run(data: CreateRun, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().create(db, user["id"], data)


@router.get("/runs/{run_id}")
async def read_run(run_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().read(db, user["id"], run_id)


@router.post("/runs/{run_id}/commands")
async def control_run(run_id: str, data: ControlRun, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().control(db, user["id"], run_id, data)


@router.post("/activities/{activity_id}/enter")
async def enter(activity_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().enter(db, user["id"], activity_id, data)


@router.post("/activities/{activity_id}/acknowledge")
async def acknowledge(activity_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().acknowledge(db, user["id"], activity_id, data)


@router.post("/attempts/{attempt_id}/help")
async def help_attempt(attempt_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().help(db, user["id"], attempt_id, data)


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt(attempt_id: str, data: SubmitAttempt, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().submit(db, user["id"], attempt_id, data)


@router.get("/attempts/{attempt_id}/result")
async def attempt_result(attempt_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().attempt_result(db, user["id"], attempt_id)


@router.post("/attempts/{attempt_id}/recover")
async def recover_attempt(attempt_id: str, data: RunBody, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = LearningRunService()
    # 回补针对已保存的不可变尝试，不重放客户端答案，也不覆盖其他活动进度。
    await service.recover(db, user["id"], attempt_id)
    return await service.attempt_result(db, user["id"], attempt_id)
