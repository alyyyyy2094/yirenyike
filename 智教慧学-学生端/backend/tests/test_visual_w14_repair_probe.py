"""单次修复预演。传输固定 MockTransport，浏览器只允许无网隔离容器。"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import FRONTEND

FIXTURE = Path(__file__).with_name("fixtures") / "w14_cw_deque.json"
FROZEN = "76b5536c5488760ece821a9597792a2bf33d844fb74bc0f821c064d878ffaeaf"
WIRE = "15813791035ee2af103918c6b78b5a899814bb8e5c51cf43639b53124f6b2ce8"
MESSAGES = "8921057f09a4aee20baa6813056e0f98c147ff3eba3818c8a6c2ee57ed0f6bc8"
CASES = "33a93a98bc48236e292322809dbd42f6daeb944f457540131acd4cad4e134ecc"
SOURCE = "8ea257bd36cbce4fa9f7869d9edc09e78fbb03b2ce921cffeda8c22f1da6a997"
FAULT = "if(!s.size)s.last_result=initial.last_result;"
COMMENT = "s.last_result=null;"
OPTIONS = dict(thinking=True, max_tokens=24576, retries=0, timeout_seconds=120)


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(value).hexdigest()


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    data = json.loads(FIXTURE.read_text("utf8"))
    assert digest(data["messages"]) == MESSAGES and digest(data["cases"]) == CASES
    task = json.loads(data["messages"][1]["content"])
    assert task["issues"]["cases"] == [data["cases"][1]]
    assert digest(task["artifact"]["html"].encode()) == SOURCE
    return data


def patch(before, after=""):
    return dict(changes=[dict(before=before, after=after)])


def reply(answer, prompt=1300, output=300, reasoning=180, finish="stop"):
    usage = dict(prompt_tokens=prompt, completion_tokens=output,
                 completion_tokens_details=dict(reasoning_tokens=reasoning))
    return httpx.Response(200, json=dict(usage=usage, choices=[dict(
        finish_reason=finish, message=dict(content=json.dumps(answer)))]))


def request_for(data):
    from learning_agent.visual_apps import Request

    task = json.loads(data["messages"][1]["content"])
    return Request(**task, slot=data["slot"], intent=data["intent"], student_id="42",
                   source=dict(kind="workspace"), mode="explicit", plan_hash="offline")


def merge(data, completion):
    from learning_agent import visual_apps as agent

    request = request_for(data)
    original = request.artifact["html"]
    changes = agent.Patch.model_validate(agent.parse_json_object(completion.content)).changes
    if len(changes) != 1:
        raise ValueError("仅允许一次单点变更")
    candidate = agent._parse_completion("repair", request, agent.Slot.model_validate(request.slot), completion)
    html = candidate["html"]
    pipeline.check_html(pipeline.bundle_trace(html))
    # 此单题只考察移除误写。禁止替换其他逻辑；保留只改注释候选供独立反例复验。
    allowed = {original.replace(statement, "", 1) for statement in (FAULT, COMMENT)}
    allowed.add(original.replace("    " + FAULT + "\n", "", 1))
    if html not in allowed or digest(original.encode()) != SOURCE:
        raise ValueError("超出冻结范围")
    return html


async def simulate(directory, data, response):
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, RoleRejected

    settings = ModelSettings(api_key=SecretStr("offline"), base_url="https://offline.invalid")
    messages = data["messages"]
    body = DeepSeekTransport(settings)._request_body(messages, stream=False, thinking=True, max_tokens=24576)
    if digest(body) != WIRE or digest(data) != FROZEN:
        raise ValueError("冻结输入不符")
    directory.mkdir()
    ledger = dict(calls=0, pending=0, prompt=None, output=None, stop="unknown_usage")

    def intercept(request):
        if digest(request.content) != WIRE or ledger["calls"]:
            raise AssertionError("载荷不符或重复发送")
        ledger.update(calls=1, pending=1)
        (directory / "started.json").write_text(json.dumps(dict(ledger, wire=WIRE)), "utf8")
        if response is None:
            raise httpx.ReadTimeout("离线超时")
        ledger["pending"] = 0
        return response

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(intercept), trust_env=False) as client:
            transport = DeepSeekTransport(settings, client)
            try:
                completion = await transport.complete(messages, **OPTIONS)
            except RoleRejected as error:
                ledger.update(prompt=getattr(error, "prompt_tokens", None),
                              output=getattr(error, "completion_tokens", None),
                              stop=getattr(error, "code", "transport_error"))
                return None
        ledger.update(prompt=completion.prompt_tokens, output=completion.completion_tokens)
        if None in (ledger["prompt"], ledger["output"]) or not (ledger["prompt"] + ledger["output"]):
            return None
        if ledger["prompt"] + ledger["output"] >= 100000 or ledger["output"] > OPTIONS["max_tokens"]:
            ledger["stop"] = "budget"
            return None
        ledger["stop"] = "invalid_patch"
        html = merge(data, completion)
        ledger["stop"] = "candidate_only"
        return html
    finally:
        ledger["unknown_calls"] = int(None in (ledger["prompt"], ledger["output"])
                                      or not (ledger["prompt"] or ledger["output"]))
        (directory / "result.json").write_text(json.dumps(ledger), "utf8")


def read(directory):
    return json.loads((directory / "result.json").read_text("utf8"))


@pytest.mark.parametrize("response,reason,prompt,output", [
    (None, "MODEL_TIMEOUT", None, None),
    (httpx.Response(503), "MODEL_HTTP_503", None, None),
    (httpx.Response(429), "MODEL_HTTP_429", None, None),
    (reply({}, reasoning=0), "MODEL_RESPONSE_INVALID", 1300, 300),
    (reply({}, finish="length"), "MODEL_INCOMPLETE", 1300, 300),
    # DA 计数边界。这里合成 length，真实回执没有保留具体结束原因。
    (reply({}, prompt=3549, output=24576, reasoning=24576, finish="length"),
     "MODEL_INCOMPLETE", 3549, 24576),
    (reply({}, prompt=None), "unknown_usage", None, 300),
    (reply({}, prompt=0, output=0), "unknown_usage", 0, 0),
    (reply({}, prompt=99701), "budget", 99701, 300),
    (reply({}, prompt=99700), "budget", 99700, 300),
    (reply({}, output=24577), "budget", 1300, 24577),
])
def test_stops(tmp_path, frozen, response, reason, prompt, output):
    directory = tmp_path / "probe"
    assert asyncio.run(simulate(directory, frozen, response)) is None
    assert read(directory) == dict(calls=1, pending=int(response is None), stop=reason,
                                   prompt=prompt, output=output,
                                   unknown_calls=int(None in (prompt, output) or not (prompt or output)))
    with pytest.raises(FileExistsError):
        asyncio.run(simulate(directory, frozen, reply(patch(FAULT))))


@pytest.mark.parametrize("answer", [
    patch("s.size===4", "s.size===8"), patch(FAULT, "</script><script src='https://offline.invalid'>"),
    patch("missing"), dict(changes=patch(FAULT)["changes"] + patch(COMMENT)["changes"]),
    dict(html="<p>替换整页</p>"),
])
def test_refuse(tmp_path, frozen, answer):
    directory = tmp_path / "probe"
    with pytest.raises(ValueError):
        asyncio.run(simulate(directory, frozen, reply(answer)))
    assert read(directory) == dict(calls=1, pending=0, prompt=1300, output=300, unknown_calls=0, stop="invalid_patch")


def test_frozen_wire(tmp_path, frozen):
    directory = tmp_path / "probe"
    html = asyncio.run(simulate(directory, frozen, reply(patch(FAULT))))
    assert FAULT not in html and COMMENT in html
    assert read(directory) == dict(calls=1, pending=0, prompt=1300, output=300, unknown_calls=0, stop="candidate_only")
    frozen["messages"][0]["content"] += " "
    with pytest.raises(ValueError, match="冻结输入不符"):
        asyncio.run(simulate(tmp_path / "changed", frozen, reply(patch(FAULT))))
    assert not (tmp_path / "changed").exists()


def test_standard_repair_rebuilds_messages(frozen):
    from learning_agent.visual_apps import ModelSettings, run_app

    captured = []

    async def complete(messages, **options):
        captured.append((digest(messages), options))
        return SimpleNamespace(content=json.dumps(patch(FAULT)), prompt_tokens=1300, completion_tokens=300)

    asyncio.run(run_app(ModelSettings(api_key=SecretStr("offline")), "repair", request_for(frozen),
                        transport=SimpleNamespace(complete=complete)))
    (received, options), = captured
    assert received != MESSAGES and options == OPTIONS


def test_remove_complete_line(tmp_path, frozen):
    text = "    " + FAULT + "\n"
    html = asyncio.run(simulate(tmp_path / "probe", frozen, reply(patch(text))))
    assert FAULT not in html and COMMENT in html


@pytest.mark.skipif(os.getenv("W14_CW_DOCKER") != "1", reason="仅显式启用本地无网 Docker 验证")
def test_isolated_repair(tmp_path, frozen):
    original = json.loads(frozen["messages"][1]["content"])["artifact"]["html"]
    for label, target in (("original", None), ("comment", COMMENT), ("repair", FAULT)):
        html = original if not target else asyncio.run(simulate(tmp_path / label, frozen, reply(patch(target))))
        rows = asyncio.run(pipeline.inspect_browser(pipeline.bundle_trace(html), frozen["cases"]))
        assert digest(frozen["cases"]) == CASES and digest(original.encode()) == SOURCE
        passed = [r for r in rows if r["ok"] and r["matched"] and not r["mismatches"]]
        print(label, len(passed), len(rows), flush=True)
        if label == "repair":
            assert len(passed) == len(rows) == 16
        else:
            assert len(passed) == 4 and all(r["name"] == "两端插入" for r in passed)
            failed = [r for r in rows if r not in passed]
            assert len(failed) == 12 and all(any(m.get("key") == "last_result"
                                                for m in r["mismatches"]) for r in failed)
