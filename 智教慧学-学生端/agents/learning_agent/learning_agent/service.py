"""后端专用的规划服务；独立于旧 SDK 样例入口，仅接受服务端可信委托。"""
from __future__ import annotations

import argparse
import re
import hmac
import json
import logging
import os
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import dotenv_values
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import SecretStr

from .body_limit import BodySizeLimitMiddleware
from .capability_router import RouteCapabilityInput, decide_capability_route, premodel_route
from .drawing_intent import DrawingIntentContext, DrawingIntentInput, DrawingIntentRun, LlmDrawingIntentAgent
from .generic_planning import GenericContext, GenericModelInput, GenericPlanningAgent, GenericRun
from .goal_understanding import (
    GoalUnderstandContext, GoalUnderstandInput, GoalUnderstandRun, GoalUnderstandingAgent,
)
from .llm_diagnosis import DiagnosisContext, DiagnosisModelInput, DiagnosisRun, LlmDiagnosisAgent
from .llm_planning import DeepSeekTransport, ModelOutputRejected, ModelTimeout, SharedModelClient
from .llm_tutoring import LlmTutoringAgent, TutoringContext, TutoringModelInput, TutoringRun
from .local_replanning import LlmLocalReplanner, LocalReplanContext, LocalReplanInput, LocalReplanRun
from .metrics import record_route, record_route_cache, record_route_path, render_metrics
from .rate_limit import StudentRateLimiter
from .route_cache import RouteCache
from .role_registry import describe_service
from .section_qa import LlmSectionQaAgent, SectionQaContext, SectionQaInput, SectionQaRun
from .section_tutoring import (
    LlmSectionTutoringAgent, SectionTutoringContext, SectionTutoringInput, SectionTutoringRun,
)
from .settings import ModelSettings
from .signing import (
    SIGNATURE_EXEMPT_PATHS, MemoryNonceStore, RedisNonceStore, RequestSignatureVerifier,
)
from .shared import CallBudget, CompletionPolicy, Contract, Identifier, ProposalBasis, RoleRejected, TrustedContext
from .teaching_step import TeachingStepInput, decide_teaching_step, stream_teaching_step
from .tool_decision import ToolDecisionAgent, ToolDecisionRequest
from . import visual_apps
from . import visual_loop_experiment
from .visual_generation import VisualGenerateInput, VisualPlanInput, run_visual_generate, run_visual_plan
from .workspace_step import WorkspaceStepInput, decide_workspace_step


logger = logging.getLogger("learning_agent.access")
_VISUAL_OUTPUT_REASONS = frozenset({
    "json_object", "schema", "sequence_schema", "undeclared_text", "contract",
})


class ServiceContext(ProposalBasis):
    trace_id: Identifier
    completion_policy: CompletionPolicy
    budget: CallBudget

    def trusted(self):
        return TrustedContext(**self.model_dump(exclude={"completion_policy", "budget"}),
                              completion_policy=self.completion_policy, budget=self.budget)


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


def create_app(settings: ModelSettings, token: SecretStr, diagnosis_agent=None,
               tutoring_agent=None, goal_agent=None, section_qa_agent=None,
               section_tutoring_agent=None, drawing_agent=None, tool_agent=None,
               previous_token: SecretStr | None = None):
    provider = SharedModelClient(settings)
    shared_transport = DeepSeekTransport(settings, client_provider=provider)
    signing_secret = settings.signing_secret.get_secret_value()
    nonce_store = None
    if signing_secret:
        if settings.signing_nonce_redis_url:
            nonce_store = RedisNonceStore(
                settings.signing_nonce_redis_url, ttl_seconds=settings.signing_nonce_ttl_seconds,
            )
        else:
            nonce_store = MemoryNonceStore(ttl_seconds=settings.signing_nonce_ttl_seconds)
    verifier = RequestSignatureVerifier(
        signing_secret, skew_seconds=settings.signature_skew_seconds, nonce_store=nonce_store,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # 连接池只在进程生命周期内创建一次；测试未启动 lifespan 时不会建立连接。
        try:
            yield
        finally:
            await provider.aclose()
            if nonce_store is not None:
                await nonce_store.aclose()

    app = FastAPI(title="学习 Agent 服务", lifespan=lifespan)
    app.state.metrics = {
        "requests": Counter(), "duration_ms": Counter(), "duration_count": Counter(), "rate_limited": 0,
    }
    route_cache = RouteCache(settings.route_cache_ttl_seconds, settings.route_cache_max_entries)
    rate_limiter = StudentRateLimiter(settings.rate_limit_per_minute)
    visual_rate_limiter = StudentRateLimiter(settings.visual_rate_limit_per_minute)
    generic_planner = GenericPlanningAgent(settings, shared_transport)
    diagnostician = diagnosis_agent or LlmDiagnosisAgent(settings, shared_transport)
    tutor = tutoring_agent or LlmTutoringAgent(settings, shared_transport)
    goaler = goal_agent or GoalUnderstandingAgent(settings, shared_transport)
    section_qa = section_qa_agent or LlmSectionQaAgent(settings, shared_transport)
    section_tutoring = section_tutoring_agent or LlmSectionTutoringAgent(settings, shared_transport)
    drawer = drawing_agent or LlmDrawingIntentAgent(settings, shared_transport)
    tooler = tool_agent or ToolDecisionAgent(settings, shared_transport)
    local_planner = LlmLocalReplanner(settings, shared_transport)

    async def require_service(request: Request, x_service_token: str = Header(default="")) -> None:
        """所有业务端点共用的服务令牌校验；支持新旧双令牌轮换和可选请求签名。"""
        candidates = [token.get_secret_value()]
        if previous_token is not None:
            candidates.append(previous_token.get_secret_value())
        provided = x_service_token.encode("utf-8")
        if not any(expected and hmac.compare_digest(provided, expected.encode("utf-8"))
                   for expected in candidates if expected):
            raise HTTPException(401, "服务认证失败")
        if verifier.enabled and request.url.path not in SIGNATURE_EXEMPT_PATHS:
            body = await request.body()
            ok, reason = await verifier.verify(
                request.method, request.url.path, request.headers, body,
            )
            if not ok:
                logger.warning("request_signature_rejected path=%s reason=%s",
                               request.url.path, reason)
                raise HTTPException(401, "请求签名无效或已过期")

    def verify_student(expected: str, actual: str,
                       limiter: StudentRateLimiter | None = None) -> None:
        if expected != actual:
            raise HTTPException(403, "可信委托与调用账号不一致")
        if not settings.agent_enabled:
            raise HTTPException(503, "Agent 已停用")
        active_limiter = limiter or rate_limiter
        if not active_limiter.allow(expected):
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
                except RoleRejected as caught:
                    # 保留上游错误码用于日志；旧客户端仍只按 503/422 处理。
                    logger.warning("teaching_step_stream_rejected code=%s", caught.code)
                    yield json.dumps({
                        "type": "error",
                        "code": caught.code or "MODEL_UNAVAILABLE",
                    }, ensure_ascii=False) + "\n"
                except ValueError:
                    logger.exception("teaching_step_stream_invalid")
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
        deterministic = premodel_route(payload)
        if deterministic is not None:
            record_route(str(deterministic.get("capability") or ""),
                         list(deterministic.get("matched_rules") or []))
            record_route_path("deterministic")
            logger.info(
                "capability_route capability=%s course_id=%s rule_ids=%s path=deterministic",
                deterministic.get("capability"), payload.course_id,
                ",".join(deterministic.get("matched_rules") or []),
            )
            return {**deterministic, "cache_hit": False}
        cached = route_cache.get(payload)
        if cached is not None:
            record_route(str(cached.get("capability") or ""), list(cached.get("matched_rules") or []))
            record_route_cache(True)
            record_route_path("cache")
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
            record_route_path(str(result.get("route_path") or "model"))
            logger.info(
                "capability_route capability=%s course_id=%s rule_ids=%s cache_hit=false",
                result.get("capability"), payload.course_id,
                ",".join(result.get("matched_rules") or []),
            )
            return result
        except (RoleRejected, ValueError):
            logger.exception("capability_route_failed")
            raise HTTPException(503, "能力路由模型暂不可用或未返回有效结果。") from None

    @app.post("/visual-apps/{phase}")
    async def visual_app(phase: visual_apps.Phase, payload: visual_apps.Request,
                         _: None = Depends(require_service), x_student_id: str = Header(default="")):
        verify_student(payload.student_id, x_student_id, visual_rate_limiter)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await visual_apps.run_app(settings, phase, payload, transport=shared_transport)
        except visual_apps.InvalidVisualResponse as exc:
            category = exc.code if isinstance(exc.code, str) and exc.code in _VISUAL_OUTPUT_REASONS else None
            contract = (exc.contract_detail if isinstance(exc.contract_detail, str)
                        and exc.contract_detail in visual_apps.PLAN_CHECK_CONTRACT_DETAILS else None)
            logger.warning("visual_invalid_output phase=%s category=%s contract=%s",
                           phase, category or "unknown", contract or "none")
            headers = {"X-Visual-Error": "invalid_output"}
            if category is not None:
                headers["X-Visual-Reason"] = category
            if contract is not None:
                headers["X-Visual-Contract"] = contract
            if exc.prompt_tokens is not None:
                headers["X-Visual-Prompt-Tokens"] = str(exc.prompt_tokens)
            if exc.completion_tokens is not None:
                headers["X-Visual-Completion-Tokens"] = str(exc.completion_tokens)
            raise HTTPException(503, "教学应用模型输出不符合协议", headers=headers) from None
        except (RoleRejected, ValueError) as exc:
            code = exc.code if isinstance(exc, RoleRejected) else None
            allowed = ("MODEL_BUSY", "MODEL_TIMEOUT", "MODEL_UNAVAILABLE", "MODEL_INCOMPLETE",
                       "MODEL_RESPONSE_INVALID", "MODEL_RESPONSE_TOO_LARGE", "MODEL_EMPTY_OUTPUT")
            if not isinstance(code, str) or (code not in allowed and not re.fullmatch(
                    r"MODEL_HTTP_[345][0-9]{2}", code)):
                code = "UNCLASSIFIED"
            headers = {"X-Visual-Failure": code}
            if isinstance(exc, ModelTimeout) and exc.stage in ("connect", "write", "read", "pool"):
                headers["X-Visual-Timeout-Stage"] = exc.stage
            if isinstance(exc, ModelOutputRejected):
                for name, count in (("Prompt", exc.prompt_tokens), ("Completion", exc.completion_tokens)):
                    if type(count) is int and 0 <= count <= 2**53 - 1:
                        headers[f"X-Visual-{name}-Tokens"] = str(count)
            logger.warning("visual_app_failed phase=%s category=%s timeout_stage=%s",
                           phase, code, headers.get("X-Visual-Timeout-Stage", "unknown"))
            raise HTTPException(503, "教学应用模型暂不可用或未返回有效结果。", headers=headers) from None

    @app.post("/visual-experiment/loop-feedback")
    async def visual_loop_feedback(payload: visual_loop_experiment.LoopFeedbackRequest,
                                   _: None = Depends(require_service),
                                   x_student_id: str = Header(default="")):
        if not settings.visual_loop_experiment_enabled:
            raise HTTPException(404, "实验反馈端点未启用")
        verify_student(payload.student_id, x_student_id, visual_rate_limiter)
        try:
            return visual_loop_experiment.run_loop_feedback(payload)
        except ValueError:
            logger.warning("visual_loop_feedback_invalid")
            raise HTTPException(422, "实验反馈输入不符合协议") from None

    @app.post("/visuals/plan")
    async def visual_plan(payload: VisualPlanInput, _: None = Depends(require_service),
                          x_student_id: str = Header(default="")):
        verify_student(payload.student_id, x_student_id, visual_rate_limiter)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await run_visual_plan(settings, payload, transport=shared_transport)
        except (RoleRejected, ValueError):
            logger.exception("visual_plan_failed")
            raise HTTPException(503, "互动图示规划模型暂不可用或未返回有效结果。") from None

    @app.post("/visuals/generate")
    async def visual_generate(payload: VisualGenerateInput, _: None = Depends(require_service),
                              x_student_id: str = Header(default="")):
        verify_student(payload.student_id, x_student_id, visual_rate_limiter)
        if not settings.api_key.get_secret_value():
            raise HTTPException(503, "模型尚未配置")
        try:
            return await run_visual_generate(settings, payload, transport=shared_transport)
        except (RoleRejected, ValueError):
            logger.exception("visual_generate_failed")
            raise HTTPException(503, "互动图示生成模型暂不可用或未返回有效 JSON。") from None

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
        return describe_service()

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
