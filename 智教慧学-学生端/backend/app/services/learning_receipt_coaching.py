"""按本人已提交的回执复算错因，并保存可恢复的对话。"""
from app.core.unit_of_work import commit_or_flush
import re
import unicodedata
from datetime import timezone
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.models.learning_run import LearningAttempt, LearningCoachingTurn, LearningResource
from app.services.learning_checkpoint_coaching import checkpoint_issue, checkpoint_method, checkpoint_preview
from app.services.learning_preview_exposure import preview_signature, record_preview_exposure
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_traversal_diagnosis import (
    TREE_ORDERS, traversal_comparison, traversal_family, traversal_preview,
)


MAX_TURNS = 12
_PREVIEW = re.compile(r"变式|变体|补练|举个例|(?:再来|再给|给我|出|来|练|换)(?:我|一)?(?:道|个)(?:新)?(?:练习)?题")
_ORIGINAL = re.compile(r"原题|刚才(?:那道|做错)|原来的题")
_EXPLAIN = re.compile(r"为什么|哪里错|哪一步|错因|怎么|如何|提示|讲|分析|解释|不懂|继续")
_NO_PREVIEW = re.compile(r"(?:别|不用|不要|先不|暂不).{0,6}(?:变式|变体|补练|出题|练习)")
_PREVIEW_ANSWER = re.compile(r"^变式(?:我)?选\s*([A-D])[。！! ]*$", re.IGNORECASE)
REPAIR_ANSWER = re.compile(r"^(?:修正填|修正为|我改为)\s*(-?[0-9]{1,8})[。！! ]*$")


class CoachingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def _turn(row):
    return {"id": f"{row.attempt_id}:{row.request_id}", "attempt_id": row.attempt_id, "message": row.message,
            "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
            **{key: value for key, value in row.result.items() if not key.startswith("_")}}


def _explain(content, family, selected, position):
    if family == "tree":
        return (
            f"你的中序序列到第 {position} 个位置首次和题面复算不一致。"
            "递归中序要先走完当前节点的左子树，返回后才访问当前节点，接着走右子树。"
            "先回到最后一个已确认的位置，检查当时应沿左孩子下降，还是从已遍历的左子树返回。"
        )
    exercise = content.get("external_exercise") or {}
    form = exercise.get("form", "visit_order")
    if form == "next_vertex":
        visited = "、".join(exercise["visited"])
        return (f"题面已访问 {visited} 并处理完它们的邻点。你选了 {selected[0]}，"
                "但它不是此时的队首。先划掉已出队的点，再把新发现的邻点按题面顺序接到队尾。")
    field = "队列从队首数" if form == "queue_state" else "访问序列中"
    return (f"你写的{field}第 {position} 个位置首次和题面复算不一致。"
            "从最后一个一致的位置继续，按先进先出处理，新发现的顶点入队时标记。")


def _coaching_basis(content, attempt):
    method = checkpoint_method(content)
    if method == "tree_order":
        instance = content["source"]["instance"]
        tree_method = TREE_ORDERS[instance["mode"]][0]
        issue = checkpoint_issue(content, attempt.answer)
        if instance.get("ask") == "kth":
            if issue is None:
                raise ValueError("缺少可用的检查值")
            # 局部题只提交一个结点，回执的“首个差异位置”固定为第 1 项；
            # 具体是遍历序列第几个结点放在 checkpoint 标签里。
            evidence = {"selected": [issue.selected], "position": 1,
                        "method": tree_method, "checkpoint": issue.label,
                        "observation": issue.observation}
            return evidence, issue.observation + issue.hint + \
                "回执只保留提交结果，可以定位序列偏差，无法确认当时是怎样推导的。", issue
        selected, _, difference = traversal_comparison(
            content, attempt.answer, content["question_answer"])
        if difference is None or not selected:
            raise ValueError("回执没有可定位的差异")
        evidence = {"selected": selected, "position": difference, "method": tree_method}
        reply = _explain(content, "tree", selected, difference) + \
            "回执只保留提交结果，可以定位序列偏差，无法确认当时是怎样推导的。"
        return evidence, reply, None
    if method:
        issue = checkpoint_issue(content, attempt.answer)
        if issue is None:
            raise ValueError("缺少可用的检查值")
        evidence = {"selected": [issue.selected], "position": issue.position, "method": method,
                    "checkpoint": issue.label, "observation": issue.observation}
        return evidence, issue.observation + issue.hint, issue
    family = traversal_family(content)
    if family != "bfs" and (family != "tree" or content["source"]["instance"]["mode"] != "in"):
        raise HTTPException(409, "此回执请使用原有作答讲解入口。")
    selected, _, difference = traversal_comparison(content, attempt.answer, content["question_answer"])
    if difference is None or not selected:
        raise ValueError("回执没有可定位的差异")
    evidence = {"selected": selected, "position": difference, "method": "bfs" if family == "bfs" else "inorder"}
    reply = _explain(content, family, selected, difference) + "回执只保留提交结果，可以定位序列偏差，无法确认当时是怎样推导的。"
    return evidence, reply, None


class ReceiptCoaching:
    def __init__(self):
        self.control = LearningRunService()

    async def read(self, db, student, run_id):
        await self.control._lock_student(db, student)
        await self.control._run(db, student, run_id)
        await require_answer_tool_access(db, student)
        records = (await db.execute(select(LearningCoachingTurn)
            .join(LearningAttempt, LearningAttempt.id == LearningCoachingTurn.attempt_id)
            .join(LearningResource, LearningResource.id == LearningAttempt.resource_id)
            .where(LearningAttempt.run_id == run_id, LearningAttempt.stu_id == student,
                   LearningAttempt.status == "synced", LearningResource.reviewed.is_(True),
                   LearningAttempt.resource_version == LearningResource.version)
            .order_by(LearningCoachingTurn.created_at.desc(), LearningCoachingTurn.position.desc(),
                      LearningCoachingTurn.attempt_id)
            .limit(48))).scalars().all()
        return {"turns": [_turn(record) for record in reversed(records)]}

    async def reply(self, db, student, attempt_id, body, preview_id=None):
        # 复用学生锁，与进入独立题、提交和删除任务使用相同的串行顺序。
        await self.control._lock_student(db, student)
        attempt, run, activity = await self.control._attempt(db, student, attempt_id, True)
        await require_answer_tool_access(db, student)
        if attempt.status != "synced" or not attempt.submitted_at or attempt.correct is not False:
            raise HTTPException(409, "请打开本人已提交的错题回执再分析。")
        resource = await self.control._resource(db, run, activity)
        if resource.id != attempt.resource_id or resource.version != attempt.resource_version:
            raise HTTPException(409, "题面版本已变化，请重新打开作答回执。")
        content = resource.content or {}
        request_id = str(body.request_id)
        existing = await db.get(LearningCoachingTurn, (attempt_id, request_id))
        if existing is not None:
            if existing.message != body.message or existing.result.get("_input_preview") != preview_id:
                raise HTTPException(409, "请求标识已用于另一条消息。")
            return _turn(existing)

        previous = (await db.execute(select(LearningCoachingTurn).where(LearningCoachingTurn.attempt_id == attempt_id)
                          .order_by(LearningCoachingTurn.position.desc()).limit(1))).scalars().first()
        position = previous.position + 1 if previous else 1
        if position > MAX_TURNS:
            raise HTTPException(409, "这道题的对话已达到 12 轮。可以回看记录或继续当前安排。")
        try:
            evidence, explanation, issue = _coaching_basis(content, attempt)
        except (KeyError, AttributeError, TypeError, ValueError, IndexError) as error:
            raise HTTPException(409, "这道题的回执暂时无法和题面对照。") from error

        question = body.message
        intent = unicodedata.normalize("NFKC", question)
        preview_answer = _PREVIEW_ANSWER.fullmatch(intent)
        repair_answer = REPAIR_ANSWER.fullmatch(intent) if issue else None
        wants_preview = bool(not preview_answer and _PREVIEW.search(intent) and not _NO_PREVIEW.search(intent))
        on_preview = (previous is not None and previous.result["focus"] == "preview"
                      and not (_ORIGINAL.search(question) or repair_answer))
        if preview_answer and not on_preview:
            raise HTTPException(409, "请先打开本题的变式。")
        current_preview = previous.result.get("_preview_request") if on_preview else None
        if preview_id and (not preview_answer or not on_preview or current_preview not in (None, preview_id)):
            # 新变式按题面轮次核对，旧遍历变式从同一回执稳定生成。
            raise HTTPException(409, "这道变式已切换，请回到当前变式。")
        result = {
            "focus": "receipt",
            "reply": explanation,
            "evidence": {"resource_id": resource.id, "version": resource.version,
                         "question": content["question_description"], **evidence},
            "_input_preview": preview_id,
        }
        if issue and issue.expected is not None:
            result["repair"] = {"label": issue.label, "correct": None}
        if repair_answer:
            if issue.expected is None:
                result["reply"] = "这次回执没有可单独修正的检查值。可以先做一道同方法的小测。" + issue.hint
            else:
                correct = int(repair_answer[1]) == issue.expected
                result["repair"]["correct"] = correct
                result["reply"] = (f"{issue.label} 已改对。接下来可以做一道同类变式。"
                                   if correct else f"{issue.label} 还需再核对。" + issue.hint)
        if wants_preview or on_preview:
            if issue:
                seed = request_id if wants_preview else current_preview
                original = await db.get(LearningCoachingTurn, (attempt_id, seed)) if on_preview and not wants_preview and seed else None
                stored = original.result if original else {}
                if stored.get("_preview_answer"):
                    preview, hint, expected = stored["preview"], stored["_preview_hint"], stored["_preview_answer"]
                elif stored.get("preview", {}).get("question", "").startswith("本题「"):
                    # 升级前已打开的自测仍按当时展示的选项答题。
                    preview, hint = stored["preview"], issue.hint
                    expected = next((item["value"] for item in preview["options"] if item["text"] == str(issue.expected)), None)
                else:
                    excluded = {item.content["variant_id"] for item in await self.control._run_resources(db, run)
                                if item.content.get("variant_id")}
                    try:
                        preview, hint, expected = checkpoint_preview(
                            checkpoint_method(content), issue, f"{attempt.id}:{seed}", content=content, excluded=excluded,
                        )
                    except (KeyError, ValueError):
                        raise HTTPException(409, "这个检查点暂时没有可用的新变式。可先回看原题解析。") from None
                if signature := preview.pop("variant_id", None):
                    exposure = await record_preview_exposure(
                        db, student=student, course_id=run.course_id, source_kind="coaching_preview",
                        source_id=attempt_id, variant_signature=signature,
                    )
                    if exposure is None:
                        raise HTTPException(409, "暂时无法确认这道新题的曝光记录，请稍后再试。")
                result["_preview_request"] = seed
                if wants_preview:
                    result.update(_preview_answer=expected, _preview_hint=hint)
            else:
                preview, hint, expected = traversal_preview(traversal_family(content), attempt.id)
                result["_preview_request"] = request_id if wants_preview else previous.result.get("_preview_request")
            result["focus"] = "preview"
            await record_preview_exposure(
                db,
                student=student,
                course_id=run.course_id,
                source_kind="coaching_preview",
                source_id=attempt_id,
                variant_signature=preview_signature(str(preview.get("question") or "")),
            )
            if preview_answer and on_preview and not wants_preview:
                if preview_answer[1].upper() not in {option["value"] for option in preview["options"]}:
                    raise HTTPException(422, "请选择这道变式中的一个选项。")
                result["reply"] = ("变式答对了。" if preview_answer[1].upper() == expected
                                   else f"这个选项还不对。{hint}")
            elif wants_preview:
                result["preview"] = preview
                if not _EXPLAIN.search(question):
                    result["reply"] = ("试试这道与刚才检查点对应的变式，先在草稿上推一遍。"
                                       if issue else "试试这道四节点变式。你可以先在草稿上推一遍，再选择答案。")
            else:
                result["reply"] = hint
        if activity.mode == "practice" and await self.control._practice_reserve(db, run, activity):
            result["proposal"] = "retry_practice"

        row = LearningCoachingTurn(attempt_id=attempt_id, request_id=request_id, position=position,
                                   message=question, result=result, created_at=now())
        db.add(row)
        await db.flush()
        await db.refresh(row)
        response = _turn(row)
        await commit_or_flush(db)
        return response
