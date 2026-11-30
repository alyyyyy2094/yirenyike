"""样例与契约检查；只有显式 llm-sample 命令读取模型配置并调用外部服务。"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .contracts import PlanningInput, PlanningProposal
from .diagnosis_samples import DIAGNOSIS_SAMPLE_NAMES, inspect_diagnosis_sample
from .role_registry import describe_roles, describe_service
from .roles.diagnosis import DiagnosisInput, DiagnosisResult
from .roles.tutoring import TutoringInput, TutoringResult
from .samples import ROOT, SAMPLE_NAMES, check_samples, run_sample
from .shared import CallRecord


def export_schemas(destination: Path) -> None:
    from .tool_decision import ToolDecision, ToolDecisionContext, ToolDecisionRequest
    from .llm_planning import ModelPlanningInput, ModelPlanningProposal, ModelCallRecord, ModelPlanningRun
    from .generic_planning import GenericModelInput, GenericProposal, GenericRun, GenericContext
    from .llm_diagnosis import DiagnosisModelInput, DiagnosisProposal, DiagnosisRun, DiagnosisContext
    from .llm_tutoring import TutoringModelInput, TutoringProposal, TutoringRun, TutoringContext
    from .section_qa import (
        SectionQaInput, SectionQaContext, SectionQaProposal, SectionQaRun,
        SectionQaSource, SectionQaError, SectionQaCallRecord,
    )
    from .section_tutoring import (
        SectionTutoringInput, SectionTutoringContext, SectionTutoringProposal, SectionTutoringRun,
        SectionTutoringSource, SectionTutoringError, SectionTutoringPrerequisite, SectionTutoringTurn,
        SectionTutoringCallRecord,
    )
    from .local_replanning import LocalReplanInput, LocalReplanContext, LocalReplanProposal, LocalReplanRun
    from .goal_understanding import (
        GoalCallRecord, GoalClarification, GoalConstraint, GoalInventory, GoalSpan, GoalSummaryDraft,
        GoalUnderstandContext, GoalUnderstandInput, GoalUnderstandRun,
    )
    from .drawing_intent import (
        DrawingCallRecord, DrawingIntentContext, DrawingIntentDraft, DrawingIntentInput, DrawingIntentRun,
        DrawingTarget,
    )
    from .agent_contracts import (
        CapabilityRouteDecision, RouteCapabilityInput, TeachingStepDecision, TeachingStepInput,
        WorkspaceDecision, WorkspaceStepInput,
    )
    destination.mkdir(parents=True, exist_ok=True)
    for model in (ToolDecision, ToolDecisionContext, ToolDecisionRequest, LocalReplanInput, LocalReplanContext, LocalReplanProposal, LocalReplanRun, PlanningInput, PlanningProposal, DiagnosisInput, DiagnosisResult, TutoringInput, TutoringResult, CallRecord,
                  ModelPlanningInput, ModelPlanningProposal, ModelCallRecord, ModelPlanningRun,
                  GenericModelInput, GenericProposal, GenericRun, GenericContext,
                  DiagnosisModelInput, DiagnosisProposal, DiagnosisRun, DiagnosisContext,
                  TutoringModelInput, TutoringProposal, TutoringRun, TutoringContext,
                  SectionQaInput, SectionQaContext, SectionQaProposal, SectionQaRun,
                  SectionQaSource, SectionQaError, SectionQaCallRecord,
                  SectionTutoringInput, SectionTutoringContext, SectionTutoringProposal, SectionTutoringRun,
                  SectionTutoringSource, SectionTutoringError, SectionTutoringPrerequisite, SectionTutoringTurn,
                  SectionTutoringCallRecord,
                  GoalSpan, GoalConstraint, GoalInventory, GoalSummaryDraft,
                  GoalClarification, GoalUnderstandInput, GoalUnderstandContext, GoalCallRecord, GoalUnderstandRun,
                  DrawingTarget, DrawingIntentDraft, DrawingIntentInput, DrawingIntentContext,
                  DrawingCallRecord, DrawingIntentRun,
                  TeachingStepInput, TeachingStepDecision, RouteCapabilityInput, CapabilityRouteDecision,
                  WorkspaceStepInput, WorkspaceDecision):
        (destination / f"{model.__name__}.schema.json").write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="学习 Agent：离线样例与显式模型试调用")
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help="运行一个合成样例")
    sample.add_argument("name", choices=SAMPLE_NAMES)
    commands.add_parser("check-samples", help="核对全部共享样例的预期结果")
    commands.add_parser("export-schemas", help="导出规划、诊断、辅导及调用记录契约")
    commands.add_parser("describe-roles", help="查看三个角色当前实现状态")
    commands.add_parser("describe-capabilities", help="查看角色—能力—端点注册表")
    diagnosis = commands.add_parser("diagnosis-sample", help="查看诊断契约示例，不执行诊断")
    diagnosis.add_argument("name", choices=DIAGNOSIS_SAMPLE_NAMES)
    model_sample = commands.add_parser("llm-sample", help="显式调用配置的真实模型，输入仍为合成样例")
    model_sample.add_argument("name", choices=SAMPLE_NAMES)
    model_sample.add_argument("--env-file", type=Path)
    model_sample.add_argument("--model", help="覆盖本次调用的模型名")
    args = parser.parse_args()
    if args.command == "sample":
        result = run_sample(args.name)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["success"] else 2
    if args.command == "check-samples":
        return 1 if check_samples() else 0
    if args.command == "describe-roles":
        print(json.dumps(describe_roles(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "describe-capabilities":
        print(json.dumps(describe_service(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "diagnosis-sample":
        print(json.dumps(inspect_diagnosis_sample(args.name), ensure_ascii=False, indent=2))
        return 0
    if args.command == "llm-sample":
        from .llm_planning import LlmPlanningAgent
        from .llm_samples import load_model_sample
        from .settings import ModelSettings
        try:
            if args.env_file is not None and not args.env_file.is_file():
                raise ValueError("配置文件不存在")
            settings = ModelSettings.from_environment(args.env_file)
            if args.model is not None:
                settings = ModelSettings.model_validate({**settings.model_dump(), "model": args.model})
        except (ValueError, OSError):
            print(json.dumps({"success": False, "error": {"code": "MODEL_CONFIG_INVALID", "message": "本地模型配置无效，请按工程说明核对"}}, ensure_ascii=False))
            return 2
        model_input, context = load_model_sample(args.name)
        result = asyncio.run(LlmPlanningAgent(settings).plan(model_input, context))
        print(result.model_dump_json(indent=2))
        return 0 if result.success else 2
    export_schemas(ROOT / "schemas")
    print("已导出三个角色和调用记录的 JSON Schema")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
