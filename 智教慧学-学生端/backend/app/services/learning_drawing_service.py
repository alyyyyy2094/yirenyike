"""对话绘图：Agent 只提取 BFS 参数，后端校验后复用确定性演算工具。"""
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun
from app.schemas.learning_drawing import DrawingTargetResult, ResolveDrawing, ResolveDrawingResult
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.planning_client import PlanningClient


def _target_index(steps: list[dict], target: dict) -> int | None:
    """按队列首次出现或访问顺序首次出现，定位“画到第几步”。"""
    vertex = target["vertex"]
    event = target["event"]
    occurrence = int(target.get("occurrence") or 1)
    seen = 0
    previous: set[str] = set()
    for index, step in enumerate(steps):
        values = step.get("queue") if event == "enqueue" else step.get("order")
        current = set(values or [])
        if vertex in current and vertex not in previous:
            seen += 1
            if seen == occurrence:
                return index
        previous = current
    return None


def _reply(start: str, target: dict | None) -> str:
    if not target:
        return f"这张无向图从 {start} 开始，下面可以逐步查看队列和访问顺序。"
    event = "入队" if target["event"] == "enqueue" else "出队"
    occurrence = int(target.get("occurrence") or 1)
    return f"这张无向图从 {start} 开始，已画到 {target['vertex']} 第 {occurrence} 次{event}。"


class LearningDrawingService:
    async def resolve(self, db: AsyncSession, student: int, data: ResolveDrawing) -> ResolveDrawingResult:
        await self._check_access(db, student, data)
        payload = {
            "model_input": {"schema_version": "learning-drawing-intent.v0.1", "text": data.message},
            "context": {"student_id": str(student), "trace_id": "drawing:" + uuid4().hex,
                        "budget": {"model_requests": 1, "tool_calls": 0}},
        }
        try:
            raw = await PlanningClient().extract_drawing_intent(payload)
        except HTTPException:
            raise
        except (ValueError, TypeError):
            raise HTTPException(503, "绘图助手暂不可用，请稍后再试。") from None
        if not raw.get("success"):
            raise HTTPException(503, "绘图助手暂时无法读取这段描述，请换一种说法。")
        draft = raw.get("draft") or {}
        status = draft.get("status")
        if status == "clarify":
            return ResolveDrawingResult(status="clarify", clarification=draft.get("question") or "请补充无向边和起点。")
        if status == "reject":
            return ResolveDrawingResult(
                status="rejected",
                reply="这段描述里没有可画的 BFS 图。请给出无向边和起点，例如「A–B、A–C、B–D，从 A 开始」。",
            )
        if status != "intent":
            raise HTTPException(503, "绘图助手返回了无法识别的结果。")

        target = draft.get("target") if isinstance(draft.get("target"), dict) else None
        try:
            result = simulate_example(ExampleInput.model_validate({
                "algorithm": "bfs", "edges": draft.get("edges"), "start": draft.get("start"),
            }))
        except ValidationError:
            raise HTTPException(422, "图结构不符合要求，请检查边和起点。") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

        steps = result.get("steps") or []
        target_index = None
        if target:
            target_index = _target_index(steps, target)
            if target_index is None:
                event = "入队" if target["event"] == "enqueue" else "出队"
                raise HTTPException(422, f"在这张图里找不到 {target['vertex']} 第 {target.get('occurrence') or 1} 次{event}。")
            steps = steps[:target_index + 1]
        return ResolveDrawingResult(
            status="ok",
            reply=_reply(draft["start"], target),
            target=DrawingTargetResult(**target) if target else None,
            description=result.get("description", ""),
            graph=result.get("graph"),
            steps=steps,
            target_index=target_index,
        )

    async def _check_access(self, db: AsyncSession, student: int, data: ResolveDrawing) -> None:
        if not data.run_id:
            if data.activity_id:
                raise HTTPException(400, "缺少任务上下文，不能核对当前活动。")
            return
        run = await db.get(LearningRun, data.run_id)
        if run is None or run.stu_id != student:
            raise HTTPException(404, "学习任务不存在。")
        if data.activity_id:
            activity = await db.get(LearningActivity, data.activity_id)
        else:
            activity = await db.scalar(select(LearningActivity).where(
                LearningActivity.run_id == run.id, LearningActivity.stu_id == student,
                LearningActivity.status.in_(("pending", "in_progress")),
            ).order_by(LearningActivity.position))
        if activity is None:
            return
        if activity.run_id != run.id or activity.stu_id != student:
            raise HTTPException(404, "学习活动不存在。")
        if activity.mode != "independent_check":
            return
        attempt = await db.scalar(select(LearningAttempt).where(LearningAttempt.activity_id == activity.id))
        if attempt and attempt.status == "open" and not attempt.assisted:
            raise HTTPException(409, "独立验证中请先确认求助，再查看演算。")
