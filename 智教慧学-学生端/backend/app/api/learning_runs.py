"""登录学生的真实持续学习任务接口；资源和结论均由服务端核验。"""
import re

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.account_scope import visible
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning_run import LearningGoalContract, LearningTopic
from app.schemas.learning_run import (CreateRun, ControlRun, RunBody, RunCommand, SubmitAttempt, WarmupCheck,
                                     ResolveGoal, ResolveRunSource)
from app.schemas.learning_run_out import LearningAttemptResult, LearningRunDiagnosis, LearningRunRead
from app.schemas.learning_review_out import ActivityReviewRead, AttemptExplanationRead, CoachingTurnList
from app.schemas.learning_entry_out import (GoalResolutionRead, LearningCatalogRead, LearningCatalogReadiness,
                                             LearningGoalContractRead, LearningSourceDraft, SectionDirectoryRead)
from app.schemas.learning_goal import (ConfirmedGoalRoute, ConfirmGoal, GoalSession, GoalUnderstanding,
                                        MessageGoalSession, StartGoalSession, UnderstandGoal)
from app.schemas.learning_agent_contracts import GoalRoute
from app.schemas.learning_target import ResolveTarget, TargetResolution
from app.schemas.learning_chapter import ChapterSummaryRequest, CourseRouteRequest
from app.schemas.learning_section import (AskSectionRequest, DiagnoseSectionRequest, SectionTutoringHistory,
                                          TutorSectionRequest)
from app.schemas.learning_adjustment import AdjustmentCommand
from app.schemas.learning_tutoring import RequestTutoring
from app.schemas.learning_diagnosis import SubmitSkillChecks
from app.schemas.learning_drawing import ResolveDrawing, ResolveDrawingResult
from app.services.learning_tutoring_service import LearningTutoringService
from app.services.learning_topics import TOPICS, topic, resolve_goal
from app.services.learning_catalog import verify_catalog
from app.services.learning_run_service import LearningRunService
from app.services.learning_write_entry import LearningWriteEntry

from app.services.learning_receipt_coaching import CoachingMessage, ReceiptCoaching
from app.services.learning_tool_access import require_answer_tool_access

router = APIRouter()


@router.get("/runs/{run_id}/workspace-coaching", response_model=CoachingTurnList,
            response_model_exclude_unset=True)
async def read_workspace_coaching(run_id: str, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    return await ReceiptCoaching().read(db, user["id"], run_id)


@router.post("/attempts/{attempt_id}/workspace-coaching")
async def reply_workspace_coaching(attempt_id: str, data: CoachingMessage,
                                   user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    return await ReceiptCoaching().reply(db, user["id"], attempt_id, data)


@router.get('/sources/stuck-points/{source_id}', response_model=LearningSourceDraft,
            response_model_exclude_unset=True)
async def stuck_source(source_id: int = Path(gt=0), user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_run_source import prepare
    result, _ = await prepare(db, user['id'], source_id)
    return result


@router.get('/sources/skill-tree', response_model=LearningSourceDraft, response_model_exclude_unset=True)
async def skill_source(course_id: int = Query(gt=0, lt=2**63), graph_id: int = Query(gt=0, lt=2**63),
                       target_uid: str = Query(min_length=1, max_length=160), node_uid: str = Query(min_length=1, max_length=160),
                       user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_skill_source import prepare
    result, _ = await prepare(db, user['id'], course_id, graph_id, target_uid, node_uid)
    return result


@router.get('/sources/review-items/{item_id}', response_model=LearningSourceDraft,
            response_model_exclude_unset=True)
async def review_source(item_id: int = Path(gt=0), user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_personal_source import review_prepare
    result, _ = await review_prepare(db, user['id'], item_id)
    return result


@router.post('/runs/{run_id}/source/resolve')
async def resolve_source(run_id: str, data: ResolveRunSource, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_run_source import resolve_source as resolve
    return await resolve(db, user['id'], run_id, data)


@router.get("/sources/operation-records/{record_id}", response_model=LearningSourceDraft,
            response_model_exclude_unset=True)
async def operation_source(record_id: int = Path(gt=0, lt=2**63),
                           user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.learning_personal_source import operation_prepare
    result, _ = await operation_prepare(db, user["id"], record_id)
    return result


@router.post('/diagnoses/{diagnosis_id}/checks')
async def submit_checks(diagnosis_id: str, data: SubmitSkillChecks, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_diagnosis_service import LearningDiagnosisService
    return await LearningDiagnosisService().check(db,user['id'],diagnosis_id,data)


@router.post('/activities/{activity_id}/tutor')
async def tutor_activity(activity_id: str, data: RequestTutoring, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    return await LearningTutoringService().request(db,user['id'],activity_id,'activity',data)


@router.post('/attempts/{attempt_id}/tutor')
async def tutor_attempt(attempt_id: str, data: RequestTutoring, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    return await LearningTutoringService().request(db,user['id'],attempt_id,'attempt',data)


@router.post('/examples/resolve', response_model=ResolveDrawingResult)
async def resolve_drawing(data: ResolveDrawing, user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from app.services.learning_drawing_service import LearningDrawingService
    await require_answer_tool_access(db, user["id"])
    result = await LearningDrawingService().resolve(db, user["id"], data)
    await require_answer_tool_access(db, user["id"])
    return result


@router.get('/attempts/{attempt_id}/diagnosis', response_model=list[LearningRunDiagnosis])
async def read_diagnosis(attempt_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.learning_diagnosis_service import LearningDiagnosisService
    return await LearningDiagnosisService().read(db, user['id'], attempt_id)


@router.post('/attempts/{attempt_id}/diagnose')
async def request_diagnosis(attempt_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.learning_diagnosis_service import LearningDiagnosisService
    return await LearningDiagnosisService().request(db, user['id'], attempt_id, data)


@router.get("/catalogs", response_model=list[LearningCatalogRead])
async def catalogs(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Course.course_id, Course.course_name, LearningTopic.revision, LearningTopic.scope)
        .join(LearningTopic, LearningTopic.course_id == Course.course_id)
        .join(KgGraph, KgGraph.id == Course.kg_id)
        .where(visible(Course, user["id"]), visible(KgGraph, user["id"]), KgGraph.status == "completed",
               Course.course_name == "数据结构", LearningTopic.kg_id == Course.kg_id))).all()
    return [dict(course_id=r.course_id, course_name=r.course_name, catalog_version=r.revision,
                 scope=r.scope, scope_label=topic(r.scope)["label"], completion_policy=topic(r.scope)["policy"]) for r in rows if r.scope in TOPICS]


@router.get("/catalogs/{course_id}/readiness", response_model=LearningCatalogReadiness)
async def catalog_readiness(course_id: int = Path(gt=0, lt=2**63),
                            scope: str = Query(min_length=1, max_length=80),
                            user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.models.learning_run import LearningExposure
    from app.services.learning_topics import variant
    policy = topic(scope)["policy"]
    service = LearningRunService()
    await service._course(db, user["id"], course_id)
    catalog = await verify_catalog(db, course_id, scope)
    try:
        resources = await service._resources(db, course_id, scope)
    except HTTPException as error:
        if error.status_code != 409:
            raise
        return dict(course_id=course_id, kg_id=catalog.kg_id, node_uid=catalog.node_uid, scope=scope,
                    catalog_version=catalog.revision, ready=False, gaps=[error.detail], counts=None)
    seen = set((await db.scalars(select(LearningExposure.resource_id).where(
        LearningExposure.stu_id == user["id"], LearningExposure.resource_id.in_([row.id for row in resources])
    ))).all())
    from app.services.learning_inorder_recall import exposed_review_resources
    seen.update(await exposed_review_resources(db, user["id"], course_id))
    counts = {mode: sum(mode in row.modes for row in resources) for mode in ("learn", "practice", "independent_check")}
    counts["unseen_distinct_checks"] = len({variant(row) for row in resources if
        "independent_check" in row.modes and row.id not in seen and variant(row)})
    gaps = [f"缺少审核活动资源：{mode}" for mode in policy["prefix_modes"] if counts[mode] == 0]
    if counts["unseen_distinct_checks"] < policy["required_distinct_new_variants"]:
        gaps.append("未曝光且变式不同的独立验证题不足")
    return dict(course_id=course_id, kg_id=catalog.kg_id, node_uid=catalog.node_uid, scope=scope,
                catalog_version=catalog.revision, ready=not gaps, gaps=gaps, counts=counts)


@router.post("/goals/resolve", response_model=GoalResolutionRead)
async def resolve(data: ResolveGoal, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await LearningRunService()._course(db, user["id"], data.course_id)
    available = []
    for row in await catalogs(user, db):
        if row["course_id"] == data.course_id:
            await verify_catalog(db, row["course_id"], row["scope"])
            available.append(row)
    # 有限目录匹配只读、不调用模型，不需要模型幂等预留或扩大预算。
    return resolve_goal(data.goal, available)


@router.post("/goals/understand", response_model=GoalUnderstanding)
async def understand_goal(data: UnderstandGoal, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """自由目标理解：越权守卫、清单/摘要两段 Agent 调用与程序化 constraints 兜底。"""
    from app.services.learning_goal_service import LearningGoalService
    return await LearningGoalService().understand(db, user["id"], data)


@router.post("/goals/sessions")
async def start_goal_session(data: StartGoalSession, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """开始目标澄清会话；首轮立即执行目标理解并持久化。"""
    from app.services.learning_goal_service import LearningGoalService
    return await LearningGoalService().start_session(db, user["id"], data)


@router.post("/goals/sessions/{session_id}/messages")
async def message_goal_session(session_id: str, data: MessageGoalSession,
                               user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """继续目标澄清；只接受本人 clarify 会话的补充说明。"""
    from app.services.learning_goal_service import LearningGoalService
    return await LearningGoalService().message(db, user["id"], session_id, data)


@router.get("/goals/sessions/{session_id}", response_model=GoalSession)
async def read_goal_session(session_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """只读读取本人目标会话、问答轮次与剩余轮次；不调用模型。"""
    from app.services.learning_goal_service import LearningGoalService
    return await LearningGoalService().read_session(db, user["id"], session_id)


@router.post("/goals/sessions/{session_id}/confirmation")
async def confirm_goal_session(session_id: str, data: ConfirmGoal, user=Depends(get_current_user),
                               db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).confirm_goal(user["id"], session_id, data)


@router.get("/goals/sessions/{session_id}/route", response_model=ConfirmedGoalRoute)
async def confirmed_goal_route(session_id: str, version: int = Query(ge=1),
                               user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.learning_confirmed_goal import route_for_version
    return await route_for_version(db, user["id"], session_id, version)


@router.get("/goals/contracts/current", response_model=LearningGoalContractRead)
async def current_goal_contract(course_id: int = Query(gt=0, lt=2**63),
                                user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """读取本人该课程最近一份已确认目标合同；只读，不创建任务。"""
    from app.services.learning_goal_contract_service import LearningGoalContractService
    row = (await db.execute(select(LearningGoalContract).where(
        LearningGoalContract.stu_id == user["id"],
        LearningGoalContract.course_id == course_id,
    ).order_by(LearningGoalContract.created_at.desc(), LearningGoalContract.id.desc()).limit(1))).scalars().first()
    if row is None:
        raise HTTPException(404, "当前课程还没有已确认的目标合同")
    return LearningGoalContractService.public(row)


@router.get("/goals/contracts/{goal_id}", response_model=LearningGoalContractRead)
async def read_goal_contract(goal_id: str, version: int = Query(ge=1),
                             user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """读取本人已确认目标的合同、锚点和路线；只读，不创建任务。"""
    from app.services.learning_goal_contract_service import LearningGoalContractService
    row = (await db.execute(select(LearningGoalContract).where(
        LearningGoalContract.stu_id == user["id"],
        LearningGoalContract.goal_id == goal_id,
        LearningGoalContract.version == version,
    ))).scalars().first()
    if row is None:
        raise HTTPException(404, "目标合同不存在或不可访问")
    return LearningGoalContractService.public(row)


@router.post("/goals/contracts/{goal_id}/route-proposal", response_model=GoalRoute)
async def propose_goal_route(goal_id: str, version: int = Query(ge=1),
                             user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """按本人弱点和合同锚点生成只读路线草案；不创建任务。"""
    from app.services.learning_route_planner import LearningRoutePlannerService
    try:
        return await LearningRoutePlannerService().propose_for_contract(
            db, user["id"], goal_id, version,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None


@router.post("/targets/resolve", response_model=TargetResolution)
async def resolve_target(data: ResolveTarget, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """通用目标只读解析：图稳定 UID、小节、审核能力与资源就绪；不建任务。"""
    from app.services.learning_target_service import LearningTargetService
    return await LearningTargetService().resolve(db, user["id"], data)


@router.post("/chapters/summary")
async def chapter_summary(data: ChapterSummaryRequest, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """章节级只读汇总：小节就绪、本人掌握度/错题/卡点/复习项/任务状态；不建任务。"""
    from app.services.learning_chapter_service import LearningChapterService
    return await LearningChapterService().summary(db, user["id"], data)


@router.post("/courses/route")
async def course_route(data: CourseRouteRequest, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """整门课只读路线：8 章聚合、本人证据摘要与全局下一步；每步仍是单节任务。"""
    from app.services.learning_chapter_service import LearningChapterService
    return await LearningChapterService().course_route(db, user["id"], data)


@router.get("/sections/directory", response_model=SectionDirectoryRead)
async def read_section_directory(course_id: int = Query(gt=0, lt=2**63),
                                 user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """当前课程可讲解小节目录；只读，供 AgentArts 高代码动态解析 47 节。"""
    from app.services.learning_workspace_sections import course_index, section_directory
    index = await course_index(db, course_id)
    rows = []
    for item in section_directory(index):
        name = str(item.get("name") or "")
        match = re.match(r"^(\d+(?:\.\d+)+)\s*(.*)$", name)
        rows.append({
            "code": match.group(1) if match else "",
            "title": match.group(2).strip() if match else name,
            "name": name,
            "uid": str(item.get("uid") or ""),
        })
    return {"course_id": course_id, "sections": rows}


@router.post("/sections/diagnose")
async def diagnose_section(data: DiagnoseSectionRequest, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """小节级只读诊断：本人错题/卡点/错题共性/前置能力与可见来源；零模型。"""
    from app.services.learning_section_service import LearningSectionService
    return await LearningSectionService().diagnose(db, user["id"], data)


@router.post("/sections/ask")
async def ask_section(data: AskSectionRequest, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """章节级自由问答：硬过滤当前小节来源，独立预算与幂等请求。"""
    await require_answer_tool_access(db, user["id"])
    from app.services.learning_section_ask_service import LearningSectionAskService
    return await LearningSectionAskService().ask(db, user["id"], data)


@router.post("/sections/tutor")
async def tutor_section(data: TutorSectionRequest, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """小节完整辅导：多轮、证据约束、来源硬过滤与独立预算。"""
    await require_answer_tool_access(db, user["id"])
    from app.services.learning_section_ask_service import LearningSectionAskService
    return await LearningSectionAskService().tutor(db, user["id"], data)


@router.get("/sections/tutor", response_model=SectionTutoringHistory)
async def read_section_tutoring(course_id: int = Query(gt=0, lt=2**63),
                                section_uid: str = Query(min_length=1, max_length=160),
                                user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """读取本人该小节最近一条完整辅导线程；只读、零模型、不占额度。"""
    from app.services.learning_section_ask_service import LearningSectionAskService
    return await LearningSectionAskService().history(db, user["id"], course_id, section_uid)


@router.get("/runs", response_model=list[LearningRunRead], response_model_exclude_unset=True)
async def runs(summary: bool = Query(False), limit: int = Query(20, ge=1, le=100),
               offset: int = Query(0, ge=0), resumable: bool = Query(False),
               user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().list_runs(
        db, user["id"], summary=summary or resumable, limit=limit, offset=offset, resumable=resumable,
    )


@router.post("/runs")
async def create_run(data: CreateRun, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).create_run(user["id"], data)


@router.get("/runs/{run_id}", response_model=LearningRunRead, response_model_exclude_unset=True)
async def read_run(run_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().read(db, user["id"], run_id)


@router.delete("/runs/{run_id}")
async def delete_run(run_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().delete_run(db, user["id"], run_id)


@router.post("/runs/{run_id}/commands")
async def control_run(run_id: str, data: ControlRun, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).control_run(user["id"], run_id, data)


@router.post("/activities/{activity_id}/enter")
async def enter(activity_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).enter_activity(user["id"], activity_id, data)


@router.get("/activities/{activity_id}/review", response_model=ActivityReviewRead,
            response_model_exclude_unset=True)
async def review_activity(activity_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().review_activity(db, user["id"], activity_id)


@router.post("/activities/{activity_id}/acknowledge")
async def acknowledge(activity_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).acknowledge_activity(user["id"], activity_id, data)


@router.post("/attempts/{attempt_id}/help")
async def help_attempt(attempt_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).help_attempt(user["id"], attempt_id, data)


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt(attempt_id: str, data: SubmitAttempt, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).submit_attempt(user["id"], attempt_id, data)


@router.get("/attempts/{attempt_id}/result", response_model=LearningAttemptResult, response_model_exclude_unset=True)
async def attempt_result(attempt_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningRunService().attempt_result(db, user["id"], attempt_id)


@router.post("/attempts/{attempt_id}/replace")
async def replace_assisted_check(attempt_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).replace_attempt(user["id"], attempt_id, data)


@router.post("/attempts/{attempt_id}/retry-practice")
async def retry_practice(attempt_id: str, data: RunCommand, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).retry_practice(user["id"], attempt_id, data)


@router.post("/activities/{activity_id}/warmup-check")
async def warmup_check(activity_id: str, data: WarmupCheck, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await LearningWriteEntry(db).warmup_check(user["id"], activity_id, data)


@router.post("/attempts/{attempt_id}/explain", response_model=AttemptExplanationRead)
async def explain_attempt(attempt_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """通用任务的规则讲解：只对已提交作答返回受控资源说明，不调用模型。"""
    return await LearningRunService().explain_general(db, user["id"], attempt_id)


@router.post("/attempts/{attempt_id}/recover")
async def recover_attempt(attempt_id: str, data: RunBody, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = LearningRunService()
    # 回补针对已保存的不可变尝试，不重放客户端答案，也不覆盖其他活动进度。
    await service.recover(db, user["id"], attempt_id)
    return await service.attempt_result(db, user["id"], attempt_id)


@router.post('/runs/{run_id}/adjustments/{decision_id}/{action}')
async def adjustment(run_id: str, decision_id: str, action: str, data: AdjustmentCommand,
                     user=Depends(get_current_user), db: AsyncSession=Depends(get_db)):
    from fastapi import HTTPException
    from app.services.learning_agent_decision_service import LearningAgentDecisionService
    if action not in ('confirm', 'dismiss'):
        raise HTTPException(404, '调整操作不存在')
    return await LearningAgentDecisionService().adjust(db, user['id'], run_id, decision_id, data, action)
