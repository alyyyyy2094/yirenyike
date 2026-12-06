"""题目练习路由"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.recommendation import RecommendationRequest, RecommendationResponse
from app.services.recommendation_service import RecommendationService
from app.schemas.practice import (
    QuestionCreate,
    QuestionResponse,
    ExerciseRecordCreate,
    ExerciseSubmissionResponse,
    ExerciseRecordListResponse,
)
from app.schemas.course import CourseResponse
from app.schemas.learning_gateway_out import (PracticeCalibration, PracticeCoverage,
                                              PracticeDashboardQuestion, PracticeNextQuestion,
                                              PracticeQuestionCalibration, PracticeQuestionStatus,
                                              PracticeWrongGroup)
from app.schemas.learning_receipt import ReceiptKey, require_write_receipt
from app.services.practice_service import PracticeService, QAScoreUnavailableError
from app.services.learning_write_entry import LearningWriteEntry
from app.services.coverage_service import CoverageService
from app.services.course_service import CourseService

router = APIRouter()


@router.post("/recommendation/next", response_model=RecommendationResponse)
async def recommend_next_question(
    data: RecommendationRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """按登录学生学习记录推荐下一题，读操作、不返回答案、无需模型。"""
    return await RecommendationService().next_question(
        current_user["id"], data.course_id, data.exclude_question_ids, db
    )
class QuestionIngestItem(BaseModel):
    """AI 出题草稿（确认制：前端勾选后才提交本接口落库）"""
    question_description: str = Field(min_length=1, max_length=800)
    question_answer: str = Field(min_length=1, max_length=400)
    question_type: str = Field(max_length=32)
    question_options: Optional[list[str] | dict] = None
    option_misconceptions: Optional[dict] = None
    question_explanation: Optional[str] = None
    kg_node_name: Optional[str] = Field(default=None, max_length=128)
    kg_id: Optional[int] = None
    kg_node_uid: Optional[str] = Field(default=None, max_length=36)
    question_difficulty: int = 3


class QuestionIngestRequest(BaseModel):
    course_id: Optional[int] = None  # 缺省取首课程（单科平台）
    items: list[QuestionIngestItem] = Field(min_length=1, max_length=20)


class CoverageGenerateRequest(BaseModel):
    """缺口补题草稿生成（M2 双锚定：教材切片锚内容 + 同课程近题锚风格）"""
    course_id: int
    kg_node_name: str = Field(min_length=1, max_length=128)
    count: int = Field(default=3, ge=1, le=5)


@router.post("/questions/ingest")
async def ingest_questions(data: QuestionIngestRequest,
                           current_user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    """AI 出题草稿确认入库（pending_confirm 落库口，视频笔记出题/覆盖缺口补题共用）。

    服务端二次净化（题型码白名单/选项答案一致性/判断答案白名单/难度 clamp），
    不合格草稿逐题跳过在 skipped 明牌；课程缺省取首课程。
    """
    try:
        return await PracticeService().ingest_questions(db, data.items, data.course_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/coverage", response_model=PracticeCoverage)
async def coverage(course_id: int = Query(..., ge=1),
                   current_user: dict = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)):
    """题库覆盖度全景（M1 只读，docs/plans/一人一课-题库覆盖缺口分析）。

    三档口径 = "有题"：uncovered 零题 / thin 1~2 题 / covered ≥3 题——题源口径
    非掌握度口径（前端图例明牌）；章节聚合复用掌握度层级"包含"边并集口径；
    priority_gaps 零题节点按"有作答且掌握 <0.3"最痛置顶。实时查询零缓存。
    """
    return await CoverageService().coverage(current_user["id"], course_id, db)


@router.post("/questions/coverage-generate")
async def generate_coverage_questions(data: CoverageGenerateRequest,
                                      current_user: dict = Depends(get_current_user),
                                      db: AsyncSession = Depends(get_db)):
    """缺口补题草稿（M2 双锚定）：教材切片锚内容 + 同课程近题锚风格，LLM 只产草稿。

    草稿不入库——确认制走既有 /practice/questions/ingest；kg_node_name 由服务端
    强制为缺口节点（名字来自覆盖查询的图节点出口，红线 6，不信 LLM 挑名）。
    """
    try:
        return await CoverageService().generate_gap_questions(
            current_user["id"], data.course_id, data.kg_node_name, data.count, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.get("/courses", response_model=list[CourseResponse])
async def list_courses(db: AsyncSession = Depends(get_db)):
    service = CourseService()
    return await service.list_courses(db)


@router.get("/questions", response_model=list[QuestionResponse])
async def list_questions(
    course_id: Optional[int] = Query(None),
    kg_node_name: Optional[str] = Query(None),
    kg_node_uid: Optional[str] = Query(None, max_length=36),
    difficulty: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    service = PracticeService()
    return await service.list_questions(
        db, course_id, kg_node_name, difficulty, kg_node_uid,
    )


@router.get("/questions/{question_id}", response_model=QuestionResponse)
async def get_question(question_id: int, db: AsyncSession = Depends(get_db)):
    service = PracticeService()
    result = await service.get_question_by_id(question_id, db)
    if result is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    return result


@router.get("/questions/{question_id}/calibration", response_model=PracticeQuestionCalibration)
async def question_calibration(
    question_id: int,
    min_attempts: int = Query(default=3, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """单题难度校准（CTT p 值）；只读统计，不改题库难度。"""
    from app.services.question_calibration import calibrate_question
    result = await calibrate_question(db, question_id, min_attempts=min_attempts)
    if result is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    return result


@router.get("/calibration", response_model=PracticeCalibration)
async def course_calibration(
    course_id: int = Query(..., ge=1),
    min_attempts: int = Query(default=3, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """课程题目难度校准汇总；只读，不自动改题。"""
    from app.services.question_calibration import calibrate_course
    return await calibrate_course(db, course_id, min_attempts=min_attempts)


@router.post("/submit", response_model=ExerciseSubmissionResponse, response_model_exclude_unset=True)
async def submit_answer(
    data: ExerciseRecordCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request_id: ReceiptKey = None,
):
    stu_id = current_user.get("id")
    request_id = require_write_receipt(request_id)
    try:
        return await LearningWriteEntry(db).submit_practice(stu_id, data, request_id)
    except QAScoreUnavailableError as e:
        # 简答题 AI 评分不可用：明牌 503，本次提交不落库（失败=未提交），不静默落 0 分
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/exercise-records", response_model=list[ExerciseRecordListResponse])
async def get_exercise_records(
    course_id: Optional[int] = Query(None),
    wrong_only: Optional[bool] = Query(False),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前学生的做题记录。

    - 不传 course_id：获取所有记录
    - 传 course_id：获取指定学科下的记录
    - wrong_only=true：仅获取错题记录（需同时传 course_id）
    """
    stu_id = current_user.get("id")
    service = PracticeService()

    if course_id is not None and wrong_only:
        return await service.get_student_wrong_records_by_course(stu_id, course_id, db)
    elif course_id is not None:
        return await service.get_student_exercise_records_by_course(stu_id, course_id, db)
    else:
        return await service.get_student_exercise_records(stu_id, db)


@router.get("/wrong-records/grouped", response_model=dict[int, PracticeWrongGroup])
async def get_wrong_records_grouped(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前学生按学科分组的错题记录。

    返回格式：{ course_id: { course_name, records: [...] } }
    """
    stu_id = current_user.get("id")
    service = PracticeService()
    return await service.get_student_wrong_records_grouped(stu_id, db)


@router.get("/next-question", response_model=PracticeNextQuestion)
async def get_next_question(
    course_id: int = Query(..., gt=0),
    kg_node_names: Optional[str] = Query(None, description="章节下知识点集合，逗号分隔；空=不限知识点"),
    exclude_question_id: Optional[int] = Query(None, gt=0, description="排除刚做过的题"),
    exclude_question_ids: Optional[str] = Query(None, max_length=12000, description="本轮已出现题ID，逗号分隔，最多1000个"),
    source_paper_id: Optional[int] = Query(None, gt=0, description="来源试卷过滤（试卷模块随机刷）"),
    prefer_easy: bool = Query(False, description="目标学习同档内优先低难度；不改变题目范围和四档状态"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """刷题流抽题（2026-10-12 跳过沉底立项修订）：四档 未做→做错→跳过→排除已做对。

    跳过有痕（skip 接口落未判分行）后沉底——"见过但不想做"的题不再霸占最高优先池；
    exclude_question_ids 提供本轮已见排除（前端 flowRound 承载）。返回 question（null=范围内已刷完）与 stats
    四态计数（total/untouched/wrong/skipped/done_right + served_tier 命中档明牌）。
    """
    names = [n for n in (kg_node_names or "").split(",") if n.strip()]
    excluded = []
    if exclude_question_ids:
        values = exclude_question_ids.split(',')
        if len(values) > 1000 or any(len(value) > 19 or not value.isascii() or not value.isdecimal()
                or not 0 < int(value) <= 9223372036854775807 for value in values):
            raise HTTPException(status_code=422, detail="本轮排除ID须为正整数，最多1000个")
        excluded = list(dict.fromkeys(map(int, values)))
    result = await PracticeService().get_next_question(
        current_user.get("id"), course_id, db,
        kg_node_names=names or None,
        exclude_question_id=exclude_question_id,
        exclude_question_ids=excluded,
        source_paper_id=source_paper_id,
        prefer_easy=prefer_easy,
    )
    return result


@router.post("/questions/{question_id}/skip")
async def skip_question(
    question_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """刷题流跳过落痕（跳过沉底立项 M1）：未判分行记"已见未做"，抽题池据此沉底。

    跳过不算作答：不写掌握度、不入错题/复习队列（账本单一来源不变）；
    同题多次跳过追加行，抽题取最新行语义。
    """
    await PracticeService().skip_question(current_user.get("id"), question_id, db)
    return {"skipped": True, "question_id": question_id}


@router.get("/question-status", response_model=PracticeQuestionStatus)
async def get_question_status(
    course_id: int = Query(..., gt=0),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """该课程全部题目的做题三态（分类题库对错徽标数据源）：right/wrong；无键=未做"""
    status = await PracticeService().get_question_status(current_user.get("id"), course_id, db)
    return {"status": {str(k): v for k, v in status.items()}}


@router.get("/dashboard/new-question", response_model=PracticeDashboardQuestion)
async def get_dashboard_new_question(
    course_id: int = Query(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取指定学科下、不在学生做题记录中的随机一道题（仪表盘"跳转练习"用）

    返回：
    - question: 随机抽取的题目详情
    - random_index: 该题目在 id_list 中的索引
    - id_list: 该学科下所有题目的 ID 数组（全量 ID 缓存，供前端前后切换）
    """
    stu_id = current_user.get("id")
    service = PracticeService()
    question = await service.get_random_new_question(stu_id, course_id, db)
    if question is None:
        return {"question": None, "random_index": -1, "id_list": []}
    # 获取该学科下所有题目 ID 列表（全量 ID 缓存）
    id_list = await service.get_question_ids_by_course(course_id, db)
    # 找到随机题目的索引
    try:
        random_index = id_list.index(question.question_id)
    except ValueError:
        random_index = 0
    return {"question": question.model_dump(), "random_index": random_index, "id_list": id_list}


@router.get("/dashboard/record-question", response_model=PracticeDashboardQuestion)
async def get_dashboard_record_question(
    course_id: int = Query(...),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取指定学科下、学生做题记录中的随机一道题（仪表盘"做题记录"用）

    返回：
    - question: 随机抽取的题目详情
    - random_index: 该题目在 id_list 中的索引
    - id_list: 该学科做题记录中所有题目的 ID 数组（全量 ID 缓存，供前端前后切换）
    """
    stu_id = current_user.get("id")
    service = PracticeService()
    question = await service.get_random_record_question(stu_id, course_id, db)
    if question is None:
        return {"question": None, "random_index": -1, "id_list": []}
    # 获取该学科做题记录中所有题目 ID 列表（全量 ID 缓存）
    id_list = await service.get_record_question_ids_by_course(stu_id, course_id, db)
    # 找到随机题目的索引
    try:
        random_index = id_list.index(question.question_id)
    except ValueError:
        random_index = 0
    return {"question": question.model_dump(), "random_index": random_index, "id_list": id_list}
