"""P3 会话、作用域、回合受理与事件写入。"""
from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from app.core.execution_site import dispatch, site
from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit, reset_session_after_error
from app.models.kg_graph import KgGraph
from app.models.learning_run import LearningRun, LearningWorkspaceContext
from app.models.teaching_runtime import LearningConversation, LearningEvent, LearningExecution, LearningTurn
from app.schemas.teaching_runtime import (
    AcceptRuntimeTurn,
    CreateRuntimeConversation,
    RuntimeConversation,
    RuntimeTurnAccepted,
    UpdateRuntimeConversation,
)
from app.services.teaching_runtime.capabilities import (
    CapabilityError,
    normalize_capability,
)
from app.services.teaching_runtime.contracts import (
    ErrorCode,
    TurnStatus,
)
from app.services.learning_run_service import LearningRunService
from app.services.learning_reading_guide import reading_focus, reading_guide
from app.services.teaching_runtime.lesson import entity_exists, frame_exists
from app.services.teaching_runtime.p3.common import (
    ConversationContext,
    TurnCancelled,
    canonical_hash,
    problem,
    utcnow,
)


logger = logging.getLogger(__name__)


class SessionMixin:
    async def _course(self, student: int, course_id: int):
        return await LearningRunService()._course(self.db, student, course_id)

    async def _conversation(self, student: int, conversation_id: str, *, lock: bool = False) -> LearningConversation:
        query = select(LearningConversation).where(
            LearningConversation.id == conversation_id,
            LearningConversation.stu_id == student,
        )
        if lock:
            query = query.with_for_update()
        row = (await self.db.execute(query)).scalar_one_or_none()
        if row is None:
            raise problem(404, ErrorCode.NOT_FOUND, "对话不存在")
        return row

    async def _resolve_context(
        self, student: int, course_id: int | None, conversation_id: str | None, *, lock: bool
    ) -> ConversationContext:
        if conversation_id and conversation_id.startswith("chat-"):
            context = await self._conversation(student, conversation_id, lock=lock)
            if course_id is not None and int(context.course_id) != course_id:
                raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 与 course_id 不一致")
            await self._course(student, int(context.course_id))
            return context
        if conversation_id:
            parsed = self.parse_conversation(conversation_id, student)
            if course_id is not None and parsed != course_id:
                raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 与 course_id 不一致")
            course_id = parsed
        if course_id is None:
            raise problem(422, ErrorCode.INPUT_INVALID, "请提供课程或对话标识")
        await self._course(student, course_id)
        return await self._context(student, course_id, lock=lock)

    async def _turn_context(self, turn: LearningTurn, *, lock: bool = True) -> ConversationContext:
        if turn.conversation_id.startswith("chat-"):
            return await self._conversation(int(turn.stu_id), turn.conversation_id, lock=lock)
        return await self._context(int(turn.stu_id), self._course_id(turn), lock=lock)

    async def create_conversation(self, student: int, body: CreateRuntimeConversation) -> RuntimeConversation:
        await self._course(student, body.course_id)
        row = LearningConversation(
            id=f"chat-{uuid4().hex}", stu_id=student, course_id=body.course_id, title=body.title,
        )
        self.db.add(row)
        await self.db.flush()
        result = RuntimeConversation.model_validate(row)
        await checkpoint_or_commit(self.db)
        return result

    async def list_conversations(
        self, student: int, course_id: int, *, query: str = "", include_archived: bool = False,
        limit: int = 30, offset: int = 0,
    ) -> list[RuntimeConversation]:
        await self._course(student, course_id)
        statement = select(LearningConversation).where(
            LearningConversation.stu_id == student, LearningConversation.course_id == course_id,
        )
        if not include_archived:
            statement = statement.where(LearningConversation.archived_at.is_(None))
        if term := query.strip():
            message_match = select(LearningTurn.id).where(
                LearningTurn.conversation_id == LearningConversation.id,
                LearningTurn.stu_id == student, LearningTurn.deleted_at.is_(None),
                LearningTurn.input["message"].as_string().icontains(term, autoescape=True),
            ).exists()
            statement = statement.where(or_(
                LearningConversation.title.icontains(term, autoescape=True), message_match,
            ))
        rows = await self.db.scalars(statement.order_by(
            LearningConversation.updated_at.desc(), LearningConversation.id,
        ).limit(limit).offset(offset))
        return [RuntimeConversation.model_validate(row) for row in rows]

    async def read_conversation(self, student: int, conversation_id: str) -> RuntimeConversation:
        row = await self._conversation(student, conversation_id)
        await self._course(student, int(row.course_id))
        return RuntimeConversation.model_validate(row)

    async def update_conversation(
        self, student: int, conversation_id: str, body: UpdateRuntimeConversation,
    ) -> RuntimeConversation:
        row = await self._conversation(student, conversation_id, lock=True)
        await self._course(student, int(row.course_id))
        if body.title is not None:
            row.title = body.title
        if body.archived is not None:
            row.archived_at = (row.archived_at or utcnow()) if body.archived else None
        await self.db.flush()
        await self.db.refresh(row)
        result = RuntimeConversation.model_validate(row)
        await checkpoint_or_commit(self.db)
        return result

    @staticmethod
    def _require_open_conversation(context: ConversationContext) -> None:
        if isinstance(context, LearningConversation) and context.archived_at is not None:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "请先恢复已归档的对话")

    async def _context(self, student: int, course_id: int, *, lock: bool = True) -> LearningWorkspaceContext:
        query = select(LearningWorkspaceContext).where(
            LearningWorkspaceContext.stu_id == student,
            LearningWorkspaceContext.course_id == course_id,
        )
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        row = (await self.db.execute(query)).scalars().first()
        if row is not None:
            return row
        row = LearningWorkspaceContext(stu_id=student, course_id=course_id, artifacts=[])
        self.db.add(row)
        try:
            await self.db.flush()
        except IntegrityError:
            await reset_session_after_error(self.db)
            query = select(LearningWorkspaceContext).where(
                LearningWorkspaceContext.stu_id == student,
                LearningWorkspaceContext.course_id == course_id,
            )
            # 并发首次创建同一会话时，败者必须重新加锁，不能拿着无锁行继续分配事件序号。
            if lock and self.db.get_bind().dialect.name != "sqlite":
                query = query.with_for_update()
            row = (await self.db.execute(query)).scalars().first()
            if row is None:
                raise
        return row

    async def _turn(self, student: int, turn_id: str, *, lock: bool = False) -> LearningTurn:
        query = select(LearningTurn).where(
            LearningTurn.id == turn_id,
            LearningTurn.stu_id == student,
            LearningTurn.deleted_at.is_(None),
        )
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        turn = (await self.db.execute(query)).scalars().first()
        if turn is None:
            raise problem(404, ErrorCode.NOT_FOUND, "运行回合不存在或已删除")
        return turn

    async def _execution(self, student: int, execution_id: str, *, lock: bool = False) -> tuple[LearningExecution, LearningTurn]:
        query = select(LearningExecution).where(LearningExecution.id == execution_id)
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        execution = (await self.db.execute(query)).scalars().first()
        if execution is None:
            raise problem(404, ErrorCode.NOT_FOUND, "执行尝试不存在")
        turn = await self._turn(student, execution.turn_id, lock=lock)
        return execution, turn

    async def _next_seq(self, context: ConversationContext) -> int:
        """原子分配会话事件序号。

        PostgreSQL 用单条 UPDATE ... RETURNING 串行化并发行；SQLite 单元测试
        仍走进程内递增。不能只读 ORM 字段再加一，否则并发首次受理会撞
        `uq_learning_event_seq`。
        """
        if self.db.get_bind().dialect.name == "sqlite":
            context.last_event_seq = int(context.last_event_seq or 0) + 1
            return context.last_event_seq
        if isinstance(context, LearningConversation):
            statement = update(LearningConversation).where(LearningConversation.id == context.id)
            sequence = LearningConversation.last_event_seq
        else:
            statement = update(LearningWorkspaceContext).where(
                LearningWorkspaceContext.stu_id == context.stu_id,
                LearningWorkspaceContext.course_id == context.course_id,
            )
            sequence = LearningWorkspaceContext.last_event_seq
        result = await self.db.execute(statement.values(
            last_event_seq=sequence + 1, updated_at=utcnow(),
        ).returning(sequence))
        value = int(result.scalar_one())
        context.last_event_seq = value
        return value

    async def _event(
        self,
        turn: LearningTurn,
        event_type: str,
        data: dict[str, Any] | None = None,
        *,
        execution_id: str | None = None,
        context: ConversationContext | None = None,
        commit: bool = True,
    ) -> int:
        if turn.deleted_at is not None:
            raise TurnCancelled("回合已删除")
        # 运行期事件也纳入执行权检查；取消收尾本身允许写“late_result_ignored”。
        if self._run_guard and self._run_guard[0] == turn.id and not turn.cancel_requested:
            _, generation, owner, execution_id = self._run_guard
            await self._ensure_execution_right(
                turn, generation, owner=owner, execution_id=execution_id or None,
            )
        context = context or await self._turn_context(turn)
        seq = await self._next_seq(context)
        if event_type == "turn_accepted":
            data = {**(data or {}), "accepted_at_site": turn.execution_site}
        audit = dispatch.get()
        if audit and audit.turn_id == turn.id and audit.calls:
            completed = [c for c in audit.calls if "duration_ms" in c]
            if completed:
                data = {**(data or {}), "agent_calls": completed}
                audit.calls = [c for c in audit.calls if "duration_ms" not in c]
        event = LearningEvent(
            id=f"evt-{uuid4().hex[:20]}",
            stu_id=turn.stu_id,
            conversation_id=turn.conversation_id,
            turn_id=turn.id,
            execution_id=execution_id or turn.execution_id,
            seq=seq,
            type=event_type,
            payload=data or {},
            created_at=utcnow(),
            published_at=utcnow(),
        )
        self.db.add(event)
        turn.last_event_seq = max(int(turn.last_event_seq or 0), seq)
        if commit:
            await checkpoint_or_commit(self.db)
        return seq

    @staticmethod
    def _course_id(turn: LearningTurn) -> int:
        if turn.conversation_id.startswith("chat-"):
            return int(turn.input["course_id"])
        try:
            return int(turn.conversation_id.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            raise problem(409, ErrorCode.INTERNAL, "会话课程标识损坏") from None

    async def _validated_task_context(
        self, student: int, course_id: int, body: AcceptRuntimeTurn,
    ) -> tuple[dict[str, Any], bool]:
        """校验前端带入的 run/section，返回权威任务上下文。

        兼容旧客户端：完全没有传 run_id/section_uid 时不改变旧行为；显式传 null
        表示“当前没有任务”，由 P4 在切换时清理旧教学状态。
        """
        provided = bool({"run_id", "section_uid"} & set(body.model_fields_set))
        if not provided:
            return {}, False
        run_id = (body.run_id or "").strip()
        section_uid = (body.section_uid or "").strip()
        if not run_id:
            if section_uid:
                raise problem(422, ErrorCode.INPUT_INVALID, "section_uid 需要同时提供 run_id")
            return {}, True
        run = await self.db.get(LearningRun, run_id)
        if run is None or int(run.stu_id) != int(student) or int(run.course_id) != int(course_id):
            raise problem(404, ErrorCode.NOT_FOUND, "学习任务不存在或不属于当前学生")
        actual_section = ""
        if str(run.scope or "").startswith("node:"):
            actual_section = str(run.scope)[5:]
        if not actual_section:
            actual_section = str(run.node_uid or "")
        if section_uid and actual_section and section_uid != actual_section:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "section_uid 与当前学习任务不一致")
        context = {
            "run_id": str(run.id),
            "section_uid": section_uid or actual_section,
            "goal": str(run.goal or ""),
            "status": str(run.status or ""),
        }
        if method := (run.planning_input or {}).get("general_method"):
            context["method"] = str(method)
        if focus := body.reading_focus:
            control = LearningRunService()
            activity = await control._current(self.db, run)
            if (run.status != "active" or activity is None or activity.id != focus.activity_id
                    or activity.stu_id != student or activity.mode != "learn" or activity.status != "in_progress"):
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "当前阅读位置已变化，请重新选择")
            resource = await control._resource(self.db, run, activity)
            selected = reading_focus(reading_guide(run, resource), focus.focus_id) if resource.kind == "material" else None
            if selected is None:
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "阅读段落或演示已更新，请重新选择")
            context["reading_focus"] = {**focus.model_dump(), "label": selected[0], "excerpt": selected[1]}
        return context, True

    async def _validated_visual_focus(self, student: int, course_id: int, conversation_id: str,
                                      focus, next_revision: int) -> dict:
        """回读本人回合与产物；只接受当前会话中仍可见的图和步骤。"""
        data = focus.model_dump(mode="json", exclude_none=True)
        prior = None
        if focus.base_turn_id:
            prior = await self.db.scalar(select(LearningTurn).where(
                LearningTurn.id == focus.base_turn_id,
                LearningTurn.stu_id == student,
                LearningTurn.conversation_id == conversation_id,
                LearningTurn.status == "finished",
                LearningTurn.revision < next_revision,
                LearningTurn.deleted_at.is_(None),
            ))
            if prior is None:
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "引用的教学回合已变化，请刷新后重试")
        if focus.artifact_id:
            if prior is None:
                raise problem(422, ErrorCode.INPUT_INVALID, "引用图产物需要同时提供 base_turn_id")
            artifacts = (prior.result or {}).get("artifacts") or []
            artifact = next((item for item in artifacts
                             if item.get("artifact_id") == focus.artifact_id), None)
            if artifact is None or artifact.get("status") != "validated" \
                    or artifact.get("type") not in ("simulate_example", "example_comparison"):
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "引用的图产物已不可用")
            if focus.frame_id and not frame_exists(artifact, focus.frame_id):
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "引用的步骤已变化，请重新选择")
            if focus.entity_ids and not entity_exists(artifact, focus.entity_ids):
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "引用的元素不在该图中，请重新选择")
            case = (artifact.get("data") or {}).get("after") \
                if artifact.get("type") == "example_comparison" else (artifact.get("data") or {})
            data["artifact_type"] = artifact.get("type")
            if algorithm := (case or {}).get("algorithm"):
                data["algorithm"] = str(algorithm)[:40]
        if focus.node_id:
            course = await self._course(student, course_id)
            graph = await self.db.get(KgGraph, int(course.kg_id)) if course and course.kg_id else None
            if graph is None or graph.graph_name != focus.graph_name or graph.status != "completed":
                raise problem(404, ErrorCode.NOT_FOUND, "当前课程没有该知识图谱")
        return data

    async def accept_turn(self, student: int, body: AcceptRuntimeTurn) -> RuntimeTurnAccepted:
        if body.command is not None and body.command.kind == "formal" \
                and not settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
            raise problem(403, ErrorCode.WRITE_NOT_ENABLED,
                          "正式命令适配未启用；当前只允许只读教学动作")
        context = await self._resolve_context(student, body.course_id, body.conversation_id, lock=True)
        course_id = int(context.course_id)
        conversation_id = context.id if isinstance(context, LearningConversation) else self.conversation_id(student, course_id)

        # 能力在受理时收口：显式值必须命中注册表；auto 留给 P4 轻量路由；
        # 旧客户端省略字段时按 tutor 兼容，不能拿关键词猜练习/演示。
        requested_capability = body.capability
        if not settings.TEACHING_RUNTIME_CAPABILITIES_ENABLED:
            capability, capability_source = "tutor", "disabled"
        elif requested_capability is None or not requested_capability.strip():
            # 正式命令归 task；普通消息默认 tutor，保持旧客户端兼容。
            capability = "task" if (body.command is not None and body.command.kind == "formal") else "tutor"
            capability_source = "default"
        else:
            try:
                capability = normalize_capability(requested_capability)
            except CapabilityError as exc:
                raise problem(422, ErrorCode.CAPABILITY_UNKNOWN, str(exc)) from None
            capability_source = "auto" if capability == "auto" else "explicit"

        payload = body.model_dump(mode="json")
        if body.material is None:
            payload.pop("material", None)
        if body.reading_focus is None:
            payload.pop("reading_focus", None)
        if body.visual_focus is None:
            payload.pop("visual_focus", None)
        payload["course_id"] = course_id
        payload["capability"] = capability
        payload["capability_source"] = capability_source
        digest = canonical_hash(payload)
        # P8：只记录实际运行版本，不进入幂等哈希；历史回合缺省按 P3 兼容。
        payload["_runtime_version"] = self.runtime_version
        existing = (await self.db.execute(
            select(LearningTurn).where(
                LearningTurn.stu_id == student,
                LearningTurn.conversation_id == conversation_id,
                LearningTurn.request_id == body.request_id,
            )
        )).scalars().first()
        if existing is not None:
            if existing.execution_site and existing.execution_site != site():
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "请求已由另一个入口受理")
            if existing.deleted_at is not None:
                raise problem(404, ErrorCode.NOT_FOUND, "请求对应的回合已删除")
            if existing.payload_hash != digest:
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "同一请求标识对应了不同输入")
            return RuntimeTurnAccepted(
                conversation_id=existing.conversation_id,
                turn_id=existing.id,
                status=TurnStatus(existing.status),
                capability=str((existing.input or {}).get("capability") or "tutor"),
                revision=int(existing.revision or 0),
                last_event_seq=int(existing.last_event_seq or 0),
                idempotent=True,
            )

        self._require_open_conversation(context)
        if body.expected_revision is not None and int(context.revision or 0) != body.expected_revision:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "会话版本已变化，请刷新后重试")
        if body.expected_teaching_version is not None and int(context.teaching_version or 0) != body.expected_teaching_version:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "教学状态版本已变化，请刷新后重试")
        task_context, task_context_provided = await self._validated_task_context(student, course_id, body)
        payload["task_context"] = task_context
        payload["task_context_provided"] = task_context_provided
        if body.visual_focus is not None:
            payload["visual_focus"] = await self._validated_visual_focus(
                student, course_id, conversation_id, body.visual_focus, int(context.revision or 0) + 1,
            )
        if body.material is not None:
            payload["display_message"] = f"{body.message}\n\n附件：{body.material.name}"
        if focus := task_context.get("reading_focus"):
            payload["display_message"] = f"{body.message}\n\n引用：{focus['label']}"
        if isinstance(context, LearningConversation) and not context.revision and context.title == "新对话":
            context.title = " ".join(body.message.split())[:60] or context.title

        turn = LearningTurn(
            execution_site=site(),
            id=f"turn-{uuid4().hex[:24]}",
            stu_id=student,
            conversation_id=conversation_id,
            request_id=body.request_id,
            payload_hash=digest,
            kind=(body.command.kind if body.command else "message"),
            status=TurnStatus.ACCEPTED.value,
            revision=int(context.revision or 0) + 1,
            generation=0,
            input=payload,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        context.revision = turn.revision
        self.db.add(turn)
        try:
            await self.db.flush()
        except IntegrityError:
            await reset_session_after_error(self.db)
            existing = (await self.db.execute(
                select(LearningTurn).where(
                    LearningTurn.stu_id == student,
                    LearningTurn.conversation_id == conversation_id,
                    LearningTurn.request_id == body.request_id,
                )
            )).scalars().first()
            if existing is None:
                raise
            if existing.execution_site and existing.execution_site != site():
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "请求已由另一个入口受理") from None
            if existing.payload_hash != digest:
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "同一请求标识对应了不同输入") from None
            return RuntimeTurnAccepted(
                conversation_id=existing.conversation_id, turn_id=existing.id,
                status=TurnStatus(existing.status),
                capability=str((existing.input or {}).get("capability") or "tutor"),
                revision=int(existing.revision or 0),
                last_event_seq=int(existing.last_event_seq or 0), idempotent=True,
            )
        await self._event(
            turn, "turn_accepted",
            {"kind": turn.kind, "message": body.message[:400], "command": turn.kind,
             "capability": capability, "capability_source": capability_source,
             "run_id": task_context.get("run_id"), "section_uid": task_context.get("section_uid")},
            context=context, commit=False,
        )
        await self._event(
            turn, "capability_selected",
            {"capability": capability, "source": capability_source,
             "label": capability if capability != "auto" else "自动"},
            context=context, commit=False,
        )
        await checkpoint_or_commit(self.db)
        return RuntimeTurnAccepted(
            conversation_id=conversation_id,
            turn_id=turn.id,
            status=TurnStatus.ACCEPTED,
            capability=capability,
            revision=turn.revision,
            last_event_seq=turn.last_event_seq,
        )
