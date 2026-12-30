"""首次 tests 无效重试：内部固定分类白名单、通用回退、账单与定向提示。"""
import asyncio
import copy
import json

import httpx
import pytest
from fastapi import HTTPException

from app.services import visual_pipeline as pipeline
from app.services.planning_client import (
    VISUAL_CONTRACT_DETAILS,
    VISUAL_OUTPUT_REASONS,
    InvalidVisualOutput,
    PlanningClient,
    set_shared_http_client,
)

SENTINEL = "上游原文哨兵-do-not-leak"
GENERIC = pipeline._TESTS_RETRY_GENERIC
HINT_TERMS = {
    "json_object": "JSON 语法",
    "schema": "用例结构",
    "sequence_schema": "sequence",
    "undeclared_text": "mixed",
    "contract": "契约",
}


def run_client_post(path, *, status, headers, json_body=None):
    async def run():
        def handler(request):
            return httpx.Response(status, headers=headers, json=json_body)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            set_shared_http_client(client)
            try:
                try:
                    result = await PlanningClient()._post(
                        path, {"probe": 1}, student=1, timeout=5, max_bytes=2048, label="测试")
                    return result, None
                except HTTPException as exc:
                    return None, exc
            finally:
                set_shared_http_client(None)

    return asyncio.run(run())


def _header_pair(name, value):
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        return (name.encode("ascii"), value.encode("utf-8"))
    return (name, value)


def invalid_headers(*pairs):
    return [_header_pair("X-Visual-Error", "invalid_output"),
            *(_header_pair(name, value) for name, value in pairs)]


# ---------- PlanningClient：分类头白名单 ----------

def test_visual_output_reasons_are_the_fixed_enum():
    assert VISUAL_OUTPUT_REASONS == frozenset(
        {"json_object", "schema", "sequence_schema", "undeclared_text", "contract"})


def test_visual_contract_details_are_the_fixed_enum():
    assert VISUAL_CONTRACT_DETAILS == frozenset(
        {"plan_check_ids", "plan_check_continuation", "plan_check_correction"})


@pytest.mark.parametrize("detail", sorted(VISUAL_CONTRACT_DETAILS))
def test_planning_client_accepts_whitelisted_contract_detail(detail):
    result, exc = run_client_post(
        "/visual-apps/plan_check", status=503,
        headers=invalid_headers(("X-Visual-Reason", "contract"),
                                ("X-Visual-Contract", detail)),
        json_body={"detail": SENTINEL},
    )
    assert result is None
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.reason == "contract"
    assert exc.contract_detail == detail
    assert not exc.headers
    assert SENTINEL not in str(exc)


@pytest.mark.parametrize("pairs", [
    [("X-Visual-Reason", "contract")],
    [("X-Visual-Reason", "contract"), ("X-Visual-Contract", f"injected-{SENTINEL}")],
    [("X-Visual-Reason", "contract"), ("X-Visual-Contract", "plan_check_ids"),
     ("X-Visual-Contract", "plan_check_ids")],
    [("X-Visual-Reason", "contract"), ("X-Visual-Contract", "PLAN_CHECK_IDS")],
    [("X-Visual-Reason", "contract"), ("X-Visual-Contract", "plan_check_ids ")],
    [("X-Visual-Reason", "contract"), ("X-Visual-Contract", "plan_check_ids" + "x" * 40)],
])
def test_malformed_or_missing_contract_detail_is_ignored(pairs):
    _, exc = run_client_post(
        "/visual-apps/plan_check", status=503,
        headers=invalid_headers(*pairs),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.reason == "contract"
    assert exc.contract_detail is None
    assert SENTINEL not in str(exc)


@pytest.mark.parametrize("reason", sorted(VISUAL_OUTPUT_REASONS))
def test_planning_client_accepts_whitelisted_reason(reason):
    result, exc = run_client_post(
        "/visual-apps/tests", status=503,
        headers=invalid_headers(("X-Visual-Reason", reason)),
        json_body={"detail": SENTINEL},
    )
    assert result is None
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.status_code == 503
    assert exc.reason == reason
    assert exc.detail == "教学应用模型输出不符合协议"
    assert not exc.headers
    assert SENTINEL not in str(exc)
    assert SENTINEL not in str(exc.detail)


@pytest.mark.parametrize("pairs", [
    [],
    [("X-Visual-Reason", f"injected-{SENTINEL}")],
    [("X-Visual-Reason", "schema"), ("X-Visual-Reason", "schema")],
    [("x-visual-reason", "schema"), ("X-VISUAL-REASON", "schema")],
    [("X-Visual-Reason", "schema"), ("X-Visual-Reason", "contract")],
    [("X-Visual-Reason", " schema")],
    [("X-Visual-Reason", "schema ")],
    [("X-Visual-Reason", "SCHEMA")],
    [("X-Visual-Reason", "schema,contract")],
    [("X-Visual-Reason", "")],
    [("X-Visual-Reason", "schema" + "x" * 64)],
    [("X-Visual-Reason", "s" * 500)],
])
def test_malicious_duplicate_long_or_missing_reason_falls_back(pairs):
    _, exc = run_client_post(
        "/visual-apps/tests", status=503,
        headers=invalid_headers(*pairs),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.reason is None
    assert not exc.headers
    assert SENTINEL not in str(exc)
    assert SENTINEL not in str(exc.headers)


@pytest.mark.parametrize("path,status,headers,typed", [
    ("/visual-apps/tests", 200,
     invalid_headers(("X-Visual-Reason", "schema")), False),
    ("/visual-apps/tests", 503,
     [("X-Visual-Reason", "schema")], False),
    ("/visual-apps/tests", 503,
     [("X-Visual-Error", "other"), ("X-Visual-Reason", "schema")], False),
    ("/visual-apps/tests", 429,
     invalid_headers(("X-Visual-Reason", "schema")), False),
    ("/v2/plan", 503,
     invalid_headers(("X-Visual-Reason", "schema")), False),
])
def test_reason_only_reads_in_internal_invalid_output_channel(path, status, headers, typed):
    result, exc = run_client_post(path, status=status, headers=headers, json_body={"answer": "ok"})
    if status == 200:
        assert result == {"answer": "ok"}
        assert exc is None
        return
    assert result is None
    assert isinstance(exc, InvalidVisualOutput) is typed
    if isinstance(exc, InvalidVisualOutput):
        assert exc.reason is None
    assert not exc.headers


def test_reason_and_usage_headers_stay_independent():
    _, exc = run_client_post(
        "/visual-apps/tests", status=503,
        headers=invalid_headers(
            ("X-Visual-Reason", "undeclared_text"),
            ("X-Visual-Prompt-Tokens", "7"),
        ),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.reason == "undeclared_text"
    assert exc.usage == {"prompt_tokens": 7}
    assert not exc.headers
    assert SENTINEL not in str(exc)


# ---------- 定向提示辅助函数 ----------

def test_tests_retry_issues_targeted_by_category_and_generic_fallback():
    assert set(pipeline._TESTS_RETRY_HINTS) == VISUAL_OUTPUT_REASONS
    for reason in sorted(VISUAL_OUTPUT_REASONS):
        issues = pipeline.tests_retry_issues(reason)
        assert issues == pipeline.tests_retry_issues(reason)
        assert len(issues) == 1
        assert HINT_TERMS[reason] in issues[0]
        assert GENERIC in issues[0]
        assert "保留全部必验条件与算法预期" in issues[0]
        assert "不得删除断言或改变预期" in issues[0]
        assert issues[0] != GENERIC
    for bad in (None, "", "unknown", "schema ", "SCHEMA", "s" * 500, SENTINEL):
        assert pipeline.tests_retry_issues(bad) == [GENERIC]
        assert SENTINEL not in pipeline.tests_retry_issues(bad)[0]


# ---------- visual_pipeline：真实 PlanningClient + MockTransport ----------

def slot_def():
    return dict(
        id="a", delivery="component", required_actions=[], state_schema="v1",
        acceptance=[dict(id="c", check="一致")],
    )


def install_browser(monkeypatch):
    seen = []

    async def inspect(html, cases):
        seen.append((html, cases))
        if cases is None:
            return dict(controls=[{"id": "go"}], initial={"n": 0})
        return [dict(ok=True, matched=True, after="hash", layout={})]

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    return seen


def plan_body():
    return dict(
        intent={"data_policy": "exact"},
        plan={"slots": [slot_def()]},
        usage={"prompt_tokens": 10, "completion_tokens": 2},
    )


def compose_body(payload):
    return dict(
        html="<div>示例</div>", runtime_version="2", title="实验",
        slot_id="a", state_schema="v1", plan_hash=payload["plan_hash"],
        usage={"prompt_tokens": 12, "completion_tokens": 4},
    )


def success_cases_body():
    return dict(
        cases=[dict(name="步骤", steps=[dict(action="click", selector="#go")], expected={"n": 1})],
        usage={"prompt_tokens": 9, "completion_tokens": 3},
    )


def review_body():
    return dict(
        verdict="pass",
        checks=[dict(id="c", status="pass", reason="证据一致")],
        usage={"prompt_tokens": 6, "completion_tokens": 2},
    )


def make_handler(calls, *, failures=1, reason_headers=(), token_headers=()):
    def handler(request):
        payload = json.loads(request.content.decode("utf-8"))
        phase = request.url.path.rsplit("/", 1)[-1]
        calls.append((phase, payload))
        if phase == "plan":
            return httpx.Response(200, json=plan_body())
        if phase == "compose":
            return httpx.Response(200, json=compose_body(payload))
        if phase == "tests":
            attempt = sum(1 for name, _ in calls if name == "tests")
            if attempt <= failures:
                return httpx.Response(
                    503,
                    headers=invalid_headers(*reason_headers, *token_headers),
                    content=json.dumps({"detail": SENTINEL, "raw": SENTINEL}).encode("utf-8"),
                )
            return httpx.Response(200, json=success_cases_body())
        if phase == "review":
            return httpx.Response(200, json=review_body())
        raise AssertionError(f"未预期阶段 {phase}")

    return handler


async def run_generate(handler, *, strict=False, **extra):
    payload = dict(stu_id=1, instruction="单步操作", context={}, **extra)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        set_shared_http_client(client)
        try:
            return await pipeline.generate(payload, strict_experiment=strict)
        finally:
            set_shared_http_client(None)


def payloads_for_tests(calls):
    return [payload for phase, payload in calls if phase == "tests"]


@pytest.mark.parametrize("reason", sorted(VISUAL_OUTPUT_REASONS))
def test_pipeline_targeted_retry_and_success_recovery(monkeypatch, reason):
    seen = install_browser(monkeypatch)
    calls = []
    handler = make_handler(
        calls, failures=1,
        reason_headers=[("X-Visual-Reason", reason)],
        token_headers=[("X-Visual-Prompt-Tokens", "8"), ("X-Visual-Completion-Tokens", "2")],
    )

    result = asyncio.run(run_generate(handler))

    assert [phase for phase, _ in calls] == ["plan", "compose", "tests", "tests", "review"]
    first, second = payloads_for_tests(calls)
    assert "issues" not in first
    assert second["issues"] == pipeline.tests_retry_issues(reason)
    assert HINT_TERMS[reason] in second["issues"][0]
    assert second["artifact"] == first["artifact"]
    assert second["observations"] == first["observations"]
    assert [cases for _, cases in seen][1] is not None
    assert result[0]["slot_id"] == "a"
    assert result[0]["verification"]["usage"]["calls"] == 5
    assert result[0]["verification"]["usage"]["tests_calls"] == 2
    assert result[0]["verification"]["usage"]["tests_prompt_tokens"] == 8 + 9
    assert result[0]["verification"]["usage"]["tests_completion_tokens"] == 2 + 3
    assert result[0]["verification"]["usage"]["tokens"] == 12 + 16 + 10 + 12 + 8
    assert result[0]["verification"]["usage"].get("unknown_calls", 0) == 0
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)
    assert SENTINEL not in json.dumps(second, ensure_ascii=False)


@pytest.mark.parametrize("reason_headers", [
    [],
    [("X-Visual-Reason", f"injected-{SENTINEL}")],
    [("X-Visual-Reason", "schema"), ("X-Visual-Reason", "schema")],
    [("X-Visual-Reason", "schema" + "x" * 200)],
])
def test_pipeline_legacy_or_malicious_reason_uses_generic_hint(monkeypatch, reason_headers):
    install_browser(monkeypatch)
    calls = []
    handler = make_handler(
        calls, failures=1, reason_headers=reason_headers,
        token_headers=[("X-Visual-Prompt-Tokens", "8"), ("X-Visual-Completion-Tokens", "2")],
    )

    result = asyncio.run(run_generate(handler))

    assert [phase for phase, _ in calls] == ["plan", "compose", "tests", "tests", "review"]
    first, second = payloads_for_tests(calls)
    assert "issues" not in first
    assert second["issues"] == [GENERIC]
    assert result[0]["slot_id"] == "a"
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)
    assert SENTINEL not in json.dumps(second, ensure_ascii=False)


def test_pipeline_legacy_service_missing_usage_counts_unknown_once(monkeypatch):
    install_browser(monkeypatch)
    calls = []
    handler = make_handler(calls, failures=1, reason_headers=[], token_headers=[])

    result = asyncio.run(run_generate(handler))

    usage = result[0]["verification"]["usage"]
    assert [phase for phase, _ in calls] == ["plan", "compose", "tests", "tests", "review"]
    assert payloads_for_tests(calls)[1]["issues"] == [GENERIC]
    assert usage["calls"] == 5
    assert usage["tests_calls"] == 2
    assert usage["tokens"] == 12 + 16 + 0 + 12 + 8
    assert usage["unknown_calls"] == 1
    assert usage["tests_unknown_calls"] == 1


def test_pipeline_second_failure_stops_without_third_call_and_bills_both(monkeypatch):
    install_browser(monkeypatch)
    calls = []
    events = []

    async def account(usage, delta):
        events.append((copy.deepcopy(usage), delta))

    handler = make_handler(
        calls, failures=2,
        reason_headers=[("X-Visual-Reason", "schema")],
        token_headers=[("X-Visual-Prompt-Tokens", "8"), ("X-Visual-Completion-Tokens", "2")],
    )

    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(run_generate(handler, record_usage=account))

    assert [phase for phase, _ in calls] == ["plan", "compose", "tests", "tests"]
    first, second = payloads_for_tests(calls)
    assert "issues" not in first
    assert second["issues"] == pipeline.tests_retry_issues("schema")
    cause = caught.value.__cause__
    assert isinstance(cause, InvalidVisualOutput)
    assert cause.status_code == 503
    assert cause.reason == "schema"
    assert cause.detail == "教学应用模型输出不符合协议"
    assert not cause.headers
    assert SENTINEL not in str(cause)
    final = events[-1][0]
    assert final["calls"] == 4
    assert final["tests_calls"] == 2
    assert final["tokens"] == 12 + 16 + 10 + 10
    assert final.get("unknown_calls", 0) == 0
    assert final["repairs"] == 0
    assert [delta for _, delta in events].count(-1) == 4


def test_pipeline_rate_limit_during_tests_is_not_retried(monkeypatch):
    install_browser(monkeypatch)
    calls = []

    def handler(request):
        payload = json.loads(request.content.decode("utf-8"))
        phase = request.url.path.rsplit("/", 1)[-1]
        calls.append((phase, payload))
        if phase == "plan":
            return httpx.Response(200, json=plan_body())
        if phase == "compose":
            return httpx.Response(200, json=compose_body(payload))
        if phase == "tests":
            return httpx.Response(
                429,
                headers=invalid_headers(("X-Visual-Reason", "schema")),
                content=json.dumps({"detail": SENTINEL}).encode("utf-8"),
            )
        raise AssertionError(f"未预期阶段 {phase}")

    with pytest.raises(HTTPException) as caught:
        asyncio.run(run_generate(handler))

    assert caught.value.status_code == 429
    assert caught.value.detail == "教学应用调用受限，请稍后重试"
    assert not caught.value.headers
    assert SENTINEL not in str(caught.value)
    assert [phase for phase, _ in calls] == ["plan", "compose", "tests"]
    assert "issues" not in payloads_for_tests(calls)[0]


def test_cancel_during_tests_retry_keeps_cancellation_and_ledger(monkeypatch):
    install_browser(monkeypatch)

    async def run():
        entered = asyncio.Event()
        blocker = asyncio.Event()
        calls = []
        events = []

        async def account(usage, delta):
            events.append((copy.deepcopy(usage), delta))

        async def handler(request):
            payload = json.loads(request.content.decode("utf-8"))
            phase = request.url.path.rsplit("/", 1)[-1]
            calls.append(phase)
            if phase == "plan":
                return httpx.Response(200, json=plan_body())
            if phase == "compose":
                return httpx.Response(200, json=compose_body(payload))
            if phase == "tests":
                attempt = calls.count("tests")
                if attempt == 1:
                    return httpx.Response(
                        503,
                        headers=invalid_headers(
                            ("X-Visual-Reason", "schema"),
                            ("X-Visual-Prompt-Tokens", "8"),
                            ("X-Visual-Completion-Tokens", "2"),
                        ),
                        content=json.dumps({"detail": SENTINEL}).encode("utf-8"),
                    )
                entered.set()
                await blocker.wait()
                return httpx.Response(200, json=success_cases_body())
            raise AssertionError(f"未预期阶段 {phase}")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            set_shared_http_client(client)
            try:
                payload = dict(
                    stu_id=1, instruction="单步操作", context={}, record_usage=account)
                task = asyncio.create_task(pipeline.generate(payload))
                await entered.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                assert task.cancelled()
            finally:
                set_shared_http_client(None)
        return calls, events

    calls, events = asyncio.run(run())
    assert calls == ["plan", "compose", "tests", "tests"]
    assert [delta for _, delta in events][-1] == 0
    assert events[-1][0]["calls"] == 4
    assert events[-1][0]["tests_calls"] == 2
    assert events[-1][0]["tests_unknown_calls"] == 1


@pytest.mark.parametrize("detail,term", [
    ("cumulative_kind", "number"), ("cumulative_scope", "last_operation"),
    ("text_kind", "mixed"), ("text_labels", "labels"),
    ("fields_bytes", "8192"), ("html_bytes", "65536"),
    ("plan_check_ids", "制品契约校验失败"), (SENTINEL, "制品契约校验失败"),
    ("duplicate", "制品契约校验失败"),
])
@pytest.mark.parametrize("strict", [False, True])
def test_compose_contract_retry(monkeypatch, detail, term, strict):
    install_browser(monkeypatch)
    calls = []
    success = make_handler(calls, failures=0)

    def handler(request):
        if request.url.path.endswith("/compose") and len(calls) == 1:
            calls.append(("compose", json.loads(request.content)))
            details = ["text_kind"] * 2 if detail == "duplicate" else [detail]
            return httpx.Response(503, headers=invalid_headers(
                ("X-Visual-Reason", "contract"), ("X-Visual-Prompt-Tokens", "8"),
                ("X-Visual-Completion-Tokens", "2"),
                *(("X-Visual-Contract", code) for code in details)), json={"detail": SENTINEL})
        return success(request)

    if strict and detail not in pipeline.VISUAL_PRODUCT_HINTS:
        with pytest.raises(ValueError):
            asyncio.run(run_generate(handler, strict=True))
        assert len(calls) == 2
        return
    result = asyncio.run(run_generate(handler, strict=strict))
    assert [phase for phase, _ in calls] == ["plan", "compose", "compose", "tests", "review"]
    assert term in calls[2][1]["issues"][0]
    assert SENTINEL not in str(calls)
    assert all("issues" not in body for i, (_, body) in enumerate(calls) if i != 2)
    usage = result[0]["verification"]["usage"]
    assert (usage["calls"], usage["repairs"], usage["tokens"]) == (5, 1, 58)


@pytest.mark.parametrize("phase,reason", [("plan_check", "contract"), ("repair", "contract"),
                                           ("compose", "schema")])
def test_product_detail_is_scoped(phase, reason):
    _, exc = run_client_post("/visual-apps/" + phase, status=503,
                             headers=invalid_headers(("X-Visual-Reason", reason),
                                                     ("X-Visual-Contract", "text_kind")),
                             json_body={})
    assert exc.contract_detail is None


@pytest.mark.parametrize("cost,attempts,stop", [
    (None, 3, "invalid"), (10000, 3, "invalid"), (30000, 3, "invalid"),
    (45000, 2, "reserve"), (60000, 1, "reserve"), (90000, 1, "reserve"),
    (99988, 1, "reserve"), (99989, 1, "settlement"), ((10000, 91000), 2, "settlement"),
])
def test_compose_budget(monkeypatch, cost, attempts, stop):
    """记录通用流程的实际预估与结算边界，未知用量继续重试不适用于付费实验。"""
    assert pipeline.review_budget.TOKEN_LIMIT == 100000
    costs = cost if isinstance(cost, tuple) else (cost,) * attempts
    install_browser(monkeypatch)
    calls, events = [], []

    async def account(usage, delta):
        events.append((copy.deepcopy(usage), delta))

    def handler(request):
        phase = request.url.path.rsplit("/", 1)[-1]
        calls.append(phase)
        if phase == "plan":
            return httpx.Response(200, json=plan_body())
        assert phase == "compose"
        current = costs[len(calls) - 2]
        tokens = [] if current is None else [
            ("X-Visual-Prompt-Tokens", "1000"),
            ("X-Visual-Completion-Tokens", str(current - 1000)),
        ]
        return httpx.Response(503, headers=invalid_headers(
            ("X-Visual-Reason", "contract"), ("X-Visual-Contract", "text_kind"), *tokens),
            json={})

    error = pipeline.BudgetExceeded if stop == "settlement" else ValueError
    with pytest.raises(error) as caught:
        asyncio.run(run_generate(handler, record_usage=account))
    assert calls == ["plan"] + ["compose"] * attempts
    assert sum(delta for _, delta in events) == 0
    final = events[-1][0]
    assert final["compose_calls"] == attempts
    assert final["tokens"] == 12 + sum(value for value in costs if value is not None)
    assert final.get("unknown_calls", 0) == costs.count(None)
    if stop == "settlement":
        assert final["tokens"] > 100000
    else:
        cause = InvalidVisualOutput if stop == "invalid" else pipeline.BudgetExceeded
        assert isinstance(caught.value.__cause__, cause)


@pytest.mark.parametrize("prompt,completion,count,reason", [
    (None, None, 1, "unknown_usage"), (200, None, 1, "unknown_usage"),
    (None, 300, 1, "unknown_usage"), (0, 0, 1, "unknown_usage"),
    (1000, 98988, 1, "tokens_insufficient"), (1000, 98989, 1, "usage_exceeded"),
    (1000, 72000, 1, "tokens_insufficient"), (1000, 89000, 1, "tokens_insufficient"), (1000, 9000, 2, None),
    (1000, 9000, 2, "usage_exceeded"),
])
def test_strict_compose_budget(monkeypatch, prompt, completion, count, reason):
    install_browser(monkeypatch)
    calls, events = [], []

    async def account(usage, delta):
        events.append((usage, delta))

    def handler(request):
        phase = request.url.path.rsplit("/", 1)[-1]
        calls.append(phase)
        if phase == "plan":
            return httpx.Response(200, json=plan_body())
        assert phase == "compose"
        output = 90000 if len(calls) == 3 and reason else completion
        tokens = [(f"X-Visual-{key}-Tokens", str(value)) for key, value in
                  (("Prompt", prompt), ("Completion", output)) if value is not None]
        return httpx.Response(503, headers=invalid_headers(
            ("X-Visual-Reason", "contract"), ("X-Visual-Contract", "text_kind"), *tokens), json={})

    with pytest.raises(ValueError) as caught:
        asyncio.run(run_generate(handler, strict=True, record_usage=account))
    assert calls == ["plan"] + ["compose"] * count
    assert [delta for _, delta in events] == [1, -1] * len(calls)
    final = events[-1][0]
    assert final.get("unknown_calls", 0) == int(reason == "unknown_usage")
    assert final["tokens"] == 12 + (prompt or 0) + (completion or 0) + (
        0 if count == 1 else 91000 if reason else 10000)
    if reason:
        assert caught.value.reason == reason
    else:
        assert isinstance(caught.value.__cause__, InvalidVisualOutput)


@pytest.mark.parametrize("case", ["partial", "cancel", "incomplete", "multi", "missing_success"])
def test_strict_single_task_ledger(monkeypatch, case):
    from tools import visual_w14_paid_run as runner

    install_browser(monkeypatch)
    calls = []

    async def handler(request):
        calls.append(request.url.path)
        if case == "cancel":
            await asyncio.Event().wait()
        if case == "incomplete":
            return httpx.Response(503, headers={"X-Visual-Failure": "MODEL_INCOMPLETE",
                "X-Visual-Prompt-Tokens": "3920", "X-Visual-Completion-Tokens": "8192"})
        if case == "partial":
            return httpx.Response(503, headers=invalid_headers(("X-Visual-Prompt-Tokens", "88")))
        body = plan_body()
        if case == "multi":
            body["plan"]["slots"].append(dict(slot_def(), id="b"))
        else:
            body.pop("usage")
        return httpx.Response(200, json=body)

    async def run():
        task = dict(route="a", spec_digest="a" * 64, request=dict(stu_id=1, instruction="单步操作", context={}))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            set_shared_http_client(client)
            try:
                if case == "cancel":
                    wait = asyncio.wait_for
                    monkeypatch.setattr(asyncio, "wait_for", lambda coro, timeout: wait(coro, 0.1))
                return await runner._paid_worker(task, {})
            finally:
                set_shared_http_client(None)

    result = asyncio.run(run())
    assert calls == ["/visual-apps/plan"]
    assert result["status"] != "ready"
    assert result["tokens"] == {"partial": 88, "multi": 12, "incomplete": 12112}.get(case, 0)
    assert result["inflight"] == int(case == "cancel")
    assert result["unknown_calls"] == int(case in {"partial", "cancel", "missing_success"})
    if result["unknown_calls"]:
        assert result["unknown"] and result["unknown_tokens"] is None


@pytest.mark.parametrize("reason,output,total,unknown", [
    ("MODEL_INCOMPLETE", "8192", 12112, 0),
    ("MODEL_EMPTY_OUTPUT", "0", 3920, 0),
    ("MODEL_RESPONSE_INVALID", None, 3920, 1),
    ("OTHER", "8192", 0, 1),
])
def test_workspace_failed_plan_keeps_reported_usage(reason, output, total, unknown):
    events, calls = [], []

    async def account(usage, delta):
        events.append((dict(usage), delta))

    def handler(request):
        calls.append(request.url.path)
        headers = {"X-Visual-Failure": reason, "X-Visual-Prompt-Tokens": "3920"}
        if output is not None:
            headers["X-Visual-Completion-Tokens"] = output
        return httpx.Response(503, headers=headers)

    with pytest.raises(HTTPException) as caught:
        asyncio.run(run_generate(handler, record_usage=account))
    assert caught.value.status_code == 503
    assert calls == ["/visual-apps/plan"]
    assert [delta for _, delta in events] == [1, -1]
    usage = events[-1][0]
    assert usage["tokens"] == total
    assert usage.get("unknown_calls", 0) == usage.get("plan_unknown_calls", 0) == unknown
