"""后端专用的规划服务；独立于旧 SDK 样例入口，仅接受服务端可信委托。"""
from .local_replanning import LocalReplanInput, LocalReplanContext, LocalReplanRun, LlmLocalReplanner
import argparse
from collections import deque
from datetime import datetime, timezone
import hmac
import json
import logging
import os
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import SecretStr

from .llm_planning import LlmPlanningAgent, ModelPlanningInput, ModelPlanningRun
from .settings import ModelSettings
from .generic_planning import GenericContext, GenericModelInput, GenericPlanningAgent, GenericRun
from .llm_diagnosis import DiagnosisModelInput, DiagnosisContext, DiagnosisRun, LlmDiagnosisAgent
from .llm_tutoring import TutoringModelInput, TutoringContext, TutoringRun, LlmTutoringAgent
from .section_qa import SectionQaContext, SectionQaInput, SectionQaRun, LlmSectionQaAgent
from .section_tutoring import (
    SectionTutoringContext, SectionTutoringInput, SectionTutoringRun, LlmSectionTutoringAgent,
)
from .goal_understanding import (
    GoalUnderstandContext, GoalUnderstandInput, GoalUnderstandRun, GoalUnderstandingAgent,
)
from .drawing_intent import (
    DrawingIntentContext, DrawingIntentInput, DrawingIntentRun, LlmDrawingIntentAgent,
)
from .tool_decision import ToolDecisionAgent, ToolDecisionRequest
from .role_registry import describe_service
from .workspace_step import WorkspaceStepInput, decide_workspace_step
from .teaching_step import TeachingStepInput, decide_teaching_step, stream_teaching_step
from .capability_router import RouteCapabilityInput, decide_capability_route
from .shared import RoleRejected
from .shared import CallBudget, CompletionPolicy, Contract, Identifier, ProposalBasis, TrustedContext


logger = logging.getLogger("learning_agent.deprecation")


class ServiceContext(ProposalBasis):
    trace_id: Identifier
    completion_policy: CompletionPolicy
    budget: CallBudget

    def trusted(self):
        return TrustedContext(**self.model_dump(exclude={"completion_policy", "budget"}),
                              completion_policy=self.completion_policy, budget=self.budget)


class PlanningServiceRequest(Contract):
    model_input: ModelPlanningInput
    context: ServiceContext


class GenericServiceRequest(Contract):
    model_input: GenericModelInput
    context: GenericContext


class DiagnosisServiceRequest(Contract):
    model_input: DiagnosisModelInput
    context: DiagnosisContext


class TutoringServiceRequest(Contract):
    model_input: TutoringModelInput
    context: TutoringContext


class SectionQaServiceRequest(Contract):
    model_input: SectionQaInput
    context: SectionQaContext


class SectionTutoringServiceRequest(Contract):
    model_input: SectionTutoringInput
    context: SectionTutoringContext


class LocalServiceRequest(Contract):
    model_input: LocalReplanInput
    context: LocalReplanContext


class GoalServiceRequest(Contract):
    model_input: GoalUnderstandInput
    context: GoalUnderstandContext


class DrawingServiceRequest(Contract):
    model_input: DrawingIntentInput
    context: DrawingIntentContext


def create_app(settings: ModelSettings, token: SecretStr, agent=None, diagnosis_agent=None, tutoring_agent=None, goal_agent=None, section_qa_agent=None, section_tutoring_agent=None, drawing_agent=None, tool_agent=None):
    app = FastAPI(title="学习 Agent 服务")
    app.state.legacy_plan_calls = deque(maxlen=100)
    planner = agent or LlmPlanningAgent(settings)
    generic_planner = GenericPlanningAgent(settings)
    diagnostician = diagnosis_agent or LlmDiagnosisAgent(settings)
    tutor = tutoring_agent or LlmTutoringAgent(settings)
    goaler = goal_agent or GoalUnderstandingAgent(settings)
    section_qa = section_qa_agent or LlmSectionQaAgent(settings)
    section_tutoring = section_tutoring_agent or LlmSectionTutoringAgent(settings)
    drawer = drawing_agent or LlmDrawingIntentAgent(settings)

    tooler = tool_agent or ToolDecisionAgent(settings)

    @app.post("/choose-learning-tool")
    async def choose_tool(payload: ToolDecisionRequest, x_service_token: str=Header(default=""), x_student_id: str=Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        return await tooler.choose(payload)

    @app.post('/replan-local', response_model=LocalReplanRun)
    async def local_plan(payload: LocalServiceRequest, x_service_token: str=Header(default=''), x_student_id: str=Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await LlmLocalReplanner(settings).plan(payload.model_input, payload.context)

    @app.post('/tutor', response_model=TutoringRun)
    async def assist(payload: TutoringServiceRequest, x_service_token: str=Header(default=''), x_student_id: str=Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token,token.get_secret_value()):
            raise HTTPException(401,'服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403,'可信委托与调用账号不一致')
        return await tutor.assist(payload.model_input,payload.context)

    @app.post('/diagnose', response_model=DiagnosisRun)
    async def diagnose(payload: DiagnosisServiceRequest, x_service_token: str = Header(default=''), x_student_id: str = Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await diagnostician.diagnose(payload.model_input, payload.context)

    @app.post("/v2/plan", response_model=GenericRun)
    async def generic_plan(payload: GenericServiceRequest, x_service_token: str = Header(default=""), x_student_id: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        return await generic_planner.plan(payload.model_input, payload.context)

    @app.post('/understand-goal', response_model=GoalUnderstandRun)
    async def understand_goal(payload: GoalServiceRequest, x_service_token: str = Header(default=''),
                              x_student_id: str = Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await goaler.understand(payload.model_input, payload.context)

    @app.post('/ask-section', response_model=SectionQaRun)
    async def ask_section(payload: SectionQaServiceRequest, x_service_token: str = Header(default=''),
                          x_student_id: str = Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await section_qa.ask(payload.model_input, payload.context)

    @app.post('/tutor-section', response_model=SectionTutoringRun)
    async def tutor_section(payload: SectionTutoringServiceRequest, x_service_token: str = Header(default=''),
                            x_student_id: str = Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await section_tutoring.tutor(payload.model_input, payload.context)

    @app.post('/extract-drawing-intent', response_model=DrawingIntentRun)
    async def extract_drawing_intent(payload: DrawingServiceRequest, x_service_token: str = Header(default=''),
                                     x_student_id: str = Header(default='')):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, '服务认证失败')
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, '可信委托与调用账号不一致')
        return await drawer.extract(payload.model_input, payload.context)

    @app.post("/workspace/step")
    async def workspace_step(payload: WorkspaceStepInput, x_service_token: str = Header(default=""),
                             x_student_id: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await decide_workspace_step(settings, payload)
        except (RoleRejected, ValueError):
            raise HTTPException(503, "副驾模型暂不可用或未返回有效动作。") from None

    @app.post("/teaching/step")
    async def teaching_step(payload: TeachingStepInput, x_service_token: str = Header(default=""),
                            x_student_id: str = Header(default=""), accept: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        if "application/x-ndjson" in accept:
            async def frames():
                try:
                    async for frame in stream_teaching_step(settings, payload):
                        yield json.dumps(frame, ensure_ascii=False) + "\n"
                except RoleRejected:
                    yield '{"type":"error","code":"MODEL_UNAVAILABLE"}\n'
                except ValueError:
                    yield '{"type":"error","code":"MODEL_OUTPUT_INVALID"}\n'

            return StreamingResponse(frames(), media_type="application/x-ndjson")
        try:
            return await decide_teaching_step(settings, payload)
        except (RoleRejected, ValueError):
            logger.exception("teaching_step_failed")
            raise HTTPException(503, "教学协调者模型暂不可用或未返回有效决策。") from None

    @app.post("/route-capability")
    async def route_capability(payload: RouteCapabilityInput, x_service_token: str = Header(default=""),
                               x_student_id: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await decide_capability_route(settings, payload)
        except (RoleRejected, ValueError):
            logger.exception("capability_route_failed")
            raise HTTPException(503, "能力路由模型暂不可用或未返回有效结果。") from None

    @app.get("/health")
    async def health():
        return {"status": "ok", "model_configured": bool(settings.api_key.get_secret_value()), "service_auth_configured": bool(token.get_secret_value())}

    @app.get("/capabilities")
    async def capabilities(x_service_token: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        return {**describe_service(), "legacy_plan_calls": len(app.state.legacy_plan_calls)}

    @app.post("/plan", response_model=ModelPlanningRun, deprecated=True)
    async def plan(payload: PlanningServiceRequest, request: Request, response: Response,
                   x_service_token: str = Header(default=""), x_student_id: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
        caller = (request.headers.get("x-caller") or request.headers.get("user-agent") or "unknown")[:200]
        record = {
            "endpoint": "/plan",
            "student_id": payload.context.student_id,
            "trace_id": payload.context.trace_id,
            "caller": caller,
            "user_agent": request.headers.get("user-agent", "")[:200],
            "request_id": request.headers.get("x-request-id", "")[:100],
            "called_at": datetime.now(timezone.utc).isoformat(),
        }
        app.state.legacy_plan_calls.append(record)
        logger.warning("deprecated_endpoint_called endpoint=/plan student_id=%s trace_id=%s caller=%s",
                       record["student_id"], record["trace_id"], record["caller"])
        response.headers["Deprecation"] = "true"
        response.headers["Warning"] = '299 - "POST /plan is deprecated; use /v2/plan"'
        response.headers["X-Agent-Capability"] = "planning.legacy_plan"
        return await planner.plan(payload.model_input, payload.context.trusted())

    return app


def main():
    parser = argparse.ArgumentParser(description="受服务令牌保护的本地规划 Agent")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    values = dict(dotenv_values(args.env_file, interpolate=False))
    values.update(os.environ)
    token = SecretStr(values.get("PLANNING_SERVICE_TOKEN") or "")
    if not token.get_secret_value():
        raise SystemExit("请在工程外配置 PLANNING_SERVICE_TOKEN")
    import uvicorn
    uvicorn.run(create_app(ModelSettings.from_environment(args.env_file), token), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
