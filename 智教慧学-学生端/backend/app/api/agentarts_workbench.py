"""AgentArts 高代码运行时的正式任务内部桥。

只允许服务令牌 + 指定演示学生调用；正式写入复用 `LearningWriteEntry`，
不复制判分、掌握度、SM-2 或任务状态机。highcode 不直接连接业务数据库。

2026-12-12 起桥面覆盖完整正式任务生命周期：创建、读取、确认/暂停/恢复/结束、
进入活动、完成阅读、热身核对、提交作答、请求提示、辅导、诊断、补练与删除。
返回值只投影任务、活动、回执和受控反馈；不返回数据库连接、JWT 密钥或模型密钥。
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.core.deps import verify_service_token
from app.core.database import get_db
from app.schemas.learning_run import ControlRun, CreateRun, RunCommand, SubmitAttempt, WarmupCheck
from app.schemas.learning_tutoring import RequestTutoring
from app.services.learning_diagnosis_service import LearningDiagnosisService
from app.services.learning_run_service import LearningRunService
from app.services.learning_tutoring_service import LearningTutoringService
from app.services.learning_write_entry import LearningWriteEntry

router = APIRouter(dependencies=[Depends(verify_service_token)])

_CURRENT_STATUSES = ("active", "paused", "awaiting_confirmation")


# --------------------------------------------------------------------------- 响应契约


class AgentArtsAttemptOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    status: str
    correct: bool | None = None
    assisted: bool = False
    answer_saved: bool = False


class AgentArtsActivityOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    position: int = 0
    mode: str
    status: str
    title: str
    attempt: AgentArtsAttemptOut | None = None


class AgentArtsProposalActivityOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: str
    title: str


class AgentArtsProposalOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    decision_id: str
    goal_summary: str
    activities: list[AgentArtsProposalActivityOut] = Field(default_factory=list)


class AgentArtsRunOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    course_id: int
    goal: str
    scope: str
    minutes: int
    version: int
    status: str
    phase: str
    current_activity_id: str | None = None
    section_uid: str | None = None
    proposal: AgentArtsProposalOut | None = None
    activities: list[AgentArtsActivityOut] = Field(default_factory=list)
    completion_required: int = 0
    completion_passed: int = 0
    completion_mode: str = ""
    can_resume_verification: bool = False


class AgentArtsCatalogOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    course_id: int
    course_name: str
    catalog_version: int
    scope: str
    scope_label: str


class AgentArtsContentOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = ""
    mode: str = ""
    question_description: str = ""
    question_options: Any = None
    answer_fields: list[str] | None = None
    field_input: str | None = None
    body: str = ""
    reading_title: str = ""
    reading_intro: str = ""
    reading_steps: list[str] = Field(default_factory=list)
    prediction_question: str = ""
    external_exercise_form: str = ""
    notice: str = ""


class AgentArtsReceiptOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    status: str
    correct: bool | None = None
    assisted: bool = False
    answer_saved: bool = False


class AgentArtsDiagnosisOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: str = ""
    focus: str = ""
    summary: str = ""
    explanation: str = ""
    next_action: str = ""
    suggestion: str = ""
    study_point_title: str = ""


class AgentArtsTutoringOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = ""
    status: str = ""
    answer: str = ""
    focus: str = ""
    check_question: str = ""
    citations: list[str] = Field(default_factory=list)
    remaining: int | None = None


class AgentArtsMutationOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run: AgentArtsRunOut
    content: AgentArtsContentOut | None = None
    receipt: AgentArtsReceiptOut | None = None
    explanation: str = ""
    diagnosis: AgentArtsDiagnosisOut | None = None
    tutoring: AgentArtsTutoringOut | None = None
    notice: str = ""
    hint: str = ""
    warmup: dict[str, Any] | None = None
    can_retry_practice: bool = False


class AgentArtsAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: str = Field(min_length=1, max_length=2000)


class AgentArtsTutorIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question: str = Field(min_length=1, max_length=1000)
    request_kind: Literal["hint", "explanation"] = "explanation"
    related_sources: bool = True


class AgentArtsWarmupIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: str = Field(min_length=1, max_length=200)


class AgentArtsChecksIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    run_id: str = Field(min_length=1, max_length=80)
    answers: dict[str, Literal["A", "B", "C", "D"]] = Field(min_length=2, max_length=3)


class AgentArtsDeleteOut(BaseModel):
    deleted: bool
    run_id: str


# --------------------------------------------------------------------------- 投影


def _clean(value: object, limit: int = 400) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _project_attempt(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    return {
        "id": str(raw["id"]),
        "status": str(raw.get("status") or ""),
        "correct": raw.get("correct") if isinstance(raw.get("correct"), bool) else None,
        "assisted": bool(raw.get("assisted")),
        "answer_saved": bool(raw.get("answer_saved")),
    }


def _project_activity(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": raw["id"],
        "position": int(raw.get("position") or 0),
        "mode": str(raw.get("mode") or ""),
        "status": str(raw.get("status") or ""),
        "title": str(raw.get("title") or ""),
        "attempt": _project_attempt(raw.get("attempt")),
    }


def _project_run(value: dict[str, Any]) -> dict[str, Any]:
    """只返回任务身份、进度、步骤和本人回执；不返回题目答案或分析正文。"""
    proposal = value.get("proposal")
    projected_proposal = None
    if isinstance(proposal, dict) and proposal.get("decision_id"):
        projected_proposal = {
            "decision_id": str(proposal["decision_id"]),
            "goal_summary": _clean(proposal.get("goal_summary"), 400),
            "activities": [
                {"mode": str(item.get("mode") or ""), "title": _clean(item.get("title"), 200)}
                for item in proposal.get("activities") or []
                if isinstance(item, dict)
            ][:8],
        }
    policy = value.get("completion_policy") or {}
    required = int(policy.get("required_distinct_new_variants")
                   or policy.get("required_distinct_new_trees") or 0)
    return {
        "id": value["id"],
        "course_id": int(value["course_id"]),
        "goal": str(value.get("goal") or ""),
        "scope": str(value.get("scope") or ""),
        "minutes": int(value.get("minutes") or 20),
        "version": int(value.get("version") or 1),
        "status": str(value.get("status") or ""),
        "phase": str(value.get("phase") or ""),
        "current_activity_id": value.get("current_activity_id"),
        "section_uid": value.get("section_uid"),
        "proposal": projected_proposal,
        "activities": [
            _project_activity(item) for item in value.get("activities") or []
            if isinstance(item, dict) and item.get("id")
        ],
        "completion_required": required,
        "completion_passed": int(value.get("independent_passed") or 0),
        "completion_mode": str(policy.get("completion_mode") or ""),
        "can_resume_verification": bool(value.get("can_resume_verification")),
    }


def _project_content(value: object, activity: dict[str, Any] | None, notice: str = "") -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    guide = value.get("reading_guide") or {}
    if not isinstance(guide, dict):
        guide = {}
    prediction = guide.get("prediction") or {}
    external = value.get("external_exercise") or {}
    return {
        "title": str((activity or {}).get("title") or ""),
        "mode": str((activity or {}).get("mode") or ""),
        "question_description": _clean(value.get("question_description"), 4000),
        "question_options": value.get("question_options"),
        "answer_fields": value.get("answer_fields"),
        "field_input": value.get("field_input"),
        "body": _clean(value.get("body"), 4000),
        "reading_title": _clean(guide.get("title"), 200),
        "reading_intro": _clean(guide.get("intro"), 1200),
        "reading_steps": [
            _clean(item.get("body"), 500) for item in guide.get("steps") or []
            if isinstance(item, dict)
        ][:10],
        "prediction_question": _clean(prediction.get("question"), 500),
        "external_exercise_form": str(external.get("form") or "") if isinstance(external, dict) else "",
        "notice": _clean(notice, 400),
    }


def _project_receipt(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict) or not value.get("id"):
        return None
    return {
        "id": str(value["id"]),
        "status": str(value.get("status") or ""),
        "correct": value.get("correct") if isinstance(value.get("correct"), bool) else None,
        "assisted": bool(value.get("assisted")),
        "answer_saved": bool(value.get("answer_saved")),
    }


def _project_diagnosis(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    nested = value.get("result") if isinstance(value.get("result"), dict) else value
    study_point = nested.get("study_point") or value.get("study_point") or {}
    assessment = nested.get("assessment")
    summary = (nested.get("summary") or value.get("summary")
               or (assessment.get("summary") if isinstance(assessment, dict) else ""))
    return {
        "status": str(value.get("status") or nested.get("status") or ""),
        "focus": str(nested.get("focus") or value.get("focus") or ""),
        "summary": _clean(summary, 800),
        "explanation": _clean(nested.get("explanation") or value.get("explanation"), 1200),
        "next_action": str(nested.get("next_action") or value.get("next_action") or ""),
        "suggestion": _clean(nested.get("suggestion") or value.get("suggestion"), 600),
        "study_point_title": _clean(study_point.get("title") if isinstance(study_point, dict) else "", 200),
    }


def _project_tutoring(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    result = value.get("result") if isinstance(value.get("result"), dict) else {}
    citations = []
    for item in (result.get("citations") or [])[:5]:
        if isinstance(item, dict) and item.get("title"):
            citations.append(_clean(item["title"], 120))
    return {
        "id": str(value.get("id") or ""),
        "status": str(value.get("status") or ""),
        "answer": _clean(result.get("text"), 2000),
        "focus": _clean(result.get("focus"), 400),
        "check_question": _clean(result.get("check_question"), 600),
        "citations": citations,
        "remaining": value.get("remaining") if isinstance(value.get("remaining"), int) else None,
    }


def _latest_tutoring(run: dict[str, Any]) -> dict[str, Any] | None:
    rows = run.get("tutorings")
    if not isinstance(rows, list) or not rows:
        return None
    return _project_tutoring(rows[-1])


def _latest_diagnosis(run: dict[str, Any]) -> dict[str, Any] | None:
    rows = run.get("diagnoses")
    if not isinstance(rows, list) or not rows:
        return None
    return _project_diagnosis(rows[-1])


def _activity_for(run: dict[str, Any], activity_id: str | None = None) -> dict[str, Any] | None:
    target = activity_id or run.get("current_activity_id")
    for item in run.get("activities") or []:
        if isinstance(item, dict) and item.get("id") == target:
            return item
    return None


def _mutation(
    run: dict[str, Any],
    *,
    content: object = None,
    activity: dict[str, Any] | None = None,
    receipt: object = None,
    explanation: object = "",
    diagnosis: object = None,
    tutoring: object = None,
    notice: object = "",
    hint: object = "",
    warmup: object = None,
    can_retry_practice: bool = False,
) -> dict[str, Any]:
    return {
        "run": _project_run(run),
        "content": _project_content(content, activity, str(notice or "")),
        "receipt": _project_receipt(receipt),
        "explanation": _clean(explanation, 4000),
        "diagnosis": _project_diagnosis(diagnosis),
        "tutoring": _project_tutoring(tutoring),
        "notice": _clean(notice, 600),
        "hint": _clean(hint, 1200),
        "warmup": warmup if isinstance(warmup, dict) else None,
        "can_retry_practice": bool(can_retry_practice),
    }


# --------------------------------------------------------------------------- 身份


async def _demo_student(x_student_id: str = Header(default="")) -> int:
    if not settings.AGENTARTS_WORKBENCH_ENABLED:
        raise HTTPException(404, "AgentArts 正式任务桥未开启。")
    if settings.AGENTARTS_DEMO_STUDENT_ID <= 0:
        raise HTTPException(503, "AgentArts 正式任务桥未配置演示学生。")
    try:
        student = int(x_student_id)
    except (TypeError, ValueError):
        raise HTTPException(401, "缺少有效的学生身份。") from None
    if student != settings.AGENTARTS_DEMO_STUDENT_ID:
        raise HTTPException(403, "该学生不在 AgentArts 演示白名单内。")
    return student


# --------------------------------------------------------------------------- 任务


async def _read_run(db, student: int, run_id: str) -> dict[str, Any]:
    return await LearningRunService().read(db, student, run_id)


async def _current_run(db, student: int) -> dict[str, Any]:
    rows = await LearningRunService().list_runs(
        db, student, summary=True, limit=5, offset=0, resumable=True,
    )
    for row in rows:
        if row.get("status") in _CURRENT_STATUSES:
            return await _read_run(db, student, str(row["id"]))
    raise HTTPException(404, "当前没有进行中的正式学习任务。")


async def _require_activity(run: dict[str, Any]) -> dict[str, Any]:
    activity = _activity_for(run)
    if activity is None:
        raise HTTPException(409, "当前任务没有可进入的学习活动。")
    return activity


async def _require_attempt(run: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    activity = await _require_activity(run)
    attempt = activity.get("attempt") if isinstance(activity.get("attempt"), dict) else None
    if not attempt or not attempt.get("id"):
        raise HTTPException(409, "请先进入当前活动并创建作答。")
    return activity, attempt


def _latest_submitted_attempt(run: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """诊断刚提交的作答时，任务可能已推进到下一活动；回退到最近一条已保存回执。"""
    for item in reversed(run.get("activities") or []):
        if not isinstance(item, dict):
            continue
        attempt = item.get("attempt") if isinstance(item.get("attempt"), dict) else None
        if attempt and attempt.get("id") and attempt.get("answer_saved"):
            return item, attempt
    return None


@router.get("/catalogs", response_model=list[AgentArtsCatalogOut])
async def catalogs(student: int = Depends(_demo_student), db=Depends(get_db)):
    from app.api.learning_runs import catalogs as read_catalogs
    return await read_catalogs(user={"id": student}, db=db)


@router.get("/runs", response_model=list[AgentArtsRunOut])
async def list_learning_runs(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    resumable: bool = Query(default=False),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    rows = await LearningRunService().list_runs(
        db, student, summary=True, limit=limit, offset=offset, resumable=resumable,
    )
    return [_project_run(row) for row in rows]


@router.get("/current", response_model=AgentArtsRunOut)
async def read_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    return _project_run(await _current_run(db, student))


@router.get("/runs/{run_id}", response_model=AgentArtsRunOut)
async def read_learning_run(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    return _project_run(await _read_run(db, student, run_id))


@router.post("/runs", response_model=AgentArtsRunOut)
async def create_learning_run(
    data: CreateRun,
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    result = await LearningWriteEntry(db).create_run(student, data)
    return _project_run(result)


@router.delete("/runs/{run_id}", response_model=AgentArtsDeleteOut)
async def delete_learning_run(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    return await LearningRunService().delete_run(db, student, run_id)


@router.post("/runs/{run_id}/commands", response_model=AgentArtsMutationOut)
async def control_learning_run(
    data: ControlRun,
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    if data.action == "confirm" and not data.decision_id:
        run = await _read_run(db, student, run_id)
        proposal = run.get("proposal") if isinstance(run.get("proposal"), dict) else None
        if not proposal or not proposal.get("decision_id"):
            raise HTTPException(409, "当前任务没有可确认的安排。")
        data = data.model_copy(update={"decision_id": str(proposal["decision_id"])})
    result = await LearningWriteEntry(db).control_run(student, run_id, data)
    return _mutation(result)


@router.post("/current/commands", response_model=AgentArtsMutationOut)
async def control_current_run(
    data: ControlRun,
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _current_run(db, student)
    return await control_learning_run(data, str(run["id"]), student, db)


# --------------------------------------------------------------------------- 活动与作答


@router.post("/runs/{run_id}/enter", response_model=AgentArtsMutationOut)
async def enter_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity = await _require_activity(run)
    result = await LearningWriteEntry(db).enter_activity(
        student, str(activity["id"]),
        RunCommand(request_id=f"agentarts-enter-{activity['id']}", expected_version=run["version"]),
    )
    return _mutation(
        result["run"], content=result.get("content"), activity=activity,
        notice=result.get("notice") or "",
    )


@router.post("/current/enter", response_model=AgentArtsMutationOut)
async def enter_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await enter_current_activity(str(run["id"]), student, db)


@router.post("/runs/{run_id}/acknowledge", response_model=AgentArtsMutationOut)
async def acknowledge_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity = await _require_activity(run)
    result = await LearningWriteEntry(db).acknowledge_activity(
        student, str(activity["id"]),
        RunCommand(request_id=f"agentarts-ack-{activity['id']}", expected_version=run["version"]),
    )
    return _mutation(result, notice="已完成当前阅读活动。")


@router.post("/current/acknowledge", response_model=AgentArtsMutationOut)
async def acknowledge_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await acknowledge_current_activity(str(run["id"]), student, db)


@router.post("/runs/{run_id}/answer", response_model=AgentArtsMutationOut)
async def answer_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    data: AgentArtsAnswerIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity, attempt = await _require_attempt(run)
    result = await LearningWriteEntry(db).submit_attempt(
        student, str(attempt["id"]),
        SubmitAttempt(
            request_id=f"agentarts-submit-{attempt['id']}",
            expected_version=run["version"],
            answer=data.answer,
        ),
    )
    return _mutation(
        result["run"],
        receipt=result.get("receipt"),
        explanation=result.get("explanation") or "",
        diagnosis=result.get("diagnosis"),
        can_retry_practice=bool(result.get("can_retry_practice")),
        activity=activity,
    )


@router.post("/current/answer", response_model=AgentArtsMutationOut)
async def answer_current_run(
    data: AgentArtsAnswerIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _current_run(db, student)
    return await answer_current_activity(str(run["id"]), data, student, db)


@router.post("/runs/{run_id}/hint", response_model=AgentArtsMutationOut)
async def hint_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity, attempt = await _require_attempt(run)
    result = await LearningWriteEntry(db).help_attempt(
        student, str(attempt["id"]),
        RunCommand(request_id=f"agentarts-help-{attempt['id']}", expected_version=run["version"]),
    )
    return _mutation(
        result["run"], hint=result.get("hint") or "",
        explanation=result.get("hint") or "", activity=activity,
    )


@router.post("/current/hint", response_model=AgentArtsMutationOut)
async def hint_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await hint_current_activity(str(run["id"]), student, db)


@router.post("/runs/{run_id}/warmup", response_model=AgentArtsMutationOut)
async def warmup_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    data: AgentArtsWarmupIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity = await _require_activity(run)
    result = await LearningWriteEntry(db).warmup_check(
        student, str(activity["id"]),
        WarmupCheck(
            request_id=f"agentarts-warmup-{activity['id']}",
            expected_version=run["version"],
            answer=data.answer,
        ),
    )
    return _mutation(
        result["run"], warmup=result.get("warmup"),
        notice=result.get("notice") or "", activity=activity,
    )


@router.post("/runs/{run_id}/tutor", response_model=AgentArtsMutationOut)
async def tutor_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    data: AgentArtsTutorIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity = await _require_activity(run)
    attempt = activity.get("attempt") if isinstance(activity.get("attempt"), dict) else None
    target = str(attempt["id"]) if attempt and attempt.get("id") else str(activity["id"])
    kind = "attempts" if attempt and attempt.get("id") else "activities"
    body = RequestTutoring(
        request_id=f"agentarts-tutor-{target}",
        expected_version=run["version"],
        request_kind=data.request_kind,
        student_question=data.question,
        knowledge_scope="related_sources" if data.related_sources and data.request_kind == "explanation"
        else "current_material",
    )
    result = await LearningTutoringService().request(db, student, target, kind, body)
    latest = (result.get("run") or {}).get("tutorings") or []
    tutoring = latest[-1] if isinstance(latest, list) and latest else None
    return _mutation(
        result["run"], tutoring=tutoring,
        notice="辅导记录已保存。" if tutoring else "辅导请求已受理。",
        activity=activity,
    )


@router.post("/current/tutor", response_model=AgentArtsMutationOut)
async def tutor_current_run(
    data: AgentArtsTutorIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _current_run(db, student)
    return await tutor_current_activity(str(run["id"]), data, student, db)


@router.post("/runs/{run_id}/diagnose", response_model=AgentArtsMutationOut)
async def diagnose_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    try:
        activity, attempt = await _require_attempt(run)
    except HTTPException:
        fallback = _latest_submitted_attempt(run)
        if fallback is None:
            raise
        activity, attempt = fallback
    result = await LearningDiagnosisService().request(
        db, student, str(attempt["id"]),
        RunCommand(request_id=f"agentarts-diagnose-{attempt['id']}", expected_version=run["version"]),
    )
    latest = (result.get("run") or {}).get("diagnoses") or []
    diagnosis = latest[-1] if isinstance(latest, list) and latest else None
    projected = _project_diagnosis(diagnosis)
    if not projected or not (projected.get("summary") or projected.get("explanation")):
        # 模型诊断不可用时，回退到作答结果里的确定性规则诊断，避免只返回“暂未完成”。
        fallback = await LearningRunService().attempt_result(db, student, str(attempt["id"]))
        deterministic = _project_diagnosis(fallback.get("diagnosis"))
        if deterministic and (deterministic.get("summary") or deterministic.get("explanation")):
            return _mutation(
                result["run"], diagnosis=deterministic,
                explanation=fallback.get("explanation") or "",
                notice="模型诊断暂未完成，已返回规则诊断。",
                activity=activity,
            )
    return _mutation(
        result["run"], diagnosis=diagnosis,
        notice="诊断已保存。" if diagnosis else "诊断请求已受理。",
        activity=activity,
    )


@router.post("/current/diagnose", response_model=AgentArtsMutationOut)
async def diagnose_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await diagnose_current_activity(str(run["id"]), student, db)


@router.post("/runs/{run_id}/retry-practice", response_model=AgentArtsMutationOut)
async def retry_current_practice(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity, attempt = await _require_attempt(run)
    result = await LearningWriteEntry(db).retry_practice(
        student, str(attempt["id"]),
        RunCommand(request_id=f"agentarts-retry-{attempt['id']}", expected_version=run["version"]),
    )
    new_run = result
    next_activity = _activity_for(new_run)
    content = None
    if new_run.get("status") == "active" and next_activity is not None:
        entered = await LearningWriteEntry(db).enter_activity(
            student, str(next_activity["id"]),
            RunCommand(request_id=f"agentarts-enter-{next_activity['id']}", expected_version=new_run["version"]),
        )
        new_run = entered["run"]
        content = entered.get("content")
        next_activity = _activity_for(new_run)
    return _mutation(
        new_run, content=content, activity=next_activity,
        notice="已追加同目标补练。" if content else "补练已安排，请进入当前活动。",
    )


@router.post("/current/retry-practice", response_model=AgentArtsMutationOut)
async def retry_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await retry_current_practice(str(run["id"]), student, db)


@router.post("/runs/{run_id}/replace", response_model=AgentArtsMutationOut)
async def replace_current_activity(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity, attempt = await _require_attempt(run)
    result = await LearningWriteEntry(db).replace_attempt(
        student, str(attempt["id"]),
        RunCommand(request_id=f"agentarts-replace-{attempt['id']}", expected_version=run["version"]),
    )
    return _mutation(result, notice="已为当前独立验证换题。", activity=_activity_for(result))


@router.post("/current/replace", response_model=AgentArtsMutationOut)
async def replace_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await replace_current_activity(str(run["id"]), student, db)


@router.post("/runs/{run_id}/recover", response_model=AgentArtsMutationOut)
async def recover_current_attempt(
    run_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    run = await _read_run(db, student, run_id)
    activity, attempt = await _require_attempt(run)
    service = LearningRunService()
    await service.recover(db, student, str(attempt["id"]))
    result = await service.attempt_result(db, student, str(attempt["id"]))
    return _mutation(
        result["run"], receipt=result.get("receipt"),
        explanation=result.get("explanation") or "",
        diagnosis=result.get("diagnosis"), activity=activity,
    )


@router.post("/current/recover", response_model=AgentArtsMutationOut)
async def recover_current_run(student: int = Depends(_demo_student), db=Depends(get_db)):
    run = await _current_run(db, student)
    return await recover_current_attempt(str(run["id"]), student, db)


@router.get("/attempts/{attempt_id}/result", response_model=AgentArtsMutationOut)
async def read_attempt_result(
    attempt_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    result = await LearningRunService().attempt_result(db, student, attempt_id)
    return _mutation(
        result["run"], receipt=result.get("receipt"),
        explanation=result.get("explanation") or "",
        diagnosis=result.get("diagnosis"),
        can_retry_practice=bool(result.get("can_retry_practice")),
    )


@router.get("/attempts/{attempt_id}/diagnosis", response_model=list[AgentArtsDiagnosisOut])
async def read_attempt_diagnosis(
    attempt_id: str = Path(min_length=1, max_length=80),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    rows = await LearningDiagnosisService().read(db, student, attempt_id)
    projected = [_project_diagnosis(row) for row in rows if isinstance(row, dict)]
    return [item for item in projected if item is not None]


@router.post("/diagnoses/{diagnosis_id}/checks", response_model=AgentArtsMutationOut)
async def submit_diagnosis_checks(
    diagnosis_id: str = Path(min_length=1, max_length=80),
    data: AgentArtsChecksIn = Body(...),
    student: int = Depends(_demo_student),
    db=Depends(get_db),
):
    from app.schemas.learning_diagnosis import SubmitSkillChecks

    run = await _read_run(db, student, data.run_id)
    result = await LearningDiagnosisService().check(
        db, student, diagnosis_id,
        SubmitSkillChecks(
            request_id=f"agentarts-check-{diagnosis_id}",
            expected_version=run["version"],
            answers=data.answers,
        ),
    )
    run = result.get("run") if isinstance(result, dict) else None
    if not isinstance(run, dict):
        raise HTTPException(409, "诊断核验结果暂不可读。")
    return _mutation(run, diagnosis=_latest_diagnosis(run))
