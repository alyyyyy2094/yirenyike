"""开放工作台单次诊断采集。先做无鉴权预检，不启动服务、不授权调用、不自动重试。"""
import asyncio
import hashlib
import json
import re
import time
from pathlib import Path

import httpx

from app.services.planning_client import (
    _VISUAL_TOKEN_MAX, _visual_invalid_reason, _visual_invalid_usage,
)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("重复字段")
    return obj


def _failure(headers):
    values = headers.get_list("X-Visual-Failure")
    if len(values) == 1 and re.fullmatch(
        r"MODEL_(?:BUSY|TIMEOUT|UNAVAILABLE|INCOMPLETE|RESPONSE_INVALID|"
        r"RESPONSE_TOO_LARGE|EMPTY_OUTPUT|HTTP_[345][0-9]{2})", values[0]
    ):
        return values[0]
    return "UNCLASSIFIED"


def _usage(counts):
    usage = {}
    for key in ("prompt_tokens", "completion_tokens"):
        value = counts.get(key)
        usage[key] = value if type(value) is int and 0 <= value <= _VISUAL_TOKEN_MAX else None
    # 保留原始双零计数，但它不能证明本次请求没有消耗。
    total = None if None in usage.values() else sum(usage.values()) or None
    return usage, total


def provider_failure(response: httpx.Response | None, error: Exception | None = None) -> dict:
    """直连实验已发送一次后的失败回执。仅接收完成读取的响应或传输异常，绝不重试。"""
    status = response.status_code if response is not None else None
    stage = category = parameter = None
    counts = {}
    if response is not None:
        if status == 200:
            raise ValueError("成功响应应走原有制品与用量核验")
        failure = "http"
        data = None
        if len(response.content) <= 1_000_000:
            try:
                data = json.loads(response.content, object_pairs_hook=_unique)
            except (ValueError, RecursionError):
                pass
        if isinstance(data, dict):
            if isinstance(data.get("usage"), dict):
                counts = data["usage"]
            detail = data.get("error")
            if isinstance(detail, dict):
                # 仅采信明确枚举，不截取或推断自由文本中的原因。
                for field in ("code", "type"):
                    value = detail.get(field)
                    if value in ("invalid_request_error", "invalid_parameter", "context_length_exceeded",
                                 "rate_limit_exceeded", "insufficient_quota", "authentication_error",
                                 "server_error", "content_filter"):
                        category = value
                        break
                if detail.get("param") in ("model", "messages", "max_tokens", "thinking",
                                           "reasoning_effort", "response_format", "stream"):
                    parameter = detail["param"]
    elif getattr(error, "code", None) == "MODEL_TIMEOUT":
        failure = "timeout"
        value = getattr(error, "stage", None)
        stage = value if value in ("connect", "read", "write", "pool") else "unknown"
    elif isinstance(error, TimeoutError):
        failure, stage = "timeout", "deadline"
    else:
        failure = "no_response"
    usage, total = _usage(counts)
    return dict(http=status, failure=failure, category=category, parameter=parameter,
                timeout_stage=stage, usage=usage, total_tokens=total, pending=int(response is None),
                calls=1, unknown_calls=int(total is None), retry=False,
                stop="unknown_usage" if total is None else "failure")


def collect(response: httpx.Response | None, *, limit: int) -> dict:
    """只保留内部分类与用量。诊断完成也不允许据此继续下一次调用。"""
    if type(limit) is not int or not 0 < limit <= 100000:
        raise ValueError("单任务剩余令牌上限无效")
    status = response.status_code if response is not None else None
    failure = "NO_RESPONSE"
    reason = None
    timeout_stage = None
    counts = {}
    if status == 503:
        headers = response.headers
        failure = "UNCLASSIFIED"
        if "X-Visual-Error" not in headers:
            failure = _failure(headers)
            if failure == "MODEL_TIMEOUT":
                stages = headers.get_list("X-Visual-Timeout-Stage")
                if len(stages) == 1 and stages[0] in ("connect", "write", "read", "pool"):
                    timeout_stage = stages[0]
            if len(headers.get_list("X-Visual-Failure")) == 1 and failure in {
                "MODEL_INCOMPLETE", "MODEL_EMPTY_OUTPUT", "MODEL_RESPONSE_INVALID"
            }:
                counts = _visual_invalid_usage(response) or {}
        elif (headers.get_list("X-Visual-Error") == ["invalid_output"]
              and "X-Visual-Failure" not in headers):
            failure = "INVALID_OUTPUT"
            reason = _visual_invalid_reason(response)
            counts = _visual_invalid_usage(response) or {}
    elif status == 200:
        failure = "INVALID_ENVELOPE"
        try:
            data = json.loads(response.content, object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            data = None
        if (isinstance(data, dict) and isinstance(data.get("usage"), dict)
                and not any(k in response.headers for k in ("X-Visual-Failure", "X-Visual-Error"))):
            counts = data["usage"]
            if isinstance(data.get("html"), str) and data["html"].strip():
                failure = None
    elif status is not None:
        failure = "AGENT_HTTP_ERROR"
    usage, total = _usage(counts)
    stop = ("unknown_usage" if total is None else "budget" if total >= limit else
            "failure" if failure else "diagnostic_complete")
    return dict(status=status, failure=failure, timeout_stage=timeout_stage, reason=reason, usage=usage,
                total_tokens=total, cost_rmb=None, stop=stop, retry=False)


def _write(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False)


async def preflight(settings) -> dict:
    """两次独立建连，使用与模型一致的证书和代理路径，不发送密钥或题目。"""
    from learning_agent.llm_planning import SharedModelClient
    from learning_agent.settings import ModelSettings

    checks = []
    if not isinstance(settings, ModelSettings) or settings.base_url.rstrip("/") != "https://api.deepseek.com":
        return dict(passed=False, failure="UNSUPPORTED_ENDPOINT", checks=checks)
    clean = ModelSettings(model_proxy=settings.model_proxy)
    for seconds in (15, 5):
        pool = SharedModelClient(clean)
        check = dict(connect_seconds=seconds, status=None)
        checks.append(check)
        start = time.monotonic()
        try:
            client = await pool.get()
            timeout = httpx.Timeout(connect=seconds, read=5, write=5, pool=5)
            response = await asyncio.wait_for(
                client.head("https://api.deepseek.com/chat/completions",
                            timeout=timeout, follow_redirects=False),
                timeout=seconds + 5,
            )
            check["status"] = response.status_code
            if response.status_code != 401:
                return dict(passed=False, failure="UNEXPECTED_STATUS", checks=checks)
        except (httpx.HTTPError, OSError, TimeoutError) as exc:
            failure = {httpx.ConnectTimeout: "CONNECT_TIMEOUT", httpx.ReadTimeout: "READ_TIMEOUT",
                       TimeoutError: "DEADLINE"}.get(type(exc), "TRANSPORT_ERROR")
            return dict(passed=False, failure=failure, checks=checks)
        finally:
            check["elapsed_ms"] = round((time.monotonic() - start) * 1000)
            await pool.aclose()
    return dict(passed=True, failure=None, checks=checks)


async def capture_once(directory: Path, request: dict, receive, *, limit: int, settings) -> dict:
    """外层负责授权、冻结请求及安全校验。只给已批准的单次 compose 委托记账。"""
    missing = collect(None, limit=limit)
    body = json.dumps(request, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    directory.mkdir()
    probe = await preflight(settings)
    _write(directory / "preflight.json", probe)
    if not probe["passed"]:
        row = dict(missing, failure="PREFLIGHT_BLOCKED", stop="infrastructure", dispatched=False)
        _write(directory / "result.json", row)
        return row
    _write(directory / "started.json", dict(time=time.time(), phase="compose", limit=limit,
                                            request_sha256=hashlib.sha256(body).hexdigest(),
                                            usage=missing["usage"]))
    row = missing
    try:
        row = collect(await receive(request), limit=limit)
    finally:
        _write(directory / "result.json", row)
    return row
