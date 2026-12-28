"""直连传输替身只验证本地分类，不代表供应商必然返回某个字段。"""
import asyncio
import json

import httpx
import pytest

from test_visual_w14_fixed_browser_e2e import FRONTEND
from tools.visual_w14_open_capture import provider_failure


@pytest.mark.parametrize("status,kind,stage", [
    (400, "http", None), (429, "http", None), (503, "http", None),
    (httpx.ConnectTimeout, "timeout", "connect"), (httpx.ReadTimeout, "timeout", "read"),
    (httpx.ConnectError, "no_response", None),
])
def test_transport(monkeypatch, status, kind, stage):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, RoleRejected
    calls, received = [], []

    def send(req):
        calls.append(1)
        if not isinstance(status, int):
            raise status("哨兵", request=req)
        return httpx.Response(status, headers={"X-Private": "secret"}, json={
            "error": {"code": "哨兵", "message": "哨兵", "type": "invalid_request_error",
                      "param": "max_tokens"}, "usage": {"prompt_tokens": 17}})

    async def hook(response):
        await response.aread()
        received.append(provider_failure(response))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(send), trust_env=False,
                                     event_hooks={"response": [hook]}) as client:
            transport = DeepSeekTransport(ModelSettings(api_key="secret"), client)
            with pytest.raises(RoleRejected) as exc:
                await transport.complete([], max_tokens=24576, thinking=True, retries=0)
            return received[0] if received else provider_failure(None, exc.value)

    row = asyncio.run(run())
    assert calls == [1] and row["failure"] == kind and row["timeout_stage"] == stage
    assert row["pending"] == int(not received) and row["unknown_calls"] == 1
    assert row["stop"] == "unknown_usage" and not row["retry"]
    assert "哨兵" not in str(row) and "secret" not in str(row)
    if received:
        assert row["http"] == status and row["category"] == "invalid_request_error"
        assert row["parameter"] == "max_tokens" and row["usage"]["prompt_tokens"] == 17


@pytest.mark.parametrize("a,b,total", [(0, 0, None), (None, 8, None), (True, 8, None),
                                       (12, -1, None), (12, 0, 12), (99999, 2, 100001)])
def test_counts(a, b, total):
    row = provider_failure(httpx.Response(400, json={
        "usage": {"prompt_tokens": a, "completion_tokens": b},
        "error": {"code": "private", "type": [], "param": "messages.private"}}))
    assert row["total_tokens"] == total and row["unknown_calls"] == int(total is None)
    assert not row["retry"] and row["stop"] == ("unknown_usage" if total is None else "failure")
    assert row["category"] is row["parameter"] is row["timeout_stage"] is None
    assert "private" not in json.dumps(row)


@pytest.mark.parametrize("raw", [b"bad", b"[]", b'{"error":{"code":"server_error","code":"private"}}',
                                 b'{"error":{"code":"server_error"}}' + b" " * 1000000])
def test_untrusted(raw):
    row = provider_failure(httpx.Response(400, content=raw))
    assert row["http"] == 400 and row["category"] is None and row["unknown_calls"] == 1


def test_no_status_guess():
    assert provider_failure(None, TimeoutError())["timeout_stage"] == "deadline"
    assert provider_failure(httpx.Response(400))["category"] is None
    with pytest.raises(ValueError):
        provider_failure(httpx.Response(200))
