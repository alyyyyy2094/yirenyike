"""只投影已核对委托的调用字段，扩展失败审计不能携带原文或输入。"""
import re

from app.schemas.learning_planning import PlanningValidationFailure

_PROMPT_SHA256 = re.compile(r"^[a-f0-9]{64}$")


def safe_prompt_sha256(record) -> str | None:
    """只接受 64 位小写十六进制提示指纹；其他值不进入审计。"""
    value = record.get("prompt_sha256") if isinstance(record, dict) else None
    return value if isinstance(value, str) and _PROMPT_SHA256.fullmatch(value) else None


def planning_record(result, payload):
    expected = {k: v for k, v in payload['context'].items() if k not in ('trace_id', 'completion_policy', 'budget')}
    fallback = dict(outcome='MODEL_SERVICE_UNAVAILABLE', based_on=expected)
    record = result.get('call_record')
    if not isinstance(record, dict) or record.get('based_on') != expected:
        return fallback
    if record.get('role', 'planning') != 'planning' or record.get('trace_id', payload['context']['trace_id']) != payload['context']['trace_id']:
        return fallback
    safe = dict(based_on=expected)
    used = record.get('usage')
    valid_usage = (isinstance(used, dict) and set(used) == {'model_requests', 'tool_calls'} and
        type(used['model_requests']) is int and used['model_requests'] in (0, 1) and type(used['tool_calls']) is int and used['tool_calls'] == 0)
    if valid_usage:
        safe['usage'] = dict(used)
    for key in ('role', 'engine', 'model', 'decision_id', 'trace_id', 'outcome'):
        value = record.get(key)
        if isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9_.:-]{1,160}', value):
            safe[key] = value
    for key in ('prompt_tokens', 'completion_tokens'):
        if key in record:
            value = record[key]
            safe[key] = value if type(value) is int and value >= 0 else None
    if prompt_sha256 := safe_prompt_sha256(record):
        safe['prompt_sha256'] = prompt_sha256
    if valid_usage and record.get('cumulative_usage') == used:
        cumulative = record['cumulative_usage']
        if all(type(cumulative[k]) is int for k in used):
            safe['cumulative_usage'] = dict(used)
    error = result.get('error')
    # 旧简化回执仍可保存已知用量；新增诊断必须有完整角色、trace及1次模型回执。
    if (valid_usage and used['model_requests'] == 1 and result.get('success') is False and isinstance(error, dict) and
        record.get('role') == 'planning' and record.get('trace_id') == payload['context']['trace_id'] and
        record.get('outcome') == error.get('code') and record.get('validation_failure') is not None):
        try:
            detail = PlanningValidationFailure.model_validate(record['validation_failure'])
            policy = payload['model_input']['policy']
            modes = policy['prefix_modes'] + ['independent_check'] * policy['required_distinct_new_variants']
            if detail.rule == error.get('code') and detail.expected_modes == modes:
                safe['validation_failure'] = detail.model_dump()
        except (ValueError, KeyError, TypeError):
            pass  # 不合法的扩展审计丢弃，原失败及预留继续保存。
    return safe
