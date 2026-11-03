"""展示人工编写的诊断契约样例，不执行诊断推理。"""
import json

from .roles.diagnosis import DiagnosisInput, DiagnosisResult, assess_trigger, validate_diagnosis_result
from .samples import ROOT
from .shared import CompletionPolicy, TrustedContext, make_call_record

DIAGNOSIS_SAMPLE_NAMES = ("stuck_after_help", "business_issue")


def load_diagnosis_sample(name: str) -> tuple[DiagnosisInput, TrustedContext, DiagnosisResult, dict]:
    if name not in DIAGNOSIS_SAMPLE_NAMES:
        raise ValueError("未知诊断契约样例")
    data = json.loads((ROOT / "samples" / "diagnosis" / f"{name}.json").read_text(encoding="utf-8"))
    if data.get("synthetic") is not True or data.get("contract_only") is not True:
        raise ValueError("诊断样例必须明确标记为合成契约示例")
    context = dict(data["trusted_context"])
    context["completion_policy"] = CompletionPolicy.model_validate(context["completion_policy"])
    return (
        DiagnosisInput.model_validate(data["input"]), TrustedContext(**context),
        DiagnosisResult.model_validate(data["example_result"]), data["expected"],
    )


def inspect_diagnosis_sample(name: str) -> dict:
    request, context, result, _ = load_diagnosis_sample(name)
    gate = assess_trigger(request, context)
    validate_diagnosis_result(request, context, result)
    record = make_call_record("diagnosis", result, result.status, context)
    return {
        "mode": "contract_example", "diagnosis_performed": False,
        "sample_id": name, "trigger_assessment": gate.model_dump(),
        "example_result": result.model_dump(), "call_record": record.model_dump(),
    }
