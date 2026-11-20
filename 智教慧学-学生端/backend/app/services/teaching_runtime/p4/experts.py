"""P4 按需专家适配。

专家只返回提议；backend 在调用前后做授权、预算和审计。默认实现复用既有
诊断/辅导服务和目标解析，不复制第二套业务循环，也不让模型直接写账本。
"""
from __future__ import annotations

import time
from typing import Any, Protocol
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningAttempt, LearningRun
from app.schemas.learning_run import RunCommand
from app.schemas.learning_section import TutorSectionRequest
from app.schemas.learning_target import ResolveTarget
from app.services.teaching_runtime.p4.decisions import ExpertResult, ExpertUsage
from app.services.teaching_runtime.p4.state import TeachingState
from app.services.teaching_runtime.p4.strategies import EXPERT_CATALOG


class ExpertPort(Protocol):
    async def run(
        self,
        *,
        student_id: int,
        course_id: int,
        section_uid: str | None,
        turn_id: str,
        execution_id: str | None,
        step_no: int,
        role: str,
        purpose: str,
        input_refs: list[str],
        question: str,
        state: TeachingState,
    ) -> ExpertResult:
        ...


class FakeExpertPort:
    """测试/离线宿主用：按角色返回固定提议，不调用模型。"""

    def __init__(self, results: dict[str, dict[str, Any]] | None = None):
        self.calls: list[dict[str, Any]] = []
        self.results = results or {}

    async def run(self, **kwargs: Any) -> ExpertResult:
        self.calls.append(dict(kwargs))
        role = str(kwargs["role"])
        override = self.results.get(role) or {}
        return ExpertResult(
            expert_call_id=f"expert-{uuid4().hex[:20]}",
            role=role,  # type: ignore[arg-type]
            purpose=str(kwargs["purpose"]),
            status=str(override.get("status", "completed")),  # type: ignore[arg-type]
            proposal=dict(override.get("proposal") or {
                "summary": f"{role} 专家提议",
                "next_action": "continue",
            }),
            citations=list(override.get("citations") or []),
            usage=ExpertUsage(model_requests=1),
            latency_ms=1,
            error_code=override.get("error_code"),
            error_message=override.get("error_message", ""),
        )


class LiveExpertPort:
    """复用既有服务的真实适配；缺少运行/小节上下文时明确不可用。"""

    def __init__(self, db):
        self.db = db

    async def run(self, *, student_id: int, course_id: int, section_uid: str | None,
                  turn_id: str, execution_id: str | None, step_no: int,
                  role: str, purpose: str, input_refs: list[str], question: str,
                  state: TeachingState) -> ExpertResult:
        call_id = f"expert-{uuid4().hex[:20]}"
        started = time.perf_counter()
        spec = EXPERT_CATALOG.get(role)
        if spec is None or purpose not in spec.get("purposes", []):
            return ExpertResult(
                expert_call_id=call_id, role=role, purpose=purpose,  # type: ignore[arg-type]
                status="unavailable", error_code="EXPERT_INPUT_UNAVAILABLE",
                error_message="专家角色或用途不在当前授权范围",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        try:
            if role == "planning":
                result = await self._planning(student_id, course_id, state)
            elif role == "diagnosis":
                result = await self._diagnosis(student_id, state)
            elif role == "tutoring":
                result = await self._tutoring(student_id, course_id, section_uid, question, turn_id, step_no)
            else:  # pragma: no cover - 上面的 Literal 已限制
                raise ValueError("未知专家角色")
        except HTTPException as exc:
            code = "EXPERT_UNAVAILABLE"
            if isinstance(exc.detail, dict):
                code = str(exc.detail.get("code") or code)
            return ExpertResult(
                expert_call_id=call_id, role=role, purpose=purpose,  # type: ignore[arg-type]
                status="failed", error_code=code, error_message=str(exc.detail)[:500],
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception:
            return ExpertResult(
                expert_call_id=call_id, role=role, purpose=purpose,  # type: ignore[arg-type]
                status="failed", error_code="EXPERT_UNAVAILABLE",
                error_message="专家调用失败", latency_ms=int((time.perf_counter() - started) * 1000),
            )
        proposal, citations, usage, code, message = result
        return ExpertResult(
            expert_call_id=call_id, role=role, purpose=purpose,  # type: ignore[arg-type]
            status="completed" if code is None else "failed",
            proposal=proposal, citations=citations, usage=usage,
            error_code=code, error_message=message,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _planning(self, student_id: int, course_id: int, state: TeachingState):
        from app.services.learning_target_service import LearningTargetService

        node_uid = state.goal.node_uid or (state.goal.scope[5:] if state.goal.scope.startswith("node:") else None)
        data = ResolveTarget(course_id=course_id, goal=state.goal.text or "继续当前学习", node_uid=node_uid)
        resolution = await LearningTargetService().resolve(self.db, student_id, data)
        candidates = list(getattr(resolution, "candidates", []) or [])
        proposal = {
            "summary": "已核验目标资源；只提供下一步建议，不创建任务。",
            "candidates": [
                {
                    "node_uid": item.node_uid, "node_name": item.node_name,
                    "can_study": item.readiness.can_study, "can_verify": item.readiness.can_verify,
                    "gaps": item.readiness.gaps,
                }
                for item in candidates[:3]
            ],
        }
        citations = [{"source": "target_catalog", "ref": item.node_uid} for item in candidates[:3]]
        return proposal, citations, ExpertUsage(model_requests=0), None, ""

    async def _diagnosis(self, student_id: int, state: TeachingState):
        from app.services.learning_diagnosis_service import LearningDiagnosisService

        attempt_id = state.focus_attempt_id
        if not attempt_id:
            raise HTTPException(409, "DIAGNOSIS_FOCUS_REQUIRED")
        attempt = (await self.db.execute(
            select(LearningAttempt).where(
                LearningAttempt.id == attempt_id, LearningAttempt.stu_id == student_id)
        )).scalars().first()
        if attempt is None:
            raise HTTPException(404, "作答不存在")
        run = await self.db.get(LearningRun, attempt.run_id)
        if run is None or run.stu_id != student_id:
            raise HTTPException(404, "任务不存在")
        service = LearningDiagnosisService()
        await service.request(
            self.db, student_id, attempt_id,
            RunCommand(request_id=f"p4diag-{uuid4().hex[:12]}", expected_version=max(1, int(run.version or 1))),
            source="runtime",
        )
        rows = await service.read(self.db, student_id, attempt_id)
        completed = next((row for row in reversed(rows) if row.get("status") == "completed" and row.get("result")), None)
        if completed is None:
            raise HTTPException(409, "诊断尚未产生可用的暂定结果")
        result = dict(completed["result"])
        proposal = {
            "summary": result.get("summary", ""),
            "hypotheses": result.get("hypotheses") or [],
            "verification_needs": result.get("verification_needs") or [],
            "next_action": result.get("next_action", "collect_evidence"),
            "status": result.get("status", "insufficient_evidence"),
        }
        citations = [{"source": "diagnosis", "attempt_id": attempt_id, "diagnosis_id": completed["id"]}]
        return proposal, citations, ExpertUsage(model_requests=1), None, ""

    async def _tutoring(self, student_id: int, course_id: int, section_uid: str | None,
                        question: str, turn_id: str, step_no: int):
        from app.services.learning_section_ask_service import LearningSectionAskService

        if not section_uid:
            raise HTTPException(409, "TUTORING_SECTION_REQUIRED")
        body = TutorSectionRequest(
            request_id=f"p4tutor-{uuid4().hex[:12]}", course_id=course_id,
            section_uid=section_uid, question=(question or "请解释当前小节的关键概念")[:1000],
            intent="question",
        )
        result = await LearningSectionAskService().tutor(self.db, student_id, body)
        data = result.model_dump(mode="json") if hasattr(result, "model_dump") else dict(result)
        proposal = {
            "answer": data.get("answer", ""),
            "focus": data.get("focus", ""),
            "uncertainty": data.get("uncertainty", ""),
            "followup": data.get("followup", ""),
        }
        citations = [
            {"source": item.get("kind", "textbook"), "ref": item.get("source_id"),
             "title": item.get("title", ""), "excerpt": item.get("excerpt", "")[:300]}
            for item in (data.get("citations") or [])[:6]
        ]
        return proposal, citations, ExpertUsage(model_requests=1), None, ""
