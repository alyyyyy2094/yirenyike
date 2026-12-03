"""任务服务公共查询、命令与活动辅助。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.core.account_scope import visible
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning_run import (LearningResource, LearnerCourseState, LearningRun,
                                     LearningActivity, LearningAttempt, LearningCommand)
from app.models.user import Student
from app.services.consolidation_service import PreferenceService
from app.services.learning_catalog import SCOPE, digest, resource_version, verify_catalog


logger = logging.getLogger("app.services.learning_run_service")

EFFECTS = ("mastery", "review", "plan", "profile", "task_progress")


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid():
    return str(uuid4())


class DeferredCommitSession:
    """既有服务的 commit 在当前任务事务内只 flush，最终由控制器原子提交。"""
    def __init__(self, session):
        self.session = session

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def commit(self):
        await self.session.flush()

class LearningRunCommonMixin:
    async def _lock_student(self, db, student):
        row = (await db.execute(select(Student.stu_id).where(Student.stu_id == student).with_for_update())).first()
        if row is None:
            raise HTTPException(401, "学生不存在")

    async def _course(self, db, student, course_id):
        course = (await db.execute(select(Course).where(Course.course_id == course_id, visible(Course, student)))).scalars().first()
        if course is None or course.course_name != "数据结构":
            raise HTTPException(404, "课程不存在或不可访问")
        graph = (await db.execute(select(KgGraph).where(KgGraph.id == course.kg_id, visible(KgGraph, student)))).scalars().first()
        if graph is None:
            raise HTTPException(404, "课程图谱不存在或不可访问")
        if graph.status != "completed":
            raise HTTPException(409, "课程图谱尚未就绪")
        return course

    async def _run(self, db, student, run_id, lock=False):
        query = select(LearningRun).where(LearningRun.id == run_id, LearningRun.stu_id == student).execution_options(populate_existing=True)
        row = (await db.execute(query.with_for_update() if lock else query)).scalars().first()
        if row is None:
            raise HTTPException(404, "学习任务不存在")
        await self._course(db, student, row.course_id)
        return row

    async def _state(self, db, student, course_id):
        state = await db.get(LearnerCourseState, (student, course_id), populate_existing=True)
        preference = await PreferenceService().get(student, db)
        if state is None:
            state = LearnerCourseState(stu_id=student, course_id=course_id, evidence_version=0,
                                       snapshot_version=0, personalization=preference.personalization)
            db.add(state)
            await db.flush()
        elif state.personalization != preference.personalization:
            state.personalization = preference.personalization
            state.snapshot_version += 1
        return state

    async def _catalog(self, db, run):
        if run.scope.startswith("node:"):
            from app.services.learning_target_service import LearningTargetService
            await LearningTargetService().verify_node(db, run.course_id, run.node_uid, run.node_name)
            return SimpleNamespace(kg_id=run.kg_id, node_uid=run.node_uid, node_name=run.node_name, revision=0)
        catalog = await verify_catalog(db, run.course_id, run.scope)
        if (run.kg_id, run.node_uid, run.node_name) != (catalog.kg_id, catalog.node_uid, catalog.node_name):
            raise HTTPException(409, "任务绑定的课程图身份已变化")
        return catalog

    async def _resources(self, db, course_id, scope=SCOPE):
        rows = list((await db.execute(select(LearningResource).where(LearningResource.course_id == course_id, LearningResource.scope == scope).order_by(LearningResource.code).execution_options(populate_existing=True))).scalars().all())
        if not rows or (not scope.startswith("node:") and len(rows) > 100):
            raise HTTPException(409, "本专题审核资源数量不符合接入要求")
        for row in rows:
            if not row.reviewed or row.scope != scope or resource_version(row) != row.version:
                raise HTTPException(409, "资源内容或审核版本已变化，需要重新审核")
        return rows

    async def _resource(self, db, run, activity):
        row = await db.get(LearningResource, activity.resource_id, populate_existing=True)
        if row is None or row.course_id != run.course_id or row.scope != run.scope or not row.reviewed:
            raise HTTPException(409, "活动资源已不可用")
        if row.version != activity.resource_version or row.version != resource_version(row):
            raise HTTPException(409, "活动资源版本已变化，请重新规划")
        await self._validate_bound_resource(db, run, row)
        return row

    async def _run_resources(self, db, run):
        inputs = run.planning_input or {}
        if "bound_resources" not in inputs:
            return [row for row in await self._resources(db, run.course_id, run.scope)
                    if not (row.content or {}).get("method")]
        versions = inputs["bound_resources"]
        return list((await db.execute(select(LearningResource).where(
            LearningResource.id.in_(list(versions)), LearningResource.course_id == run.course_id,
            LearningResource.scope == run.scope, LearningResource.reviewed.is_(True),
        ).order_by(LearningResource.code).execution_options(populate_existing=True))).scalars().all())

    async def _validate_bound_resource(self, db, run, row):
        inputs = run.planning_input or {}
        if "bound_resources" not in inputs:
            if (row.content or {}).get("method"):
                raise HTTPException(409, "活动资源不属于本任务方法")
            return
        method = inputs.get("general_method")
        capability = inputs.get("goal_capability")
        if (inputs["bound_resources"].get(row.id) != row.version or
                (row.content or {}).get("method") != method or resource_version(row) != row.version):
            raise HTTPException(409, "资源与本次确认的活动或方法不一致")
        from app.services.learning_goal_capabilities import FOCUS_BY_ID
        if capability and row.kind == "question" and (
                "independent_check" in row.modes or method or capability["capability_id"] in FOCUS_BY_ID):
            source = row.content.get("source", {})
            if (not capability.get("rule_id") or source.get("rule_id") != capability["rule_id"]
                    or method and source.get("instance", {}).get("method") != method):
                raise HTTPException(409, "此题不覆盖已确认能力的验证规则")
        elif method and row.kind == "question":
            from app.services.learning_verification_rules import method_rule_id
            source = row.content.get("source", {})
            rule_id = method_rule_id(inputs["target"]["capability_id"], method)
            allowed_rules = {rule_id, "tree.huffman_wpl.huffman_code.v1"} if method == "huffman_code" else {rule_id}
            if not rule_id or source.get("rule_id") not in allowed_rules or source.get("instance", {}).get("method") != method:
                raise HTTPException(409, "此题不覆盖已确认的方法，不能用于练习或独立验证")
        if row.kind == "material":
            from app.models.document_chunk import DocumentChunkRow
            from app.services.learning_general_resources import (
                _clean_textbook_body, _merge_textbook_bodies, reading_excerpt,
            )
            source = row.content.get("source", {})
            anchor = source.get("anchor")
            if capability and anchor not in capability.get("materials", []):
                raise HTTPException(409, "教材不属于已确认能力的来源")
            chunk_ids = source.get("chunk_ids") or [source.get("chunk_id")]
            chunks = list((await db.execute(select(DocumentChunkRow).where(
                DocumentChunkRow.id.in_(chunk_ids),
                DocumentChunkRow.kg_graph_id == run.kg_id,
                visible(DocumentChunkRow, run.stu_id),
            ).order_by(DocumentChunkRow.id).execution_options(populate_existing=True))).scalars().all())
            section_name = anchor["section_name"] if anchor else inputs["target"]["section_name"]
            usable = []
            for chunk in chunks:
                metadata = chunk.chunk_metadata or {}
                if (not str(metadata.get("source") or "").endswith("数据结构教材.md")
                        or section_name not in str(metadata.get("chapter_path") or "")):
                    raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")
                if anchor:
                    from app.services.learning_goal_capabilities import select_excerpt
                    body = select_excerpt(chunk.chunk_text or "", anchor["excerpt"])
                else:
                    body = reading_excerpt(chunk.chunk_text or "", method or "")
                if not body:
                    raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")
                usable.append((chunk, body))
            expected = (_merge_textbook_bodies(usable, section_name)
                        if source.get("chunk_ids") and usable
                        else _clean_textbook_body(usable[0][1], section_name) if usable else "")
            # 兼容旧任务：旧单切片资源保存的是未清洗正文，不清洗也能继续。
            accepted = {expected}
            if usable and not source.get("chunk_ids"):
                accepted.add(usable[0][1])
            if len(chunks) != len([item for item in chunk_ids if item]) or row.content.get("body") not in accepted:
                raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")

    async def _activities(self, db, run):
        return list((await db.execute(select(LearningActivity).where(LearningActivity.run_id == run.id,
                    LearningActivity.stu_id == run.stu_id).order_by(LearningActivity.position).execution_options(populate_existing=True))).scalars().all())

    async def _current(self, db, run):
        return next((a for a in await self._activities(db, run) if a.status in ("pending", "in_progress")), None)

    async def _command(self, db, student, run_id, kind, body):
        content = body.model_dump()
        if kind == 'create':
            for field in ('source', 'confirmed_goal'):
                if content.get(field) is None:
                    content.pop(field, None)
            if content.get("planning_mode") == "agent":
                content.pop("planning_mode", None)
        # 新的可选前文不能改变历史独立提问的命令指纹。
        if kind.startswith('tutor:') and content.get('reply_to_id') is None:
            content.pop('reply_to_id', None)
        fingerprint = digest(dict(run_id=run_id, kind=kind, body=content))
        existing = await db.get(LearningCommand, (student, body.request_id))
        if existing and (existing.payload_hash != fingerprint or existing.kind != kind):
            raise HTTPException(409, "请求标识已用于其他操作，请勿改写重试内容")
        return existing, fingerprint

    def _save_command(self, db, student, run, kind, body, fingerprint, **result):
        db.add(LearningCommand(stu_id=student, request_id=body.request_id, run_id=run.id,
                               kind=kind, payload_hash=fingerprint, result=result))

    def _version(self, run, expected):
        if run.version != expected:
            raise HTTPException(409, "任务已有更新，请读取最新状态再操作")

    async def _owned_activity(self, db, student, activity_id):
        activity = (await db.execute(select(LearningActivity).where(LearningActivity.id == activity_id,
                     LearningActivity.stu_id == student))).scalars().first()
        if activity is None:
            raise HTTPException(404, "活动不存在")
        return activity

    async def _activity_command(self, db, student, activity_id, kind, body):
        await self._lock_student(db, student)
        activity = await self._owned_activity(db, student, activity_id)
        run = await self._run(db, student, activity.run_id, True)
        prior, fingerprint = await self._command(db, student, run.id, kind + ":" + activity_id, body)
        if prior:
            return run, activity, prior, fingerprint
        self._version(run, body.expected_version)
        current = await self._current(db, run)
        if run.status != "active" or current is None or current.id != activity.id:
            raise HTTPException(409, "当前不是此活动的执行时点")
        await self._catalog(db, run)
        return run, activity, prior, fingerprint

    async def _attempt(self, db, student, attempt_id, lock=False):
        # 分阶段提交释放行锁后，其他请求可能已完成回补；必须覆盖本会话旧的 graded 缓存。
        query = select(LearningAttempt).where(LearningAttempt.id == attempt_id, LearningAttempt.stu_id == student).execution_options(populate_existing=True)
        attempt = (await db.execute(query.with_for_update() if lock else query)).scalars().first()
        if attempt is None:
            raise HTTPException(404, "作答尝试不存在")
        run = await self._run(db, student, attempt.run_id, lock)
        activity = await db.get(LearningActivity, attempt.activity_id)
        return attempt, run, activity

    @staticmethod
    def _is_general(run):
        return run.scope.startswith("node:") or (
            (run.planning_input or {}).get("model_input", {}).get("schema_version") == "learning-general.v0.1"
        )
