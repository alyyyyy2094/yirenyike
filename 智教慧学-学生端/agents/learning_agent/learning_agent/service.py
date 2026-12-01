"""后端专用的规划服务；独立于旧 SDK 样例入口，仅接受服务端可信委托。"""
from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import time
from collections import Counter, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import SecretStr

from .body_limit import BodySizeLimitMiddleware
from .capability_router import RouteCapabilityInput, decide_capability_route
from .drawing_intent import DrawingIntentContext, DrawingIntentInput, DrawingIntentRun, LlmDrawingIntentAgent
from .generic_planning import GenericContext, GenericModelInput, GenericPlanningAgent, GenericRun
from .goal_understanding import (
    GoalUnderstandContext, GoalUnderstandInput, GoalUnderstandRun, GoalUnderstandingAgent,
)
from .llm_diagnosis import DiagnosisContext, DiagnosisModelInput, DiagnosisRun, LlmDiagnosisAgent
from .llm_planning import DeepSeekTransport, LlmPlanningAgent, ModelPlanningInput, ModelPlanningRun, SharedModelClient
from .llm_tutoring import LlmTutoringAgent, TutoringContext, TutoringModelInput, TutoringRun
from .local_replanning import LlmLocalReplanner, LocalReplanContext, LocalReplanInput, LocalReplanRun
from .metrics import record_legacy_plan, record_route, record_route_cache, render_metrics
from .rate_limit import StudentRateLimiter
from .route_cache import RouteCache
from .role_registry import describe_service
from .section_qa import LlmSectionQaAgent, SectionQaContext, SectionQaInput, SectionQaRun
from .section_tutoring import (
    LlmSectionTutoringAgent, SectionTutoringContext, SectionTutoringInput, SectionTutoringRun,
)
from .settings import ModelSettings
from .shared import CallBudget, CompletionPolicy, Contract, Identifier, ProposalBasis, RoleRejected, TrustedContext
from .teaching_step import TeachingStepInput, decide_teaching_step, stream_teaching_step
from .tool_decision import ToolDecisionAgent, ToolDecisionRequest
from .workspace_step import WorkspaceStepInput, decide_workspace_step


logger = logging.getLogger("learning_agent.access")
deprecation_logger = logging.getLogger("learning_agent.deprecation")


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


def create_app(settings: ModelSettings, token: SecretStr, agent=None, diagnosis_agent=None,
               tutoring_agent=None, goal_agent=None, section_qa_agent=None,
               section_tutoring_agent=None, drawing_agent=None, tool_agent=None,
               previous_token: SecretStr | None = None):
    provider = SharedModelClient(settings)
    shared_transport = DeepSeekTransport(settings, client_provider=provider)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # 连接池只在进程生命周期内创建一次；测试未启动 lifespan 时不会建立连接。
        try:
            yield
        finally:
            await provider.aclose()

    app = FastAPI(title="学习 Agent 服务", lifespan=lifespan)
    app.state.legacy_plan_calls = deque(maxlen=100)
    app.state.metrics = {
        "requests": Counter(), "duration_ms": Counter(), "duration_count": Counter(), "rate_limited": 0,
    }
    route_cache = RouteCache(settings.route_cache_ttl_seconds, settings.route_cache_max_entries)
    rate_limiter = StudentRateLimiter(settings.rate_limit_per_minute)
    planner = agent or LlmPlanningAgent(settings, shared_transport)
    generic_planner = GenericPlanningAgent(settings, shared_transport)
    diagnostician = diagnosis_agent or LlmDiagnosisAgent(settings, shared_transport)
    tutor = tutoring_agent or LlmTutoringAgent(settings, shared_transport)
    goaler = goal_agent or GoalUnderstandingAgent(settings, shared_transport)
    section_qa = section_qa_agent or LlmSectionQaAgent(settings, shared_transport)
    section_tutoring = section_tutoring_agent or LlmSectionTutoringAgent(settings, shared_transport)
    drawer = drawing_agent or LlmDrawingIntentAgent(settings, shared_transport)
    tooler = tool_agent or ToolDecisionAgent(settings, shared_transport)
    local_planner = LlmLocalReplanner(settings, shared_transport)

    def require_service(x_service_token: str = Header(default="")) -> None:
        """所有业务端点共用的服务令牌校验；支持新旧双令牌轮换。"""
        candidates = [token.get_secret_value()]
        if previous_token is not None:
            candidates.append(previous_token.get_secret_value())
        provided = x_service_token.encode("utf-8")
        if not any(expected and hmac.compare_digest(provided, expected.encode("utf-8"))
                   for expected in candidates if expected):
            raise HTTPException(401, "服务认证失败")

    def verify_student(expected: str, actual: str) -> None:
        if expected != actual:
            raise HTTPException(403, "可信委托与调用账号不一致")
        if not settings.agent_enabled:
            raise HTTPException(503, "Agent 已停用")
        if not rate_limiter.allow(expected):
            app.state.metrics["rate_limited"] += 1
            raise HTTPException(429, "请求过于频繁，请稍后再试", headers={"Retry-After": "60"})

    @app.middleware("http")
    async def observe_request(request: Request, call_next):
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("agent_request_failed path=%s request_id=%s",
                             request.url.path, request.headers.get("x-request-id", ""))
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)
        app.state.metrics["requests"][(request.method, request.url.path, str(response.status_code))] += 1
        app.state.metrics["duration_ms"][request.url.path] += duration_ms
        app.state.metrics["duration_count"][request.url.path] += 1
        logger.info("agent_request method=%s path=%s status=%s duration_ms=%d request_id=%s",
                    request.method, request.url.path, response.status_code, duration_ms,
                    request.headers.get("x-request-id", ""))
        return response

    @app.post("/choose-learning-tool")
    async def choose_tool(payload: ToolDecisionRequest, _: None = Depends(require_service),
                          x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await tooler.choose(payload)

    @app.post('/replan-local', response_model=LocalReplanRun)
    async def local_plan(payload: LocalServiceRequest, _: None = Depends(require_service),
                         x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await local_planner.plan(payload.model_input, payload.context)

    @app.post('/tutor', response_model=TutoringRun)
    async def assist(payload: TutoringServiceRequest, _: None = Depends(require_service),
                     x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await tutor.assist(payload.model_input, payload.context)

    @app.post('/diagnose', response_model=DiagnosisRun)
    async def diagnose(payload: DiagnosisServiceRequest, _: None = Depends(require_service),
                       x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await diagnostician.diagnose(payload.model_input, payload.context)

    @app.post("/v2/plan", response_model=GenericRun)
    async def generic_plan(payload: GenericServiceRequest, _: None = Depends(require_service),
                           x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await generic_planner.plan(payload.model_input, payload.context)

    @app.post('/understand-goal', response_model=GoalUnderstandRun)
    async def understand_goal(payload: GoalServiceRequest, _: None = Depends(require_service),
                              x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await goaler.understand(payload.model_input, payload.context)

    @app.post('/ask-section', response_model=SectionQaRun)
    async def ask_section(payload: SectionQaServiceRequest, _: None = Depends(require_service),
                          x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await section_qa.ask(payload.model_input, payload.context)

    @app.post('/tutor-section', response_model=SectionTutoringRun)
    async def tutor_section(payload: SectionTutoringServiceRequest, _: None = Depends(require_service),
                            x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await section_tutoring.tutor(payload.model_input, payload.context)

    @app.post('/extract-drawing-intent', response_model=DrawingIntentRun)
    async def extract_drawing_intent(payload: DrawingServiceRequest, _: None = Depends(require_service),
                                     x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        return await drawer.extract(payload.model_input, payload.context)

    @app.post("/workspace/step")
    async def workspace_step(payload: WorkspaceStepInput, _: None = Depends(require_service),
                             x_student_id: str = Header(default="")):
        verify_student(payload.student_id, x_student_id)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await decide_workspace_step(settings, payload, transport=shared_transport)
        except (RoleRejected, ValueError):
            logger.exception("workspace_step_failed")
            raise HTTPException(503, "副驾模型暂不可用或未返回有效动作。") from None

    @app.post("/teaching/step")
    async def teaching_step(payload: TeachingStepInput, _: None = Depends(require_service),
                            x_student_id: str = Header(default=""), accept: str = Header(default="")):
        verify_student(payload.student_id, x_student_id)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        if "application/x-ndjson" in accept:
            async def frames():
                try:
                    async for frame in stream_teaching_step(settings, payload, transport=shared_transport):
                        yield json.dumps(frame, ensure_ascii=False) + "\n"
                except RoleRejected:
                    yield '{"type":"error","code":"MODEL_UNAVAILABLE"}\n'
                except ValueError:
                    yield '{"type":"error","code":"MODEL_OUTPUT_INVALID"}\n'

            return StreamingResponse(frames(), media_type="application/x-ndjson")
        try:
            return await decide_teaching_step(settings, payload, transport=shared_transport)
        except (RoleRejected, ValueError):
            logger.exception("teaching_step_failed")
            raise HTTPException(503, "教学协调者模型暂不可用或未返回有效决策。") from None

    @app.post("/route-capability")
    async def route_capability(payload: RouteCapabilityInput, _: None = Depends(require_service),
                               x_student_id: str = Header(default="")):
        verify_student(payload.student_id, x_student_id)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        cached = route_cache.get(payload)
        if cached is not None:
            record_route(str(cached.get("capability") or ""), list(cached.get("matched_rules") or []))
            record_route_cache(True)
            logger.info(
                "capability_route capability=%s course_id=%s rule_ids=%s cache_hit=true",
                cached.get("capability"), payload.course_id,
                ",".join(cached.get("matched_rules") or []),
            )
            return {**cached, "prompt_tokens": 0, "completion_tokens": 0, "cache_hit": True}
        record_route_cache(False)
        try:
            result = await decide_capability_route(settings, payload, transport=shared_transport)
            route_cache.put(payload, result)
            record_route(str(result.get("capability") or ""), list(result.get("matched_rules") or []))
            logger.info(
                "capability_route capability=%s course_id=%s rule_ids=%s cache_hit=false",
                result.get("capability"), payload.course_id,
                ",".join(result.get("matched_rules") or []),
            )
            return result
        except (RoleRejected, ValueError):
            logger.exception("capability_route_failed")
            raise HTTPException(503, "能力路由模型暂不可用或未返回有效结果。") from None

    @app.get("/health")
    async def health():
        # 只证明进程能响应；模型与鉴权配置状态给编排方做快速核对。
        return {"status": "ok", "model_configured": bool(settings.api_key.get_secret_value()),
                "service_auth_configured": bool(token.get_secret_value()),
                "agent_enabled": settings.agent_enabled,
                "build": settings.build_id}

    @app.get("/ready")
    async def ready(_: None = Depends(require_service)):
        """模型凭据、服务令牌与 kill switch 都就绪后才接收业务流量。"""
        if not settings.agent_enabled:
            raise HTTPException(503, detail={"status": "not_ready", "agent": "disabled"})
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, detail={"status": "not_ready", "model": "missing"})
        return {"status": "ready", "model": "configured", "build": settings.build_id}

    @app.get("/version")
    async def version():
        return {"service": "learning_agent", "build": settings.build_id}

    @app.get("/metrics")
    async def metrics(_: None = Depends(require_service)):
        """轻量进程内指标；多实例部署时应由同一采集器按实例聚合。"""
        lines = []
        for (method, path, status), count in sorted(app.state.metrics["requests"].items()):
            lines.append(f'learning_agent_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}')
        for path, total in sorted(app.state.metrics["duration_ms"].items()):
            lines.append(f'learning_agent_request_duration_ms_sum{{path="{path}"}} {total}')
            lines.append(f'learning_agent_request_duration_ms_count{{path="{path}"}} {app.state.metrics["duration_count"][path]}')
        lines.append(f'learning_agent_rate_limited_total {app.state.metrics["rate_limited"]}')
        lines.extend(render_metrics())
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    @app.get("/capabilities")
    async def capabilities(_: None = Depends(require_service)):
        return {
            **describe_service(),
            "legacy_plan_calls": len(app.state.legacy_plan_calls),
            "legacy_plan_enabled": settings.legacy_plan_enabled,
        }

    @app.post("/plan", response_model=ModelPlanningRun, deprecated=True)
    async def plan(payload: PlanningServiceRequest, request: Request, response: Response,
                   _: None = Depends(require_service), x_student_id: str = Header(default="")):
        verify_student(payload.context.student_id, x_student_id)
        if not settings.legacy_plan_enabled:
            record_legacy_plan("blocked")
            deprecation_logger.warning(
                "legacy_plan_blocked endpoint=/plan student_id=%s trace_id=%s",
                payload.context.student_id, payload.context.trace_id)
            raise HTTPException(410, "旧 /plan 端点已停用，请改用 /v2/plan",
                                headers={"Deprecation": "true"})
        record_legacy_plan("accepted")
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
        deprecation_logger.warning(
            "deprecated_endpoint_called endpoint=/plan student_id=%s trace_id=%s caller=%s",
            record["student_id"], record["trace_id"], record["caller"])
        response.headers["Deprecation"] = "true"
        response.headers["Warning"] = '299 - "POST /plan is deprecated; use /v2/plan"'
        response.headers["X-Agent-Capability"] = "planning.legacy_plan"
        return await planner.plan(payload.model_input, payload.context.trusted())

    # 放在最后添加，确保它在最外层先于 JSON 解析读取正文并计数。
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    return app


def main():
    parser = argparse.ArgumentParser(description="受服务令牌保护的本地规划 Agent")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--host", default=os.environ.get("PLANNING_AGENT_HOST", "127.0.0.1"))
    args = parser.parse_args()
    values = dict(dotenv_values(args.env_file, interpolate=False))
    values.update(os.environ)
    token = SecretStr((values.get("PLANNING_SERVICE_TOKEN") or "").strip())
    previous_token = SecretStr((values.get("PLANNING_SERVICE_TOKEN_PREVIOUS") or "").strip())
    if not token.get_secret_value():
        raise SystemExit("请在工程外配置 PLANNING_SERVICE_TOKEN")
    import uvicorn
    uvicorn.run(create_app(ModelSettings.from_environment(args.env_file), token,
                           previous_token=previous_token if previous_token.get_secret_value() else None),
                host=args.host, port=args.port)


if __name__ == "__main__":
    main()
