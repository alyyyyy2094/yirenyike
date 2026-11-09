"""后端专用的规划服务；独立于旧 SDK 样例入口，仅接受服务端可信委托。"""
from .local_replanning import LocalReplanInput, LocalReplanContext, LocalReplanRun, LlmLocalReplanner
import argparse
import hmac
import os
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI, Header, HTTPException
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
from .shared import CallBudget, CompletionPolicy, Contract, Identifier, ProposalBasis, TrustedContext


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


def create_app(settings: ModelSettings, token: SecretStr, agent=None, diagnosis_agent=None, tutoring_agent=None, goal_agent=None, section_qa_agent=None, section_tutoring_agent=None):
    app = FastAPI(title="学习规划 Agent 服务")
    planner = agent or LlmPlanningAgent(settings)
    generic_planner = GenericPlanningAgent(settings)
    diagnostician = diagnosis_agent or LlmDiagnosisAgent(settings)
    tutor = tutoring_agent or LlmTutoringAgent(settings)
    goaler = goal_agent or GoalUnderstandingAgent(settings)
    section_qa = section_qa_agent or LlmSectionQaAgent(settings)
    section_tutoring = section_tutoring_agent or LlmSectionTutoringAgent(settings)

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

    @app.get("/health")
    async def health():
        return {"status": "ok", "model_configured": bool(settings.api_key.get_secret_value()), "service_auth_configured": bool(token.get_secret_value())}

    @app.post("/plan", response_model=ModelPlanningRun)
    async def plan(payload: PlanningServiceRequest, x_service_token: str = Header(default=""), x_student_id: str = Header(default="")):
        if not token.get_secret_value() or not hmac.compare_digest(x_service_token, token.get_secret_value()):
            raise HTTPException(401, "服务认证失败")
        if x_student_id != payload.context.student_id:
            raise HTTPException(403, "可信委托与调用账号不一致")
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
