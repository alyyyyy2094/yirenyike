"""提示指纹只保存合法 SHA-256，不把模型原文或任意字段带进审计。"""
from app.services.learning_planning_audit import planning_record, safe_prompt_sha256

HASH = "a" * 64


def test_safe_prompt_sha256_accepts_only_lower_hex():
    assert safe_prompt_sha256({"prompt_sha256": HASH}) == HASH
    assert safe_prompt_sha256({"prompt_sha256": HASH.upper()}) is None
    assert safe_prompt_sha256({"prompt_sha256": "not-a-hash"}) is None
    assert safe_prompt_sha256({"prompt_sha256": 123}) is None
    assert safe_prompt_sha256(None) is None


def test_planning_record_keeps_prompt_hash():
    context = dict(student_id="101", course_id="10", command_request_id="req-1",
                   learning_run_id=None, task_version=0, goal_version=1,
                   snapshot_version=0, evidence_version=0, catalog_version=0,
                   trace_id="trace-1")
    based_on = {key: value for key, value in context.items()
                if key not in ("trace_id", "completion_policy", "budget")}
    result = {"call_record": dict(role="planning", trace_id="trace-1", based_on=based_on,
                                  usage=dict(model_requests=1, tool_calls=0),
                                  prompt_sha256=HASH)}
    safe = planning_record(result, {"context": context})
    assert safe["prompt_sha256"] == HASH
    assert "prompt_sha256" not in planning_record({"call_record": dict(result["call_record"], prompt_sha256="bad")},
                                                  {"context": context})
