"""在同一课程对话中读取讲解、错题与正式任务，并按真实权限分配请求。"""
import re
import unicodedata
from datetime import datetime, timezone
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.models.learning_run import (LearningAttempt, LearningCoachingTurn, LearningDiscussionTurn, LearningRun,
                                     LearningWorkspaceContext)
from app.models.learning_receipt import LearningReceipt
from app.schemas.learning_assistant import AskLearningAssistant
from app.services.learning_assistant_service import LearningAssistantService, bind_scope
from app.schemas.learning_drawing import ResolveDrawing
from app.schemas.learning_goal import StartGoalSession
from app.services.learning_chapter_service import ACTIVE_RUN_STATUSES
from app.services.learning_drawing_service import LearningDrawingService
from app.services.learning_goal_focus import METHOD_NAMES, READING_ONLY_METHODS
from app.services.learning_goal_service import LearningGoalService
from app.services.learning_problem_answer import answer_problem
from app.services.learning_receipt_coaching import REPAIR_ANSWER, CoachingMessage, ReceiptCoaching
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_workspace_checkpoint import CheckpointTurn, WorkspaceCheckpoint
from app.services.learning_workspace_discussion import DiscussionMessage, WorkspaceDiscussion
from app.services.learning_workspace_formal import WorkspaceFormal
from app.services.learning_workspace_sections import course_index, visible_sources

_DRAW = re.compile(r"画|绘制|画到|演示|演算|看图")
_EDGE = re.compile(r"[A-Za-z]\s*[-–—~至到]\s*[A-Za-z]")
_STEPS = re.compile(r"^核对步骤\s|核对.{0,8}步骤|第\s*\d+\s*(?:步|次)[\s\S]{0,60}?(?:队列|栈|front|rear|count|已访问)", re.I)
_REVISE = re.compile(r"^(?:更正|纠正|改成|改为|重新按|沿用)|记录(?:不变|照旧)|(?:顺序|起点|容量)改为")
_RECEIPT = re.compile(r"错因|为什么错|哪里错|错在哪|哪(?:一)?步|原题|这[道一]?题|本题|这次作答|变式|变体|补练|怎么推|提示|(?:给我|再给|再来|出|练)(?:我|一)?(?:道|个)(?:新)?(?:练习)?题")
_FORMAL = re.compile(r"^(?:(?:请|我想|想要|我要|带我|帮我|让我)\s*){0,2}(?:正式学|正式练|开始学|复习|学习|阅读|独立验证)")
_ALGORITHM = {"bfs_marking": "bfs", "inorder": "tree_inorder"}


class WorkspaceAssistant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section_uid: str = Field(min_length=1, max_length=160)
    previous_probe: UUID | None = None


class WorkspaceAssistantLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_id: UUID


class WorkspaceMessage(DiscussionMessage):
    run_id: str | None = Field(default=None, min_length=1, max_length=64)
    attempt_id: str | None = Field(default=None, min_length=1, max_length=64)
    activity_id: str | None = Field(default=None, min_length=1, max_length=64)
    coaching_preview_id: UUID | None = None
    assistant: WorkspaceAssistant | None = None


class WorkspaceTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: int = Field(gt=0, lt=2**63, strict=True)
    turn_id: UUID


def _public_artifact(artifact):
    if artifact["type"] != "problem_answer":
        return {**artifact}
    return {**artifact, "result": {key: value for key, value in artifact["result"].items() if not key.startswith("_")}}


def _latest_problem(artifacts, run_id):
    last = next((item for item in reversed(artifacts) if item["run_id"] == run_id), None)
    if last and last["type"] == "problem_answer":
        return last
    return None


async def _intervening_turn(db, student, course, run_id, since):
    mark = datetime.fromisoformat(since).replace(tzinfo=None)
    discussion = await db.scalar(select(LearningDiscussionTurn.request_id).where(
        LearningDiscussionTurn.stu_id == student, LearningDiscussionTurn.course_id == course,
        LearningDiscussionTurn.created_at > mark,
    ).limit(1))
    if discussion or not run_id:
        return bool(discussion)
    return bool(await db.scalar(select(LearningCoachingTurn.request_id)
        .join(LearningAttempt, LearningAttempt.id == LearningCoachingTurn.attempt_id).where(
            LearningAttempt.stu_id == student, LearningAttempt.run_id == run_id,
            LearningCoachingTurn.created_at > mark,
        ).limit(1)))


class WorkspaceConversation:
    def __init__(self):
        self.control = LearningRunService()

    async def _access(self, db, student, course, run_id=None):
        await self.control._course(db, student, course)
        if run_id:
            run = await self.control._run(db, student, run_id)
            if run.course_id != course:
                raise HTTPException(404, "学习任务不属于该课程")
            return run
        return None

    async def _context(self, db, student, course, *, write=False):
        if write:
            await self.control._lock_student(db, student)
        record = await db.get(LearningWorkspaceContext, (student, course), populate_existing=True)
        if record is None and write:
            record = LearningWorkspaceContext(stu_id=student, course_id=course, artifacts=[])
            db.add(record)
        return record

    async def read(self, db, student, course, run_id):
        await self.control._lock_student(db, student)
        await self._access(db, student, course, run_id)
        try:
            await require_answer_tool_access(db, student)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            return {"discussion": [], "coaching": [], "artifacts": [], "focus": None, "restricted": True}
        context = await self._context(db, student, course)
        contextual_run = context.run_id if context else None
        if context and context.goal_session_id:
            bound = await db.scalar(select(LearningRun.id).where(
                LearningRun.stu_id == student, LearningRun.course_id == course,
                LearningRun.planning_input["confirmed_goal"]["session_id"].as_string() == context.goal_session_id,
            ).order_by(LearningRun.updated_at.desc()).limit(1))
            contextual_run = bound or contextual_run
        selected = run_id or contextual_run
        discussion = (await WorkspaceDiscussion().read(db, student, course))["turns"]
        coaching = (await ReceiptCoaching().read(db, student, selected))["turns"] if selected else []
        artifacts = [_public_artifact(item) for item in (context.artifacts or [])
                     if item["run_id"] in (None, selected)] if context else []
        for artifact in artifacts:
            if artifact["type"] == "assistant":
                try:
                    artifact["result"] = await self._assistant_result(db, student, artifact)
                except HTTPException as error:
                    if error.status_code != 409:
                        raise
                    return {"discussion": [], "coaching": [], "artifacts": [], "focus": None, "restricted": True}
        focus = ({"run_id": contextual_run, "attempt_id": context.attempt_id if contextual_run == context.run_id else None,
                  "goal_session_id": context.goal_session_id} if context else None)
        return {"discussion": discussion, "coaching": coaching, "artifacts": artifacts, "focus": focus, "restricted": False}

    async def reply(self, db, student, body):
        run = await self._access(db, student, body.course_id, body.run_id)
        await require_answer_tool_access(db, student)
        context = await self._context(db, student, body.course_id)
        request_id = str(body.request_id)
        artifacts = list(context.artifacts or []) if context else []
        prior = next((item for item in artifacts if item["id"] == request_id), None)
        if prior:
            if ((prior["message"], prior["run_id"]) != (body.message, body.run_id)
                    or prior.get("assistant") != (body.assistant.model_dump(mode="json") if body.assistant else None)):
                raise HTTPException(409, "请求标识已用于另一条消息。")
            if body.assistant:
                return await self._assistant_reply(db, student, body, prior)
            return {"kind": "artifact", "artifact": _public_artifact(prior)}
        if body.assistant:
            if body.preview_id or body.coaching_preview_id or body.attempt_id:
                raise HTTPException(422, "学情建议不能同时提交作答或自测选项。")
            binding = await bind_scope(db, student, body.course_id, body.assistant.section_uid)
            artifact = {"id": request_id, "type": "assistant", "run_id": body.run_id,
                        "message": body.message, "assistant": body.assistant.model_dump(mode="json"),
                        "created_at": now().replace(tzinfo=timezone.utc).isoformat(),
                        "result": {"id": request_id, "status": "running", "message": "正在核对学情建议的保存状态。",
                                   "course_id": body.course_id, "section_uid": binding["section_uid"],
                                   "section_name": binding["section_name"], "trace": [], "actions": [],
                                   "selected_action_id": None, "model_requests": 0, "tool_calls": 0}}
            # 先保存会话引用；断线后读取原回执，不自动重新调用模型。
            state = await self._context(db, student, body.course_id, write=True)
            existing = next((item for item in (state.artifacts or []) if item["id"] == request_id), None)
            if existing:
                if (existing["message"], existing["run_id"], existing.get("assistant")) != (
                        body.message, body.run_id, artifact["assistant"]):
                    raise HTTPException(409, "请求标识已用于另一条消息。")
                artifact = existing
            else:
                state.artifacts = [*(state.artifacts or []), artifact][-24:]
            await db.commit()
            return await self._assistant_reply(db, student, body, artifact)
        text = body.message
        recent = _latest_problem(artifacts, body.run_id)
        formal = _FORMAL.search(unicodedata.normalize("NFKC", text))
        problem = (None if formal or body.preview_id or body.coaching_preview_id
                   else answer_problem(text, recent["result"] if recent else None))
        drawing = _DRAW.search(text) and _EDGE.search(text)
        steps = [item["message"] for item in artifacts if item["type"] == "checkpoint" and item["run_id"] == body.run_id][-3:]
        if problem or drawing or _STEPS.search(text) or (steps and _REVISE.search(text)):
            if problem:
                kind, outcome = "problem_answer", problem
            elif drawing:
                kind = "drawing"
                outcome = (await LearningDrawingService().resolve(db, student, ResolveDrawing(
                    message=text, run_id=body.run_id, activity_id=body.activity_id))).model_dump(mode="json")
            else:
                kind = "checkpoint"
                outcome = await WorkspaceCheckpoint().run(db, student, CheckpointTurn(
                    course_id=body.course_id, run_id=body.run_id, message=text, history=steps,
                ))
            state = await self._context(db, student, body.course_id, write=True)
            await self._access(db, student, body.course_id, body.run_id)
            await require_answer_tool_access(db, student)
            existing = next((item for item in (state.artifacts or []) if item["id"] == request_id), None)
            if existing:
                if (existing["message"], existing["run_id"]) != (text, body.run_id):
                    raise HTTPException(409, "请求标识已用于另一条消息。")
                return {"kind": "artifact", "artifact": _public_artifact(existing)}
            if outcome.pop("_continued", False):
                latest = _latest_problem(state.artifacts or [], body.run_id)
                if (not latest or latest["id"] != recent["id"]
                        or await _intervening_turn(db, student, body.course_id, body.run_id, latest["created_at"])):
                    raise HTTPException(409, "已经切换过话题，请带上原题条件重发。")
            artifact = {"id": request_id, "type": kind,
                        "run_id": body.run_id, "message": text, "result": outcome,
                        "created_at": now().replace(tzinfo=timezone.utc).isoformat()}
            state.artifacts = [*(state.artifacts or []), artifact][-24:]
            await db.commit()
            return {"kind": "artifact", "artifact": _public_artifact(artifact)}
        if body.attempt_id and not body.preview_id and (_RECEIPT.search(text) or
                REPAIR_ANSWER.fullmatch(unicodedata.normalize("NFKC", text))):
            if not run:
                raise HTTPException(422, "请同时指定作答所属任务。")
            attempt = await db.get(LearningAttempt, body.attempt_id)
            if attempt is None or attempt.stu_id != student or attempt.run_id != run.id:
                raise HTTPException(404, "作答不属于该任务")
            # 回执、权限和对话写入由同一事务提交，断线重试沿用原请求。
            state = await self._context(db, student, body.course_id, write=True)
            state.run_id, state.attempt_id, state.goal_session_id = body.run_id, body.attempt_id, None
            reply = await ReceiptCoaching().reply(db, student, body.attempt_id, CoachingMessage(
                request_id=body.request_id, message=text),
                preview_id=str(body.coaching_preview_id) if body.coaching_preview_id else None)
            await db.commit()
            return {"kind": "coaching", "turn": reply}
        if not run and not body.preview_id and formal:
            return await self._start_goal(db, student, body.course_id, text, request_id)
        plan = (((run.planning_input or {}).get("confirmed_goal") or {}).get("plan") or {}) if run else {}
        scope = plan.get("scope") or {}
        context_section = " ".join(filter(None, (scope.get("section_name"), METHOD_NAMES.get(plan.get("method"))))) or None
        result = await WorkspaceDiscussion().reply(db, student, DiscussionMessage(
            course_id=body.course_id, message=text, request_id=body.request_id, preview_id=body.preview_id),
            context_section=context_section)
        return {"kind": "discussion" if result["handled"] else "unhandled", **result}

    async def _assistant_result(self, db, student, artifact):
        try:
            return await LearningAssistantService().read(db, student, artifact["id"])
        except HTTPException as error:
            if error.status_code != 404:
                raise
            return dict(artifact["result"], status="interrupted",
                        message="建议尚未保存，未确认的请求不会自动重发。可用原消息重试。")

    async def _assistant_reply(self, db, student, body, artifact):
        try:
            result = await LearningAssistantService().ask(db, student, AskLearningAssistant(
                request_id=str(body.request_id), course_id=body.course_id,
                section_uid=body.assistant.section_uid, question=body.message,
                previous_probe=str(body.assistant.previous_probe) if body.assistant.previous_probe else None,
            ))
        except HTTPException:
            await db.rollback()
            raise
        return {"kind": "artifact", "artifact": {**artifact, "result": result}}

    async def link_assistant(self, db, student, body):
        turn_id = str(body.turn_id)
        result = await LearningAssistantService().read(db, student, turn_id)
        await self._access(db, student, result["course_id"])
        await require_answer_tool_access(db, student)
        row = await db.get(LearningReceipt, (student, turn_id))
        state = await self._context(db, student, result["course_id"], write=True)
        artifact = next((item for item in (state.artifacts or []) if item["id"] == turn_id), None)
        if artifact and artifact["type"] != "assistant":
            raise HTTPException(409, "请求标识已用于另一条消息。")
        if artifact is None:
            artifact = {"id": turn_id, "type": "assistant", "run_id": None,
                        "message": row.context["question"], "result": result,
                        "assistant": {"section_uid": result["section_uid"], "previous_probe": None},
                        "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat()}
            state.artifacts = [*(state.artifacts or []), artifact][-24:]
        await db.commit()
        return {**artifact, "result": result}

    async def _start_goal(self, db, student, course, goal, request_id):
        await db.rollback()
        target = await LearningGoalService().start_session(db, student, StartGoalSession(
            course_id=course, goal=goal, request_id=request_id,
        ))
        context = await self._context(db, student, course, write=True)
        await require_answer_tool_access(db, student)
        context.goal_session_id, context.run_id, context.attempt_id = target.id, None, None
        await db.commit()
        return {"kind": "goal", "goal_session": target}

    async def transition(self, db, student, body):
        course = await self.control._course(db, student, body.course_id)
        await require_answer_tool_access(db, student)
        turn_id = str(body.turn_id)
        turn = await db.get(LearningDiscussionTurn, (student, body.course_id, turn_id))
        if not turn:
            raise HTTPException(404, "找不到可转入正式学习的对话")
        topic = turn.result["topic"]
        if topic in _ALGORITHM:
            proposal = await WorkspaceFormal().proposal(db, student, body.course_id, _ALGORITHM[topic])
        else:
            proposal = await self._section_proposal(db, student, course, turn.result)
        if proposal["kind"] == "resume":
            context = await self._context(db, student, body.course_id, write=True)
            await require_answer_tool_access(db, student)
            await self._access(db, student, body.course_id, proposal["run_id"])
            context.run_id, context.attempt_id, context.goal_session_id = proposal["run_id"], None, None
            await db.commit()
            return {"kind": "resume", "run_id": proposal["run_id"]}
        request_id = str(uuid5(NAMESPACE_URL, f"workspace-goal:{student}:{body.course_id}:{turn_id}"))
        return await self._start_goal(db, student, body.course_id, proposal["goal"], request_id)

    async def _section_proposal(self, db, student, course, result):
        section = result.get("section")
        if not section or section["focus"]:
            raise HTTPException(404, "找不到可转入正式学习的对话")
        index = await course_index(db, course.course_id)
        node = index.sections.get(section["name"])
        if not node or node.get("uid") != section["uid"]:
            raise HTTPException(409, "课程小节已变更，请重新选择小节。")
        if not await visible_sources(db, course, student, {result["source"]["chunk_id"]}):
            raise HTTPException(409, "这条讲解的教材来源已不可访问。")
        anchor = LearningRun.planning_input["goal_capability"]
        method = section["method"]
        run = await db.scalar(select(LearningRun).where(
            LearningRun.stu_id == student, LearningRun.course_id == course.course_id,
            LearningRun.status.in_(ACTIVE_RUN_STATUSES),
            anchor["section_uid"].as_string() == section["uid"],
            func.coalesce(anchor["method"].as_string(), "") == method,
            anchor["capability_id"].as_string() == result["_capability_id"],
        ).order_by(LearningRun.updated_at.desc()).limit(1))
        if run:
            await self.control._catalog(db, run)
            return {"kind": "resume", "run_id": run.id}
        title = (f"{section['name'].split(maxsplit=1)[0]} {METHOD_NAMES[method]}" if method else section["name"])
        action = "阅读" if method in READING_ONLY_METHODS else "复习"
        return {"kind": "confirm_goal", "goal": action + " " + title}
