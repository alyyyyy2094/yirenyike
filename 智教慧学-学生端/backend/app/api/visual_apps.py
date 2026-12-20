"""教学应用统一账户接口。"""
import json
from time import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_receipt import WriteReceiptOut
from app.models.visual_apps import App, Job, Preference, Version
from app.services.visual_store import (
    ACTIVE, available, detail, digest, event, owned, prepare, source_data, version_of,
)


async def enabled(db=Depends(get_db)):
    if (settings.AGENTARTS_WORKSPACE_RUNTIME or settings.TEACHING_RUNTIME_GENERATED_VISUALS != "on"
            or not await available(db)):
        raise HTTPException(404, "教学应用未开启")


router = APIRouter(dependencies=[Depends(enabled)])
CACHE_POLICY = "visual-app.v2/checks.3"
DB = Depends(get_db)
USER = Depends(get_current_user)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Source(Strict):
    kind: Literal["workspace", "wrong", "material", "diagnosis"]
    id: str = Field(min_length=1, max_length=128)
    revision: str | None = None


class Request(Strict):
    request_id: str = Field(min_length=1, max_length=128)
    source: Source
    instruction: str = Field(max_length=8000)
    selection: str | None = Field(None, max_length=4000)
    mode: Literal["auto", "manual", "explicit", "edit", "retry"]
    app_id: str | None = None
    base_version: int | None = None
    state_revision: int | None = None
    force_new: bool = False


class Preferences(Strict):
    trigger: Literal["smart", "active", "explicit"] = "smart"
    complexity: Literal["simple", "standard", "detailed"] = "standard"
    motion: Literal["normal", "reduced", "manual"] = "normal"
    layout: Literal["auto", "inline", "split"] = "auto"
    code: Literal["auto", "first", "hidden"] = "auto"


class Restore(Strict):
    target_version: int
    expected_head: int
    request_id: str = Field(min_length=1, max_length=128)


class Favorite(Strict):
    version: int
    favorite: bool


class State(Strict):
    schema_name: str = Field(alias="schema", max_length=128)
    revision: int = Field(ge=0)
    last_seq: int = Field(ge=0, le=2**53-1)
    snapshot: dict


class Slot(Strict):
    slot_id: str
    status: str
    app_id: str
    version: int


class Snapshot(Strict):
    job_id: str
    slots: list[Slot]
    status: str
    cursor: int
    sequence: int
    code: str | None
    clarification: str | None = None


class VisualSummary(Strict):
    app_id: str
    version: int
    head_version: int
    parent: int | None
    source: Source
    title: str
    instruction: str
    favorite: bool
    verification: dict
    created: float


class VisualDetail(VisualSummary):
    artifact: dict
    state: State | None
    topic: str | None = None


class VisualPage(Strict):
    items: list[VisualSummary]
    cursor: int | None


class ActionReceipt(Strict):
    result: dict
    receipt: WriteReceiptOut


class EventStream(Response):
    media_type = "text/event-stream"


@router.get("/preferences", response_model=Preferences)
async def preferences(db=DB, user=USER):
    row = await db.get(Preference, user["id"])
    return row.settings if row else Preferences().model_dump()


@router.put("/preferences", response_model=Preferences)
async def change_preferences(body: Preferences, db=DB, user=USER):
    await db.merge(Preference(stu_id=user["id"], settings=body.model_dump()))
    await db.commit()
    return body


def snapshot(job):
    return dict(job_id=job.id, slots=job.slots, status=job.status,
                cursor=len(job.events), sequence=len(job.events), code=job.events[-1]["code"],
                clarification=job.events[-1].get("clarification"))


async def reusable(db, uid, key, source):
    candidates = await db.scalars(select(Job).filter_by(stu_id=uid, status="ready").where(
        Job.created >= time()-86400,
        Job.payload["source"]["kind"].as_string() == source["kind"],
        Job.payload["source"]["id"].as_string() == source["id"],
    ).order_by(Job.created.desc()).limit(24))
    for candidate in candidates:
        if candidate.events[0].get("cache_key") != key:
            continue
        for slot in candidate.slots:
            try:
                app = await owned(db, uid, slot["app_id"])
                await version_of(db, app, slot["version"])
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                break
            if app.source != source or app.head != slot["version"]:
                break
        else:
            return candidate.slots
    return []


@router.post("/jobs", status_code=202, response_model=Snapshot)
async def submit(body: Request, db=DB, user=USER):
    uid = user["id"]
    payload = body.model_dump()
    data = await source_data(db, uid, payload["source"])
    payload["source"]["revision"] = data["revision"]
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:uid)"), {"uid": uid})
    old = await db.scalar(select(Job).filter_by(stu_id=uid, request_id=body.request_id))
    if old:
        if old.payload != payload:
            raise HTTPException(409, "请求编号已被使用")
        return snapshot(old)
    p = await prepare(db, uid, payload)
    if body.mode == "auto" and (
        not settings.TEACHING_RUNTIME_GENERATED_VISUAL_AUTO_ENABLED
        or p["preferences"].get("trigger") == "explicit"
    ):
        raise HTTPException(403, "自动生成已关闭")
    count = await db.scalar(select(func.count()).select_from(Job).where(
        Job.stu_id == uid, Job.status.in_(ACTIVE)))
    if count >= (2 if body.mode == "auto" else 4):
        raise HTTPException(429, "已有任务等待生成")
    job = Job(stu_id=uid, request_id=body.request_id, payload=payload,
              created=time(), deadline=time()+600, events=[])
    event(job, "accepted")
    if not body.app_id and not body.force_new and body.mode in {"explicit", "auto", "manual"}:
        key = digest(dict(policy=CACHE_POLICY, preferences=p["preferences"],
                          payload={k:v for k,v in payload.items() if k != "request_id"}))
        job.events[0]["cache_key"] = key
        slots = await reusable(db, uid, key, payload["source"])
        if slots:
            job.slots = slots
            event(job, "ready", "cache_hit")
    db.add(job)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "请求冲突")
    return snapshot(job)


async def job_of(db, uid, jid, lock=False):
    query = select(Job).filter_by(id=jid, stu_id=uid)
    job = await db.scalar(query.with_for_update() if lock else query)
    if not job:
        raise HTTPException(404, "任务不可用")
    await source_data(db, uid, job.payload["source"])
    return job


@router.get("/jobs/{jid}", response_model=Snapshot)
async def status(jid: str, db=DB, user=USER):
    return snapshot(await job_of(db, user["id"], jid))


@router.post("/jobs/{jid}/cancel", response_model=Snapshot)
async def cancel(jid: str, db=DB, user=USER):
    job = await job_of(db, user["id"], jid, True)
    if job.status in ACTIVE:
        event(job, "cancelled")
        await db.commit()
    return snapshot(job)


@router.get("/jobs/{jid}/events", response_model=str, response_class=EventStream)
async def events(jid: str, cursor: int = Query(0, ge=0), db=DB, user=USER):
    job = await job_of(db, user["id"], jid)
    public = ({k: v for k, v in e.items() if k in ("seq", "stage", "code", "elapsed_ms")}
              for e in job.events[cursor:])
    stream = "".join(f"id: {e['seq']}\ndata: {json.dumps(e)}\n\n" for e in public)
    return Response(stream, media_type="text/event-stream")


@router.get("", response_model=VisualPage)
async def listing(kind: str = "", source_id: str = "", favorite: bool = False,
                  cursor: int = Query(0, ge=0), db=DB, user=USER):
    query = select(App).filter_by(stu_id=user["id"])
    if favorite:
        query = query.where(App.favorite.is_not(None))
    if kind:
        query = query.where(App.source["kind"].as_string() == kind)
    if source_id:
        query = query.where(App.source["id"].as_string() == source_id)
    rows = (await db.scalars(query.order_by(App.updated.desc(), App.id).offset(cursor).limit(21))).all()
    items = []
    for app in rows[:20]:
        try:
            await source_data(db, user["id"], app.source)
            v = await version_of(db, app, app.favorite if favorite else app.head)
            items.append(detail(app, v, False))
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    return dict(items=items, cursor=cursor+20 if len(rows)>20 else None)


@router.get("/{aid}/versions", response_model=VisualPage)
async def versions(aid: str, cursor: int = Query(0, ge=0), db=DB, user=USER):
    app = await owned(db, user["id"], aid)
    rows = (await db.scalars(select(Version).filter_by(app_id=aid, stu_id=user["id"])
                             .order_by(Version.version.desc()).offset(cursor).limit(21))).all()
    return dict(items=[detail(app, v, False) for v in rows[:20]],
                cursor=cursor+20 if len(rows)>20 else None)


@router.get("/{aid}/versions/{n}", response_model=VisualDetail)
async def version(aid: str, n: int, db=DB, user=USER):
    app = await owned(db, user["id"], aid)
    result = detail(app, await version_of(db, app, n))
    if app.source["kind"] in {"wrong", "diagnosis"}:
        result["topic"] = (await source_data(db, user["id"], app.source))["context"].get("topic")
    return result


@router.put("/{aid}/favorite", response_model=Favorite)
async def favorite(aid: str, body: Favorite, db=DB, user=USER):
    app = await owned(db, user["id"], aid, True)
    await version_of(db, app, body.version)
    if body.favorite:
        app.favorite = body.version
    elif app.favorite == body.version:
        app.favorite = None
    await db.commit()
    return body


@router.post("/{aid}/restore", response_model=VisualDetail)
async def restore(aid: str, body: Restore, db=DB, user=USER):
    app = await owned(db, user["id"], aid, True)
    old = await version_of(db, app, body.target_version)
    prior = await db.scalar(select(Version).filter_by(
        app_id=aid, stu_id=user["id"], restore_id=body.request_id))
    if prior:
        if prior.parent != old.version or prior.version != body.expected_head+1:
            raise HTTPException(409, "请求冲突")
        return detail(app, prior)
    if app.head != body.expected_head:
        raise HTTPException(409, "版本已变化")
    app.head += 1
    app.updated = time()
    v = Version(app_id=aid, version=app.head, stu_id=user["id"], parent=old.version,
                restore_id=body.request_id, title=old.title, instruction=old.instruction,
                artifact=old.artifact, verification=old.verification, digest=old.digest,
                state=old.state)
    db.add(v)
    await db.commit()
    return detail(app, v)


def safe(value, depth=0):
    if depth > 10:
        return False
    if isinstance(value, dict):
        return all(k.lower() not in {"token", "cookie", "__proto__", "constructor", "prototype",
                                    "authorization", "password", "script", "html"}
                   and safe(k, depth+1) and safe(v, depth+1) for k,v in value.items())
    if isinstance(value, list):
        return all(safe(v, depth+1) for v in value)
    if isinstance(value, str):
        return not any(s in value.lower() for s in ("://", "javascript:", "data:", "<script", "\x00"))
    return True


@router.put("/{aid}/versions/{n}/state", response_model=State)
async def state(aid: str, n: int, body: State, db=DB, user=USER):
    app = await owned(db, user["id"], aid, True)
    v = await version_of(db, app, n)
    current = v.state or {}
    if (body.schema_name != v.artifact["state_schema"] or body.revision != current.get("revision", 0)
            or body.last_seq <= current.get("last_seq", -1)):
        raise HTTPException(409, "请重新加载最新状态")
    if len(json.dumps(body.snapshot, ensure_ascii=False).encode()) > 32768 or not safe(body.snapshot):
        raise HTTPException(422, "状态内容不合法")
    v.state = dict(body.model_dump(by_alias=True), revision=body.revision+1)
    await db.commit()
    return v.state


class StateQuestion(Strict):
    question: str = Field(min_length=1, max_length=1500)
    revision: int = Field(ge=0)


class StateAnswer(Strict):
    answer: str = Field(min_length=1, max_length=2000)
    revision: int


@router.post("/{aid}/versions/{n}/explain", response_model=StateAnswer)
async def explain(aid: str, n: int, body: StateQuestion, db=DB, user=USER):
    from app.services.planning_client import PlanningClient

    uid = user["id"]

    async def current():
        app = await owned(db, uid, aid)
        version = await version_of(db, app, n)
        if (version.state or {}).get("revision", 0) != body.revision:
            raise HTTPException(409, "实验状态已更新，请重新提问")
        return version

    version = await current()
    saved = version.state or {}
    snapshot = saved.get("snapshot")
    if not body.revision or snapshot is None or snapshot == {}:
        return StateAnswer(answer="此版本还没有已保存的操作状态。请先操作实验，等待同步后再提问。",
                           revision=body.revision)
    if (saved.get("schema") != version.artifact["state_schema"] or not isinstance(snapshot, dict)
            or not safe(snapshot) or len(json.dumps(snapshot, ensure_ascii=False).encode()) > 32768):
        raise HTTPException(409, "实验状态不兼容，请重新保存后提问")
    context = dict(title=version.title, intent=version.verification.get("intent"), snapshot=snapshot)
    # 调用期间不占用读事务，返回前复核来源、独立作答和快照修订。
    await db.rollback()
    result = await PlanningClient()._post(
        "/visual-apps/explain", dict(student_id=str(uid), instruction=body.question, context=context),
        student=uid, timeout=60, max_bytes=16000, label="实验状态讲解")
    await current()
    return StateAnswer(answer=result["answer"], revision=body.revision)


class Action(Strict):
    action: Literal["review"]
    version: int = Field(gt=0)
    request_id: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9:_-]+$")
    confirmed: bool = Field(strict=True)


@router.post("/{aid}/actions", response_model=ActionReceipt)
async def action(aid: str, body: Action, db=DB, user=USER):
    from app.services.consolidation_service import ReviewService
    from app.services.learning_receipt_service import LearningReceiptService

    if not body.confirmed:
        raise HTTPException(409, "需本人确认加入复习")
    uid = user["id"]
    app = await owned(db, uid, aid)
    await version_of(db, app, body.version)
    topic = (await source_data(db, uid, app.source))["context"].get("topic")
    if app.source["kind"] not in {"wrong", "diagnosis"} or not topic:
        raise HTTPException(422, "当前来源没有可确认的知识点")

    async def execute(session):
        try:
            result = await ReviewService().generate_cards(uid, session, [topic])
        except ValueError:
            raise HTTPException(422, "无法确认复习目标")
        except RuntimeError:
            raise HTTPException(502, "图谱服务暂不可用")
        return result, dict(review="success" if result["created"] else "not_applicable",
                            grading="not_applicable", mastery="not_applicable",
                            plan="not_applicable", task_progress="not_applicable")

    return await LearningReceiptService().atomic(
        db, uid, body.request_id, "visual_review",
        dict(app_id=aid, version=body.version, topic=topic), execute)
