"""视觉异常响应真实用量：后端仅识别匹配响应头，并把已知与未知用量纳入同一账本。"""
import asyncio
import copy
import inspect
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import pytest
from fastapi import HTTPException

from app.services import visual_pipeline as pipeline
from app.services.planning_client import InvalidVisualOutput, PlanningClient, set_shared_http_client

MAX_TOKENS = 2**53 - 1
SENTINEL = "上游原文哨兵-do-not-leak"


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.ticks = 0

    def time(self):
        return self.now

    def monotonic_ns(self):
        value = self.ticks * 1_000_000
        self.ticks += 1
        return value


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    fake = FakeClock()

    async def forbidden(*args, **kwargs):
        pytest.fail("用量账本回归不得启动容器或浏览器子进程")

    monkeypatch.setattr(pipeline, "time", fake.time)
    monkeypatch.setattr(pipeline, "monotonic_ns", fake.monotonic_ns)
    monkeypatch.setattr(pipeline, "isolated_report", forbidden)
    monkeypatch.setattr(pipeline, "_run_browser", forbidden)
    monkeypatch.setattr(
        pipeline.subprocess,
        "Popen",
        lambda *args, **kwargs: pytest.fail("用量账本回归不得启动子进程"),
    )
    return fake


def _header_pair(name, value):
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        return (name.encode("ascii"), value.encode("utf-8"))
    return (name, value)


def visual_headers(*tokens):
    return [_header_pair("X-Visual-Error", "invalid_output"),
            *(_header_pair(name, value) for name, value in tokens)]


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


# ---------- PlanningClient：头识别边界 ----------

@pytest.mark.parametrize("tokens,expected", [
    ([("X-Visual-Prompt-Tokens", "7"), ("X-Visual-Completion-Tokens", "9")],
     {"prompt_tokens": 7, "completion_tokens": 9}),
    ([("X-Visual-Prompt-Tokens", "7")], {"prompt_tokens": 7}),
    ([("X-Visual-Completion-Tokens", "9")], {"completion_tokens": 9}),
    ([("X-Visual-Prompt-Tokens", "0"), ("X-Visual-Completion-Tokens", "0")],
     {"prompt_tokens": 0, "completion_tokens": 0}),
    ([("X-Visual-Prompt-Tokens", str(MAX_TOKENS)),
      ("X-Visual-Completion-Tokens", str(MAX_TOKENS))],
     {"prompt_tokens": MAX_TOKENS, "completion_tokens": MAX_TOKENS}),
    ([], None),
])
def test_visual_invalid_output_parses_independent_known_headers(tokens, expected):
    result, exc = run_client_post(
        "/visual-apps/repair", status=503,
        headers=visual_headers(*tokens),
        json_body={"detail": SENTINEL},
    )
    assert result is None
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.status_code == 503
    assert exc.detail == "教学应用模型输出不符合协议"
    assert exc.usage == expected
    assert not exc.headers
    assert SENTINEL not in str(exc)


MALFORMED = [
    "-1", "1.5", " 5", "5 ", "+5", "00", "05", "", "1e3", "5\n", "1_0", "0x10",
    "１２", "１２３", "9" * 17, "a" * 200, "1,2", str(MAX_TOKENS + 1),
]


@pytest.mark.parametrize("bad", MALFORMED)
def test_malformed_token_header_is_independently_unknown(bad):
    _, exc = run_client_post(
        "/visual-apps/compose", status=503,
        headers=visual_headers(("X-Visual-Prompt-Tokens", bad),
                               ("X-Visual-Completion-Tokens", "9")),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.usage == {"completion_tokens": 9}

    _, exc = run_client_post(
        "/visual-apps/compose", status=503,
        headers=visual_headers(("X-Visual-Prompt-Tokens", "7"),
                               ("X-Visual-Completion-Tokens", bad)),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.usage == {"prompt_tokens": 7}


@pytest.mark.parametrize("tokens,expected", [
    ([("X-Visual-Prompt-Tokens", "5"), ("X-Visual-Prompt-Tokens", "5"),
      ("X-Visual-Completion-Tokens", "9")], {"completion_tokens": 9}),
    ([("X-Visual-Prompt-Tokens", "7"), ("X-Visual-Completion-Tokens", "9"),
      ("X-Visual-Completion-Tokens", "9")], {"prompt_tokens": 7}),
    ([("x-visual-prompt-tokens", "7"), ("X-VISUAL-PROMPT-TOKENS", "8"),
      ("X-Visual-Completion-Tokens", "9")], {"completion_tokens": 9}),
])
def test_duplicate_token_header_is_unknown(tokens, expected):
    _, exc = run_client_post(
        "/visual-apps/compose", status=503,
        headers=visual_headers(*tokens),
        json_body={"detail": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.usage == expected


def test_non_visual_503_ignores_visual_marker_and_headers():
    result, exc = run_client_post(
        "/v2/plan", status=503,
        headers=visual_headers(("X-Visual-Prompt-Tokens", "7"),
                               ("X-Visual-Completion-Tokens", "9")),
        json_body={"detail": SENTINEL},
    )
    assert result is None
    assert not isinstance(exc, InvalidVisualOutput)
    assert exc.status_code == 503
    assert exc.detail == "测试连接失败或响应异常，未采纳任何业务操作"
    assert not exc.headers
    assert SENTINEL not in str(exc)


@pytest.mark.parametrize("headers", [
    [("X-Visual-Prompt-Tokens", "7"), ("X-Visual-Completion-Tokens", "9")],
    [("X-Visual-Error", "other"), ("X-Visual-Prompt-Tokens", "7"),
     ("X-Visual-Completion-Tokens", "9")],
])
def test_visual_503_without_invalid_output_marker_is_not_typed(headers):
    result, exc = run_client_post(
        "/visual-apps/compose", status=503,
        headers=headers, json_body={"detail": SENTINEL},
    )
    assert result is None
    assert not isinstance(exc, InvalidVisualOutput)
    assert exc.status_code == 503
    assert "连接失败或响应异常，未采纳任何业务操作" in exc.detail
    assert not exc.headers


def test_visual_invalid_output_ignores_extra_billing_headers_and_body():
    _, exc = run_client_post(
        "/visual-apps/compose", status=503,
        headers=visual_headers(("X-Visual-Prompt-Tokens", "7"),
                               ("X-Visual-Completion-Tokens", "9"))
        + [_header_pair("X-Billing-Account", SENTINEL), ("Retry-After", "60")],
        json_body={"detail": SENTINEL, "raw": SENTINEL},
    )
    assert isinstance(exc, InvalidVisualOutput)
    assert exc.usage == {"prompt_tokens": 7, "completion_tokens": 9}
    assert not exc.headers
    assert SENTINEL not in str(exc)
    assert SENTINEL not in str(exc.detail)


def test_success_response_ignores_visual_usage_headers():
    result, exc = run_client_post(
        "/visual-apps/plan", status=200,
        headers=visual_headers(("X-Visual-Prompt-Tokens", "7"),
                               ("X-Visual-Completion-Tokens", "9")),
        json_body={"answer": "ok"},
    )
    assert exc is None
    assert result == {"answer": "ok"}


def test_visual_429_does_not_parse_usage_headers():
    result, exc = run_client_post(
        "/visual-apps/review", status=429,
        headers=visual_headers(("X-Visual-Prompt-Tokens", "7"),
                               ("X-Visual-Completion-Tokens", "9"))
        + [_header_pair("X-Billing-Account", SENTINEL)],
        json_body={"detail": SENTINEL},
    )
    assert result is None
    assert not isinstance(exc, InvalidVisualOutput)
    assert exc.status_code == 429
    assert exc.detail == "教学应用调用受限，请稍后重试"
    assert not exc.headers
    assert SENTINEL not in str(exc)


# ---------- visual_pipeline.generate：MockTransport 端到端账本 ----------

@dataclass
class Reply:
    status: int = 200
    body: dict | None = None
    headers: list | None = None
    usage: dict | None = None
    outcome: str | None = None
    content: bytes | None = None


class MockAgent:
    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    async def __call__(self, request):
        payload = json.loads(request.content.decode("utf-8")) if request.content else {}
        phase = request.url.path.rsplit("/", 1)[-1]
        record = {
            "phase": phase,
            "slot_id": (payload.get("slot") or {}).get("id"),
            "payload": copy.deepcopy(payload),
            "outcome": "ok",
            "usage": None,
        }
        self.calls.append(record)
        try:
            reply = self.responder(record, payload)
            if inspect.isawaitable(reply):
                reply = await reply
        except asyncio.CancelledError:
            record["outcome"] = "cancelled"
            raise
        record["usage"] = copy.deepcopy(reply.usage)
        record["outcome"] = reply.outcome or ("ok" if reply.status == 200 else f"http_{reply.status}")
        content = reply.content
        if content is None:
            body = reply.body if reply.body is not None else {}
            content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return httpx.Response(reply.status, headers=reply.headers or [], content=content)


@asynccontextmanager
async def shared_agent(agent):
    client = httpx.AsyncClient(transport=httpx.MockTransport(agent))
    set_shared_http_client(client)
    try:
        yield client
    finally:
        set_shared_http_client(None)
        await client.aclose()


class UsageRecorder:
    def __init__(self):
        self.events = []

    async def __call__(self, usage, delta):
        self.events.append((copy.deepcopy(usage), delta))


def slot_def(slot_id, **extra):
    slot = {
        "id": slot_id,
        "delivery": "static",
        "required_actions": [],
        "state_schema": "v1",
        "acceptance": [{"id": "c", "check": "一致"}],
    }
    slot.update(extra)
    return slot


def plan_reply(slots, usage, token_headers=None):
    return Reply(200, body={
        "intent": {"data_policy": "exact"},
        "plan": {"slots": slots},
        "usage": dict(usage),
    }, usage=dict(usage))


def product_reply(payload, usage, html="<div>示例</div>"):
    slot = payload["slot"]
    return Reply(200, body={
        "html": html,
        "runtime_version": "2",
        "title": "实验",
        "slot_id": slot["id"],
        "state_schema": slot["state_schema"],
        "plan_hash": payload["plan_hash"],
        "usage": dict(usage),
    }, usage=dict(usage))


def review_reply(verdict, check_id, usage, reason="证据一致"):
    return Reply(200, body={
        "verdict": verdict,
        "checks": [{"id": check_id, "status": verdict, "reason": reason}],
        "usage": dict(usage),
    }, usage=dict(usage))


def invalid_reply(token_headers=(), usage=None, *, sentinel=True):
    content = json.dumps({"detail": SENTINEL, "raw": SENTINEL}).encode("utf-8") if sentinel else None
    return Reply(
        503,
        headers=visual_headers(*token_headers),
        usage=usage, outcome="invalid_output", content=content,
    )


def payload_for(recorder, usage=None, **extra):
    data = dict(stu_id=1, instruction="静态演示", context={}, record_usage=recorder)
    if usage is not None:
        data["usage"] = dict(usage)
    data.update(extra)
    return data


def install_static_browser(monkeypatch):
    async def inspect(html, cases):
        return [dict(ok=True, after="hash", layout={})]

    monkeypatch.setattr(pipeline, "inspect_browser", inspect)


def known_usage(usage):
    known = {}
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "completion_tokens"):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                known[key] = value
    return known


def assert_independent_ledger(agent, recorder, initial, *, repairs_added=0, final_usage=None):
    expected = dict(initial)
    expected.setdefault("calls", 0)
    expected.setdefault("tokens", 0)
    expected.setdefault("repairs", 0)
    expected["repairs"] = initial.get("repairs", 0) + repairs_added
    expected.setdefault("prompt_tokens", 0)
    expected.setdefault("completion_tokens", 0)
    expected["prompt_tokens"] = initial.get("prompt_tokens", 0)
    expected["completion_tokens"] = initial.get("completion_tokens", 0)
    expected.setdefault("unknown_calls", 0)
    expected["unknown_calls"] = initial.get("unknown_calls", 0)

    for record in agent.calls:
        phase = record["phase"]
        expected["calls"] += 1
        expected[f"{phase}_calls"] = expected.get(f"{phase}_calls", 0) + 1
        known = known_usage(record["usage"])
        for key in ("prompt_tokens", "completion_tokens"):
            value = known.get(key, 0)
            expected[key] += value
            expected[f"{phase}_{key}"] = expected.get(f"{phase}_{key}", 0) + value
        total = sum(known.values())
        expected["tokens"] += total
        if len(known) < 2 or not total:
            expected["unknown_calls"] += 1
            expected[f"{phase}_unknown_calls"] = expected.get(f"{phase}_unknown_calls", 0) + 1

    events = recorder.events
    assert len(events) == len(agent.calls) * 2
    cancelled = sum(record["outcome"] == "cancelled" for record in agent.calls)
    deltas = [delta for _, delta in events]
    assert deltas.count(1) == len(agent.calls)
    assert deltas.count(-1) == len(agent.calls) - cancelled
    assert deltas.count(0) == cancelled
    assert sum(deltas) == cancelled

    remaining = [sum(known_usage(record["usage"]).values()) for record in agent.calls]
    base_calls = initial.get("calls", 0)
    starts = 0
    previous_tokens = initial.get("tokens", 0)
    for snapshot, delta in events:
        if delta == 1:
            starts += 1
            assert snapshot["calls"] == base_calls + starts
            assert snapshot["tokens"] == previous_tokens
        else:
            assert snapshot["calls"] == base_calls + starts
            increment = snapshot["tokens"] - previous_tokens
            assert increment in remaining
            remaining.remove(increment)
            previous_tokens = snapshot["tokens"]
    assert starts == len(agent.calls)
    assert not remaining

    final = events[-1][0]
    for key in set(expected) | {key for key in final if not key.endswith("_ms")}:
        assert final.get(key, 0) == expected.get(key, 0), f"账本字段 {key} 不一致"
    for phase in {record["phase"] for record in agent.calls}:
        assert f"{phase}_ms" in final and final[f"{phase}_ms"] >= 0
    if final_usage is not None:
        assert final_usage == final
    return expected, final


def test_continuous_invalid_output_then_success_bills_every_attempt(monkeypatch, clock):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            attempt = sum(call["phase"] == "compose" for call in agent.calls)
            if attempt <= 2:
                return invalid_reply(
                    [("X-Visual-Prompt-Tokens", "18"), ("X-Visual-Completion-Tokens", "6")],
                    {"prompt_tokens": 18, "completion_tokens": 6},
                )
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4})
        assert phase == "review"
        return review_reply("pass", "c", {"prompt_tokens": 9, "completion_tokens": 3})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            return await pipeline.generate(payload_for(recorder))

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == [
        "plan", "compose", "compose", "compose", "review",
    ]
    assert [call["outcome"] for call in agent.calls] == [
        "ok", "invalid_output", "invalid_output", "ok", "ok",
    ]
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        repairs_added=2, final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 5
    assert expected["tokens"] == 12 + 24 + 24 + 16 + 12 == 88
    assert final["tokens"] == 88
    assert final["compose_calls"] == 3
    assert final["compose_prompt_tokens"] == 18 + 18 + 12
    assert final["compose_completion_tokens"] == 6 + 6 + 4
    assert final["compose_ms"] == 3
    assert final["plan_ms"] == 1
    assert final["review_ms"] == 1
    assert final.get("unknown_calls", 0) == 0
    assert final["repairs"] == 2


@pytest.mark.parametrize("token_headers,usage,known_tokens", [
    ([("X-Visual-Prompt-Tokens", "17")], {"prompt_tokens": 17}, 17),
    ([("X-Visual-Completion-Tokens", "23")], {"completion_tokens": 23}, 23),
    ([("X-Visual-Prompt-Tokens", "0"), ("X-Visual-Completion-Tokens", "0")],
     {"prompt_tokens": 0, "completion_tokens": 0}, 0),
])
def test_partial_and_zero_invalid_headers_keep_known_tokens(
    monkeypatch, clock, token_headers, usage, known_tokens,
):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            attempt = sum(call["phase"] == "compose" for call in agent.calls)
            if attempt == 1:
                return invalid_reply(token_headers, usage)
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4})
        return review_reply("pass", "c", {"prompt_tokens": 9, "completion_tokens": 3})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            return await pipeline.generate(payload_for(recorder))

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose", "compose", "review"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        repairs_added=1, final_usage=result[0]["verification"]["usage"],
    )
    assert final["tokens"] == 12 + known_tokens + 16 + 12 == 40 + known_tokens
    assert final.get("unknown_calls", 0) == 1
    assert final["compose_unknown_calls"] == 1
    assert final.get("plan_unknown_calls", 0) == 0
    assert final.get("review_unknown_calls", 0) == 0
    assert final["compose_prompt_tokens"] == usage.get("prompt_tokens", 0) + 12
    assert final["compose_completion_tokens"] == usage.get("completion_tokens", 0) + 4


@pytest.mark.parametrize("token_headers,usage", [
    ([("X-Visual-Prompt-Tokens", "99000"), ("X-Visual-Completion-Tokens", "5000")],
     {"prompt_tokens": 99000, "completion_tokens": 5000}),
    ([("X-Visual-Prompt-Tokens", "100000")], {"prompt_tokens": 100000}),
])
def test_invalid_output_usage_crossing_budget_blocks_followup_request(
    monkeypatch, clock, token_headers, usage,
):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        assert phase == "compose"
        attempt = sum(call["phase"] == "compose" for call in agent.calls)
        assert attempt == 1, "失败响应已超预算，不得再发修复或重试请求"
        return invalid_reply(token_headers, usage)

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            await pipeline.generate(payload_for(recorder))

    with pytest.raises(pipeline.BudgetExceeded, match="用量超过预算"):
        asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
    )
    assert final["tokens"] == 12 + sum(usage.values())
    assert final["tokens"] > 100000
    assert final["compose_calls"] == 1
    assert final.get("review_calls", 0) == 0
    assert final["repairs"] == 0
    assert final.get("unknown_calls", 0) == (0 if len(usage) == 2 else 1)


def test_two_slot_interleaving_with_invalid_review_retry(monkeypatch, clock):
    finished_compose = []
    gate = asyncio.Event()
    b_done = asyncio.Event()

    async def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply(
                [slot_def("a"), slot_def("b")],
                {"prompt_tokens": 10, "completion_tokens": 2},
            )
        slot_id = record["slot_id"]
        if phase == "compose":
            if slot_id == "a":
                await gate.wait()
                finished_compose.append("a")
                return product_reply(payload, {"prompt_tokens": 20, "completion_tokens": 4},
                                     html="<div>A</div>")
            finished_compose.append("b")
            return product_reply(payload, {"prompt_tokens": 30, "completion_tokens": 6},
                                 html="<div>B</div>")
        assert phase == "review"
        if slot_id == "b":
            b_done.set()
            return review_reply("pass", "c", {"prompt_tokens": 50, "completion_tokens": 10})
        attempt = sum(
            call["phase"] == "review" and call["slot_id"] == "a" for call in agent.calls
        )
        if attempt == 1:
            return invalid_reply(
                [("X-Visual-Prompt-Tokens", "60"), ("X-Visual-Completion-Tokens", "12")],
                {"prompt_tokens": 60, "completion_tokens": 12},
            )
        assert payload.get("issues")
        return review_reply("pass", "c", {"prompt_tokens": 40, "completion_tokens": 8})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            task = asyncio.create_task(pipeline.generate(payload_for(recorder)))
            await b_done.wait()
            gate.set()
            return await task

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls].count("review") == 3
    assert [call["slot_id"] for call in agent.calls if call["phase"] == "compose"] == ["a", "b"]
    assert finished_compose == ["b", "a"]
    assert [item["slot_id"] for item in result] == ["a", "b"]
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        final_usage=result[0]["verification"]["usage"],
    )
    assert expected["calls"] == 6
    assert final["tokens"] == 12 + 24 + 36 + 60 + 72 + 48 == 252
    assert final["compose_calls"] == 2
    assert final["review_calls"] == 3
    assert final.get("unknown_calls", 0) == 0
    assert all(item["verification"]["usage"] == final for item in result)


def test_cancel_inflight_keeps_placeholder_without_billing_tokens(monkeypatch, clock):
    entered = asyncio.Event()
    blocker = asyncio.Event()

    async def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 5, "completion_tokens": 1})
        assert phase == "compose"
        entered.set()
        await blocker.wait()
        return product_reply(payload, {"prompt_tokens": 5, "completion_tokens": 1})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            task = asyncio.create_task(pipeline.generate(payload_for(recorder)))
            await entered.wait()
            assert len(agent.calls) == 2
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert task.cancelled()

    asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose"]
    assert [call["outcome"] for call in agent.calls] == ["ok", "cancelled"]
    assert [delta for _, delta in recorder.events] == [1, -1, 1, 0]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
    )
    assert final["calls"] == 2
    assert final["tokens"] == 6
    assert final.get("unknown_calls", 0) == 1
    assert final["compose_unknown_calls"] == 1
    assert final["compose_ms"] == 1


@pytest.mark.parametrize(("reason", "expected"), [
    (None, "上轮未取得完整制品"),
    ("json_object", "完整 JSON 对象"),
    ("schema", "制品结构不符"),
    ("sequence_schema", "制品结构不符"),
    ("contract", "制品契约校验失败，核对状态字段、内容大小和计划要求。"),
    ("untrusted", "上轮未取得完整制品"),
])
def test_legacy_service_without_usage_headers_still_retries_as_unknown(monkeypatch, clock, reason, expected):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 6, "completion_tokens": 2})
        if phase == "compose":
            attempt = sum(call["phase"] == "compose" for call in agent.calls)
            if attempt == 1:
                return invalid_reply([("X-Visual-Reason", reason)] if reason else [], None)
            assert expected in payload["issues"][0]
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4})
        return review_reply("pass", "c", {"prompt_tokens": 9, "completion_tokens": 3})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            return await pipeline.generate(payload_for(recorder))

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose", "compose", "review"]
    assert [call["outcome"] for call in agent.calls] == ["ok", "invalid_output", "ok", "ok"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        repairs_added=1, final_usage=result[0]["verification"]["usage"],
    )
    assert final["tokens"] == 8 + 16 + 12 == 36
    assert final.get("unknown_calls", 0) == 1
    assert final["compose_unknown_calls"] == 1
    assert final.get("plan_unknown_calls", 0) == 0
    assert final.get("review_unknown_calls", 0) == 0


@pytest.mark.parametrize("token_headers,usage,known_tokens", [
    ([("X-Visual-Prompt-Tokens", "5"), ("X-Visual-Prompt-Tokens", "5"),
      ("X-Visual-Completion-Tokens", "9")], {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", " 7"), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", "７"), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", "-5"), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", "1.5"), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", "9" * 40), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", str(MAX_TOKENS + 1)), ("X-Visual-Completion-Tokens", "9")],
     {"completion_tokens": 9}, 9),
    ([("X-Visual-Prompt-Tokens", " 7"), ("X-Visual-Completion-Tokens", "1.5")],
     None, 0),
])
def test_malicious_headers_are_independently_unknown_end_to_end(
    monkeypatch, clock, token_headers, usage, known_tokens,
):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            attempt = sum(call["phase"] == "compose" for call in agent.calls)
            if attempt == 1:
                return invalid_reply(token_headers, usage)
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4})
        return review_reply("pass", "c", {"prompt_tokens": 8, "completion_tokens": 2})

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            return await pipeline.generate(payload_for(recorder))

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose", "compose", "review"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        repairs_added=1, final_usage=result[0]["verification"]["usage"],
    )
    assert final["tokens"] == 12 + known_tokens + 16 + 10 == 38 + known_tokens
    assert final.get("unknown_calls", 0) == 1
    assert final["compose_unknown_calls"] == 1
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)


def test_visual_429_during_generate_is_not_billed_as_invalid_output(monkeypatch, clock):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 5, "completion_tokens": 1})
        if phase == "compose":
            return product_reply(payload, {"prompt_tokens": 6, "completion_tokens": 2})
        assert phase == "review"
        return Reply(
            429,
            headers=visual_headers(("X-Visual-Prompt-Tokens", "700"),
                                   ("X-Visual-Completion-Tokens", "900")),
            content=json.dumps({"detail": SENTINEL}).encode("utf-8"),
            outcome="http_429",
        )

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            await pipeline.generate(payload_for(recorder))

    with pytest.raises(HTTPException) as caught:
        asyncio.run(run())
    assert caught.value.status_code == 429
    assert SENTINEL not in str(caught.value)
    assert [call["phase"] for call in agent.calls] == ["plan", "compose", "review"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
    )
    assert final["tokens"] == 6 + 8 == 14
    assert final.get("unknown_calls", 0) == 1
    assert final["review_unknown_calls"] == 1


def test_non_marked_visual_503_is_billed_unknown_once(monkeypatch, clock):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 5, "completion_tokens": 1})
        assert phase == "compose"
        return Reply(
            503,
            headers=[("X-Visual-Prompt-Tokens", "700"), ("X-Visual-Completion-Tokens", "900")],
            content=json.dumps({"detail": SENTINEL}).encode("utf-8"),
            outcome="http_503",
        )

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            await pipeline.generate(payload_for(recorder))

    with pytest.raises(ValueError, match="无可安全发布") as caught:
        asyncio.run(run())
    assert isinstance(caught.value.__cause__, HTTPException)
    assert caught.value.__cause__.status_code == 503
    assert SENTINEL not in str(caught.value)
    assert [call["phase"] for call in agent.calls] == ["plan", "compose"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
    )
    assert final["tokens"] == 6
    assert final.get("unknown_calls", 0) == 1
    assert final["compose_unknown_calls"] == 1


def test_plan_invalid_output_usage_crossing_budget_blocks_format_retry(monkeypatch, clock):
    def responder(record, payload):
        assert record["phase"] == "plan"
        attempt = sum(call["phase"] == "plan" for call in agent.calls)
        assert attempt == 1, "计划失败响应已超预算，不得再发格式重试请求"
        return invalid_reply(
            [("X-Visual-Prompt-Tokens", "99000"), ("X-Visual-Completion-Tokens", "5000")],
            {"prompt_tokens": 99000, "completion_tokens": 5000},
        )

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            await pipeline.generate(payload_for(recorder))

    with pytest.raises(pipeline.BudgetExceeded, match="用量超过预算"):
        asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
    )
    assert final["tokens"] == 104000
    assert final["calls"] == 1
    assert final["plan_calls"] == 1
    assert final["plan_ms"] == 1
    assert final.get("unknown_calls", 0) == 0


def test_repair_invalid_output_then_patch_bills_repair_usage(monkeypatch, clock):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4},
                                 html="<div>初版</div>")
        if phase == "review":
            attempt = sum(call["phase"] == "review" for call in agent.calls)
            if attempt == 1:
                return review_reply("fail", "c", {"prompt_tokens": 9, "completion_tokens": 3},
                                    reason="布局越界")
            return review_reply("pass", "c", {"prompt_tokens": 12, "completion_tokens": 2})
        assert phase == "repair"
        attempt = sum(call["phase"] == "repair" for call in agent.calls)
        if attempt == 1:
            assert payload["issues"]["review"]["verdict"] == "fail"
            return invalid_reply(
                [("X-Visual-Prompt-Tokens", "33"), ("X-Visual-Completion-Tokens", "7")],
                {"prompt_tokens": 33, "completion_tokens": 7},
            )
        assert payload.get("issues")
        return product_reply(payload, {"prompt_tokens": 18, "completion_tokens": 6},
                             html="<div>修复版</div>")

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            return await pipeline.generate(payload_for(recorder))

    result = asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == [
        "plan", "compose", "review", "repair", "repair", "review",
    ]
    assert [call["outcome"] for call in agent.calls] == [
        "ok", "ok", "ok", "invalid_output", "ok", "ok",
    ]
    assert result[0]["artifact"]["html"] == "<div>修复版</div>"
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0),
        repairs_added=2, final_usage=result[0]["verification"]["usage"],
    )
    assert final["tokens"] == 12 + 16 + 12 + 40 + 24 + 14 == 118
    assert final["repair_calls"] == 2
    assert final["repair_prompt_tokens"] == 51
    assert final["repair_completion_tokens"] == 13
    assert final["review_calls"] == 2
    assert final["repairs"] == 2
    assert final.get("unknown_calls", 0) == 0


def test_repair_invalid_output_usage_crossing_budget_blocks_rewrite(monkeypatch, clock):
    def responder(record, payload):
        phase = record["phase"]
        if phase == "plan":
            return plan_reply([slot_def("a")], {"prompt_tokens": 10, "completion_tokens": 2})
        if phase == "compose":
            return product_reply(payload, {"prompt_tokens": 12, "completion_tokens": 4},
                                 html="<div>初版</div>")
        if phase == "review":
            return review_reply("fail", "c", {"prompt_tokens": 9, "completion_tokens": 3},
                                reason="布局越界")
        assert phase == "repair"
        attempt = sum(call["phase"] == "repair" for call in agent.calls)
        assert attempt == 1, "修复失败响应已超预算，不得再发重写请求"
        return invalid_reply(
            [("X-Visual-Prompt-Tokens", "99000"), ("X-Visual-Completion-Tokens", "5000")],
            {"prompt_tokens": 99000, "completion_tokens": 5000},
        )

    install_static_browser(monkeypatch)
    recorder = UsageRecorder()
    agent = MockAgent(responder)

    async def run():
        async with shared_agent(agent):
            await pipeline.generate(payload_for(recorder))

    with pytest.raises(pipeline.BudgetExceeded, match="用量超过预算"):
        asyncio.run(run())
    assert [call["phase"] for call in agent.calls] == ["plan", "compose", "review", "repair"]
    expected, final = assert_independent_ledger(
        agent, recorder, dict(calls=0, tokens=0, repairs=0), repairs_added=1,
    )
    assert final["tokens"] == 12 + 16 + 12 + 104000 == 104040
    assert final["repair_calls"] == 1
    assert final["repairs"] == 1
    assert final.get("unknown_calls", 0) == 0
