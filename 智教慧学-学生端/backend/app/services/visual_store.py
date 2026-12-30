"""生成任务租约、来源核验、发布事务。"""
import asyncio
import hashlib
import json
import logging
from time import time

from fastapi import HTTPException
from sqlalchemy import select, or_, inspect

from app.core.account_scope import actor_id
from app.services.visual_state_transfer import SHARED_STATE_SCHEMA, transfer_shared
from app.core.database import async_session
from app.models.visual_apps import App, Job, Version, Preference
from app.services import visual_regression_gate as regression_gate

logger = logging.getLogger(__name__)
ACTIVE = ("accepted", "planning", "composing", "validating", "repairing")


async def source_data(db, uid, source):
    from app.services.visual_sources import resolve
    data = await resolve(db, uid, dict(source))
    if source.get("revision") is not None and source["revision"] != data["revision"]:
        raise HTTPException(404, "来源不可用")
    return data


async def owned(db, uid, aid, lock=False):
    query = select(App).filter_by(id=aid, stu_id=uid)
    app = await db.scalar(query.with_for_update() if lock else query)
    if not app:
        raise HTTPException(404, "应用不可用")
    await source_data(db, uid, app.source)
    return app


def digest(artifact):
    return hashlib.sha256(json.dumps(artifact, sort_keys=True).encode()).hexdigest()


async def version_of(db, app, number):
    v = await db.scalar(select(Version).filter_by(
        app_id=app.id, stu_id=app.stu_id, version=number))
    if not v or digest(v.artifact) != v.digest or v.artifact.get("runtime_version") != "2":
        raise HTTPException(404, "版本不可用")
    from app.services.visual_pipeline import check_html
    try:
        check_html(v.artifact["html"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(404, "制品不符合当前安全策略")
    return v


def detail(app, v, full=True):
    result = dict(app_id=app.id, version=v.version, head_version=app.head,
                  parent=v.parent, source=app.source, title=v.title,
                  instruction=v.instruction, favorite=app.favorite == v.version,
                  verification=regression_gate.public_verification(v.verification), created=v.created)
    if full:
        result.update(artifact=v.artifact, state=v.state)
    return result


def event(job, stage, code=None):
    # 规划仅在租约可重领期间保留，不向终态任务追加私有内容。
    if stage not in ACTIVE and any("resume_plan" in e for e in job.events):
        job.events = [{k: v for k, v in e.items() if k != "resume_plan"} for e in job.events]
    job.status = stage
    job.events = [*job.events, dict(seq=len(job.events)+1, stage=stage,
                                    code=code, elapsed_ms=int((time()-job.created)*1000))]


async def prepare(db, uid, payload, lock=False):
    data = await source_data(db, uid, payload["source"])
    previous = None
    if payload.get("mode") == "edit" and not payload.get("app_id"):
        raise HTTPException(409, "修改需要指定原应用")
    if payload.get("app_id"):
        app = await owned(db, uid, payload["app_id"], lock)
        base = payload.get("base_version")
        if (app.source != payload["source"] or not base
                or (app.head != base and not payload.get("force_new"))):
            raise HTTPException(409, "来源或版本冲突")
        v = await version_of(db, app, base)
        if payload.get("state_revision") != (v.state or {}).get("revision", 0):
            raise HTTPException(409, "状态冲突")
        previous = detail(app, v)
    prefs = await db.get(Preference, uid)
    return dict(payload, stu_id=uid, previous=previous, context=data["context"],
                preferences=prefs.settings if prefs else {})


def lease_valid(job):
    return job is not None and job.status in ACTIVE and time() < min(job.lease, job.deadline)


async def publish(db, job, outputs):
    p = job.payload
    current = await prepare(db, job.stu_id, p, True)
    previous = current["previous"]
    base_pack = None
    if previous:
        base_version = await db.scalar(select(Version).filter_by(
            app_id=previous["app_id"], version=previous["version"], stu_id=job.stu_id))
        if base_version is None:
            raise HTTPException(404, "版本不可用")
        base_pack = regression_gate.read_private_pack(base_version.verification)
    migrated = None
    # 持有应用锁后重读基版。任何待确认的迁移必须在写入首个版本之前结束。
    if (previous and previous["state"] is not None
            and previous["artifact"].get("state_schema") == SHARED_STATE_SCHEMA):
        state = previous["state"]
        result = transfer_shared(previous["artifact"], outputs[0]["artifact"],
                                 state.get("snapshot") if state.get("schema") == SHARED_STATE_SCHEMA else None)
        if result["status"] != "ready":
            if not lease_valid(job):
                raise TimeoutError
            short = result["status"] == "needs_choice"
            event(job, "needs_input", "state_capacity" if short else "state_incompatible")
            job.events[-1]["clarification"] = (
                f"两栈共有 {result['required']} 个元素。原版本已保留，请增大容量或先弹出部分元素后再修改。"
                if short else "新实验无法完整恢复共享栈状态。原版本已保留，请保留原状态格式或单独新建实验。")
            return
        migrated = dict(schema=SHARED_STATE_SCHEMA, revision=1, last_seq=0, snapshot=result["snapshot"])
    for i, out in enumerate(outputs):
        if i == 0 and p.get("app_id") and not p.get("force_new"):
            app = await owned(db, job.stu_id, p["app_id"], True)
        else:
            app = App(stu_id=job.stu_id, source=p["source"])
            db.add(app)
            await db.flush()
        artifact = out["artifact"]
        if artifact.get("runtime_version") != "2":
            raise ValueError("运行库不兼容")
        verification = dict(out["verification"])
        if p.get("app_id") and p.get("force_new"):
            verification["forked_from"] = dict(app_id=p["app_id"], version=p["base_version"])
        stored_pack = regression_gate.store_pack(base_pack if i == 0 else None,
                                                  out.get("_regression"))
        if stored_pack is not None:
            verification[regression_gate.PRIVATE_KEY] = stored_pack
        db.add(Version(stu_id=job.stu_id, app_id=app.id, version=app.head+1,
                       parent=app.head or None, instruction=p["instruction"],
                       title=out["title"], artifact=artifact, digest=digest(artifact),
                       verification=verification, state=migrated if i == 0 else None))
        app.head += 1
        app.updated = time()
        job.slots = [*job.slots, dict(slot_id=out["slot_id"], status=out.get("status","ready"),
                                      app_id=app.id, version=app.head)]
    if not lease_valid(job):
        raise TimeoutError
    event(job, "degraded" if any(x["status"] != "ready" for x in job.slots)
          else "ready" if job.slots else "needs_input")


def budget(job):
    for entry in reversed(job.events):
        if "usage" in entry:
            return entry["usage"], entry["pending"]
    return {"calls": 0, "tokens": 0, "repairs": 0}, 0


def independent_examples(payload, outputs):
    """仅放行明确自构、没有演算依赖的全组示例。原题、修订和未知协议继续等候。"""
    if not outputs or payload.get("previous") or payload.get("selection") or payload["context"].get("evidence"):
        return False
    for output in outputs:
        proof = output.get("verification", {})
        if proof.get("data_policy") != "illustrative" or proof.get("intent", {}).get("givens") != []:
            return False
        refs = proof.get("slot", {}).get("evidence_refs")
        if not isinstance(refs, list) or "evidence" in refs:
            return False
    return True


async def run_one():
    from app.services.visual_oracle import OracleConflict
    from app.services.visual_pipeline import EvidenceIncomplete, VerificationUnavailable, generate
    async with async_session() as db:
        job = await db.scalar(select(Job).where(Job.status.in_(ACTIVE), or_(
            Job.lease <= time(), Job.deadline <= time())).order_by(
            Job.created).limit(1).with_for_update(skip_locked=True))
        if not job:
            return False
        usage, pending = budget(job)
        if pending or usage.get("unknown_calls"):
            event(job, "failed", "unsettled_usage")
            await db.commit()
            return True
        if job.deadline <= time() or job.generation >= 2:
            event(job, "failed", "timeout")
            await db.commit()
            return True
        job.generation += 1
        job.lease = time()+30
        event(job, "planning")
        await db.commit()
        uid, jid, generation = job.stu_id, job.id, job.generation
    token = actor_id.set(uid)
    task = None
    gate_task = None
    try:
        async with async_session() as db:
            from app.services.visual_sources import enrich
            payload = await prepare(db, uid, job.payload)
            await enrich(db, uid, payload)
        async def record_usage(current, delta, diagnostic=None):
            async with async_session() as db:
                row = await db.scalar(select(Job).filter_by(
                    id=jid, stu_id=uid, generation=generation).with_for_update())
                if not lease_valid(row):
                    raise TimeoutError
                previous, inflight = budget(row)
                # 并行分槽回调可能乱序，累计账本禁止倒退。
                counts = {k: max(previous.get(k, 0), current.get(k, 0)) for k in previous.keys() | current.keys()}
                event(row, row.status)
                row.events[-1].update(usage=counts, pending=inflight+delta)
                if diagnostic:
                    # 仅保存内部固定分类，不记录请求、原始响应和异常文本。
                    row.events[-1]["failure_detail"] = diagnostic
                await db.commit()

        async def record_budget(report):
            # 预算门在发送前即可停止，单独记录原因，不伪造调用或结算事件。
            from app.services.visual_review_budget import budget_event
            detail = budget_event(**report)
            async with async_session() as db:
                row = await db.scalar(select(Job).filter_by(
                    id=jid, stu_id=uid, generation=generation).with_for_update())
                if not lease_valid(row):
                    raise TimeoutError
                event(row, row.status)
                row.events[-1]["budget_limit"] = detail
                await db.commit()

        # 仅接受同一任务上一代的内部规划，不信任请求体中的同名字段。
        resume = {"job": jid}
        if generation == 2:
            resume["prior"] = next((e["resume_plan"] for e in reversed(job.events)
                                    if "resume_plan" in e), None)
        payload.update(usage=usage, record_usage=record_usage, deadline=job.deadline,
                       _plan_resume=resume, record_failure_usage=record_usage, on_budget=record_budget)

        async def progress(stage):
            if stage not in ACTIVE:
                raise ValueError("阶段错误")
            async with async_session() as db:
                row = await db.scalar(select(Job).filter_by(
                    id=jid, stu_id=uid, generation=generation).with_for_update())
                if not lease_valid(row):
                    raise TimeoutError
                if row.status != stage:
                    event(row, stage)
                    if stage == "composing" and generation == 1 and "verified" in resume:
                        row.events[-1]["resume_plan"] = resume["verified"]
                    if stage == "validating" and generation == 1 and "candidate" in resume:
                        # 与阶段切换一起提交，沿用规划的私有可见性和终态清理。
                        row.events = [
                            dict(e, resume_plan=dict(e["resume_plan"], candidate=resume["candidate"]))
                            if "resume_plan" in e else e for e in row.events
                        ]
                    await db.commit()

        task = asyncio.create_task(generate(payload, progress))
        gate_outcome = None
        while True:
            if task.done():
                await asyncio.sleep(0.5)
            else:
                await asyncio.wait([task], timeout=1)
            ready = None
            async with async_session() as db:
                row = await db.scalar(select(Job).filter_by(
                    id=jid, stu_id=uid, generation=generation).with_for_update())
                if not row or row.status not in ACTIVE:
                    break
                if not lease_valid(row):
                    raise TimeoutError
                if task.done():
                    outputs = task.result()
                    if job.payload["source"]["kind"] == "workspace":
                        latest = await source_data(db, uid, job.payload["source"])
                        if latest.get("pending") and not independent_examples(payload, outputs):
                            if row.lease - time() < 20:
                                row.lease = time() + 30
                                await db.commit()
                            continue
                        if latest["context"].get("evidence") != payload["context"].get("evidence"):
                            event(row, "failed", "evidence_changed")
                            await db.commit()
                            break
                    if outputs:
                        ready = outputs
                    else:
                        await prepare(db, uid, job.payload, True)
                        question = payload.get("clarification")
                        event(row, "needs_input" if question else "skipped")
                        if question:
                            row.events[-1]["clarification"] = question
                        await db.commit()
                        break
                elif row.lease-time() < 20:
                    row.lease = time()+30
                    await db.commit()
            if ready is None:
                continue
            # 历史回归浏览器复验在任何持锁事务之外执行，期间只续租而不写业务数据。
            if payload.get("app_id"):
                gate_task = asyncio.create_task(regression_gate.evaluate(
                    uid, payload, ready[0], async_session))
                while not gate_task.done():
                    await asyncio.wait([gate_task], timeout=1)
                    if gate_task.done():
                        break
                    stale = False
                    async with async_session() as db:
                        row = await db.scalar(select(Job).filter_by(
                            id=jid, stu_id=uid, generation=generation).with_for_update())
                        if not row or row.status not in ACTIVE or not lease_valid(row):
                            stale = True
                        elif row.lease - time() < 20:
                            row.lease = time() + 30
                            await db.commit()
                    # 先结束持锁事务，再取消外部复验并由 finally 等待清理，避免占用任务行锁。
                    if stale:
                        gate_task.cancel()
                        raise TimeoutError
                outcome = gate_task.result()
                gate_task = None
                gate_outcome = outcome
                if outcome["status"] == "blocked":
                    raise regression_gate.RegressionBlocked(outcome["code"], outcome["reasons"])
            # 复验成功后重新加锁并重查租约、来源、基版与状态修订，失败整体回滚。
            async with async_session() as db:
                row = await db.scalar(select(Job).filter_by(
                    id=jid, stu_id=uid, generation=generation).with_for_update())
                if not row or not lease_valid(row):
                    raise TimeoutError
                if gate_outcome and gate_outcome["status"] == "uncovered":
                    event(row, "validating", "regression_uncovered")
                await publish(db, row, ready)
                await db.commit()
            break
    except Exception as exc:
        logger.warning("教学应用生成失败 %s %s", jid, type(exc).__name__)
        async with async_session() as db:
            row = await db.scalar(select(Job).filter_by(
                id=jid, stu_id=uid, generation=generation).with_for_update())
            if lease_valid(row):
                event(row, "failed", exc.code if isinstance(exc, regression_gate.RegressionBlocked)
                      else "timeout" if isinstance(exc, TimeoutError)
                      else "evidence_incomplete" if isinstance(exc, EvidenceIncomplete)
                      else "rate_limited" if getattr(exc, "status_code", 0) == 429
                      else "oracle_conflict" if isinstance(exc, OracleConflict)
                      else "verification_unavailable" if isinstance(exc, VerificationUnavailable)
                      else "conflict" if getattr(exc, "status_code", 0) == 409 else "generation_failed")
                await db.commit()
    finally:
        for pending in (gate_task, task):
            if pending:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
        actor_id.reset(token)
    return True


async def available(db):
    conn = await db.connection()
    return await conn.run_sync(lambda c: inspect(c).has_table("visual_jobs"))


async def consume():
    while True:
        try:
            async with async_session() as db:
                migrated = await available(db)
            if not migrated:
                await asyncio.sleep(5)
                continue
            if not await run_one():
                await asyncio.sleep(1)
        except Exception as exc:
            logger.warning("教学任务队列不可用 %s", type(exc).__name__)
            await asyncio.sleep(10)
