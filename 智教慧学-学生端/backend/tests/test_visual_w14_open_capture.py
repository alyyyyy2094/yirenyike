"""开放单次诊断的脱敏、停机和进程内 Agent 回归。"""
import asyncio
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from tools.visual_w14_open_capture import capture_once, collect
from test_visual_w14_open_pair import QUESTION, build_model_input, capture


@pytest.mark.parametrize("status,headers,body,failure,total,stop", [
    (503, {}, {}, "UNCLASSIFIED", None, "unknown_usage"),
    (503, {"X-Visual-Failure": "MODEL_HTTP_429", "X-Visual-Prompt-Tokens": "8"},
     {}, "MODEL_HTTP_429", None, "unknown_usage"),
    (503, {"X-Visual-Failure": "MODEL_HTTP_401private"}, {}, "UNCLASSIFIED", None, "unknown_usage"),
    (503, {"X-Visual-Error": "invalid_output", "X-Visual-Prompt-Tokens": "0",
           "X-Visual-Completion-Tokens": "4"}, {}, "INVALID_OUTPUT", 4, "failure"),
    (503, {"X-Visual-Error": "invalid_output", "X-Visual-Failure": "MODEL_INCOMPLETE"},
     {}, "UNCLASSIFIED", None, "unknown_usage"),
    (200, {}, {"html": "private", "usage": {"prompt_tokens": 0, "completion_tokens": 0}},
     None, 0, "diagnostic_complete"),
    (200, {}, {"html": "private", "usage": {"prompt_tokens": 9, "completion_tokens": 1}},
     None, 10, "budget"),
    (200, {}, {"html": "private", "usage": {"prompt_tokens": True, "completion_tokens": 1}},
     None, None, "unknown_usage"),
    (200, {}, {"usage": {"prompt_tokens": 2, "completion_tokens": 1}},
     "INVALID_ENVELOPE", 3, "failure"),
])
def test_stop(status, headers, body, failure, total, stop):
    row = collect(httpx.Response(status, headers=headers, json=body), limit=10)
    assert (row["failure"], row["total_tokens"], row["stop"]) == (failure, total, stop)
    assert not row["retry"] and row["cost_rmb"] is None and "private" not in str(row)


def test_thinking_task_budget():
    for limit in (100001, True, 0):
        with pytest.raises(ValueError):
            collect(None, limit=limit)
    for n in (95999, 96000, 96001):
        response = httpx.Response(200, json={"html": "page", "usage": dict(prompt_tokens=4000, completion_tokens=n)})
        row = collect(response, limit=100000)
        assert row["stop"] == ("budget" if n >= 96000 else "diagnostic_complete")
        assert row["total_tokens"] == 4000 + n and not row["retry"]


def test_duplicate_fields():
    headers = [("X-Visual-Failure", "MODEL_INCOMPLETE"), ("X-Visual-Prompt-Tokens", "2"),
               ("X-Visual-Prompt-Tokens", "3"), ("X-Visual-Completion-Tokens", "0")]
    row = collect(httpx.Response(503, headers=headers), limit=10)
    assert row["usage"] == dict(prompt_tokens=None, completion_tokens=0)
    raw = b'{"html":"x","usage":{"prompt_tokens":1,"prompt_tokens":0,"completion_tokens":0}}'
    assert collect(httpx.Response(200, content=raw), limit=10)["stop"] == "unknown_usage"


@pytest.fixture
def network(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agents" / "learning_agent"))
    from learning_agent.settings import ModelSettings

    sent = []
    outcomes = [401, 401]

    async def handle(self, request):
        assert request.method == "HEAD" and not request.content
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert not {"authorization", "cookie", "x-service-token"} & set(request.headers)
        assert all(self is not previous for previous in sent)
        assert request.extensions["timeout"]["connect"] == (15, 5)[len(sent)]
        sent.append(self)
        status = outcomes.pop(0)
        if isinstance(status, Exception):
            raise status
        return httpx.Response(status, headers={"Location": "https://private.invalid/"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    return ModelSettings(api_key=SecretStr("private")), sent, outcomes


@pytest.mark.parametrize("responses", [
    [302], [200], [403], [429], [503], [httpx.ConnectTimeout("private")],
    [401, httpx.ConnectTimeout("private")], [401, httpx.ReadTimeout("private")],
    [401, httpx.ConnectError("private")], [401, 503],
])
def test_preflight_blocks(tmp_path, network, responses):
    settings, sent, outcomes = network
    outcomes[:] = responses
    dest = tmp_path / "run"

    async def forbidden(request):
        pytest.fail("预检失败后不得委托生成")

    row = asyncio.run(capture_once(dest, {}, forbidden, limit=30000, settings=settings))
    assert not row["dispatched"] and row["stop"] == "infrastructure"
    assert not (dest / "started.json").exists() and len(sent) == len(responses)
    evidence = (dest / "preflight.json").read_text()
    assert "private" not in evidence and not json.loads(evidence)["passed"]
    assert json.loads((dest / "result.json").read_text()) == row


def test_unapproved_endpoint(network):
    from tools.visual_w14_open_capture import preflight
    settings, sent, _ = network
    result = asyncio.run(preflight(settings.model_copy(update={"base_url": "https://private.invalid"})))
    assert not sent and result["failure"] == "UNSUPPORTED_ENDPOINT"


def test_interrupted(tmp_path, network):
    calls = []

    async def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("private")

    dest = tmp_path / "run"
    for error in (httpx.ReadTimeout, FileExistsError):
        with pytest.raises(error):
            asyncio.run(capture_once(dest, {}, timeout, limit=60000, settings=network[0]))
    assert len(calls) == 1
    assert json.loads((dest / "result.json").read_text())["failure"] == "NO_RESPONSE"


@pytest.mark.parametrize("category,values", [
    ("MODEL_TIMEOUT", []), ("MODEL_TIMEOUT", ["read", "connect"]),
    ("MODEL_TIMEOUT", ["private"]), ("MODEL_UNAVAILABLE", ["read"]),
])
def test_untrusted_stage(category, values):
    headers = [("X-Visual-Failure", category)] + [("X-Visual-Timeout-Stage", v) for v in values]
    row = collect(httpx.Response(503, headers=headers), limit=30000)
    assert row["timeout_stage"] is None and row["failure"] == category
    assert row["total_tokens"] is None and "private" not in str(row)


@pytest.mark.parametrize("error,stage", [
    (None, None), (httpx.ConnectTimeout, "connect"), (httpx.ReadTimeout, "read"),
    (httpx.WriteTimeout, "write"), (httpx.PoolTimeout, "pool"), (httpx.TimeoutException, None),
])
@pytest.mark.parametrize("route,sample", [("a", "ca"), ("c", "ca"), ("c", "cg")])
def test_agent_compose(monkeypatch, tmp_path, error, stage, network, route, sample):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agents/learning_agent"))
    from learning_agent import visual_apps
    from learning_agent.llm_planning import SharedModelClient
    from learning_agent.service import create_app
    from learning_agent.settings import ModelSettings

    proposal = json.loads((Path(__file__).parent / f"fixtures/w14_{sample}_proposal.json").read_text("utf8"))
    if sample == "cg":
        # 同一请求只模拟一次，同时核对历史对照和新候选，不继承授权。
        ck = json.loads((Path(__file__).parent / "fixtures/w14_ck_proposal.json").read_text("utf8"))
        for key in ("样本", "题面摘要", "路由", "请求摘要", "操作", "用例", "模型", "温度", "思考",
                    "流式", "超时秒", "调用次数上限", "最大输出令牌", "总令牌停止线", "修复", "重试"):
            assert ck[key] == proposal[key], key
        assert ck["证据目录"] != proposal["证据目录"]
        assert ck["状态"] == "仅提案，未授权，禁止自动执行"
        from test_visual_w14_open_representatives import TOPICS
        prompt = next(t["prompt"] for t in TOPICS if t["id"] == proposal["样本"])
    else:
        prompt = build_model_input(QUESTION)["prompt"]
    assert hashlib.sha256(prompt.encode()).hexdigest() == proposal["题面摘要"]
    requests = []
    original = visual_apps.run_app

    async def spy(settings, phase, request, **kwargs):
        if phase == "compose":
            requests.append(request.model_dump(mode="json", exclude_none=True))
        return await original(settings, phase, request, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(visual_apps, "run_app", spy)
        asyncio.run(capture(monkeypatch, route, prompt, required_actions=proposal.get("操作")))
    app = create_app(ModelSettings(api_key=SecretStr("offline")), SecretStr("private"))
    calls = []

    def respond(request):
        calls.append(1)
        body = json.loads(request.content)
        assert body["max_tokens"] == 24576
        assert body["thinking"] == {"type": "enabled"} and body["reasoning_effort"] == "high"
        assert "temperature" not in body and "top_p" not in body
        if route == "c":
            marker = "@playTrace:read" if sample == "cg" else "@playTrace:fixedInputs"
            assert marker in body["messages"][0]["content"]
            assert "experiment_contract" not in body["messages"][1]["content"]
            if sample == "cg":
                for cap, expected in (
                    (24576, "8b4e135d9acfe3bc693b574d128877231ff34b770b2d90ca4158318255dcdcd1"),
                    (96000, "36b178ae7327133cf9e1ad85ce7c9e446cd2f7493f79c78d30b212c41a1472e0"),
                ):
                    encoded = json.dumps(dict(body, max_tokens=cap), sort_keys=True, ensure_ascii=False)
                    assert hashlib.sha256(encoded.encode()).hexdigest() == expected
            # 只还原历史载荷的输出上限，其他字段必须完全一致。
            body = dict(body, max_tokens=8192)
            digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                               allow_nan=False).encode()).hexdigest()
            # 历史单次提案不随提示修改；新载荷独立锁定，不能复用旧授权。
            if sample == "cg":
                assert "data-trace" in body["messages"][0]["content"]
                assert digest == "d7c9c6e6edbf70b8b489de854cd071b5af54922303bb3aed0d588e80c0ae99c3"
                # 只在本地还原历史参数，验证消息与 CL 完全相同。
                old = dict(body, thinking={"type": "disabled"}, temperature=ck["温度"])
                del old["reasoning_effort"]
                assert hashlib.sha256(json.dumps(old, sort_keys=True, ensure_ascii=False).encode()).hexdigest() == ck["模型载荷摘要"]
            else:
                assert digest == "12a432774f39dad2a9ee9931b6370263e87e743c026d1497e77417345dd8ab92"
            assert digest != proposal["模型载荷摘要"]
        if error:
            raise error("private")
        return httpx.Response(200, json={"choices": [{"finish_reason": "length"}],
                                         "usage": {"prompt_tokens": 17, "completion_tokens": 9}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
            original_get = SharedModelClient.get

            async def get(self):
                if not self.settings.api_key:
                    return await original_get(self)
                return upstream
            monkeypatch.setattr(SharedModelClient, "get", get)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://offline") as agent:
                async def receive(payload):
                    return await agent.post("/visual-apps/compose", json=payload,
                                            headers={"X-Service-Token": "private", "X-Student-ID": "42"})
                return await capture_once(tmp_path / "run", requests[0], receive, limit=proposal["总令牌停止线"] if route == "c" else 60000, settings=network[0])

    row = asyncio.run(run())
    if route == "c":
        assert json.loads((tmp_path / "run/started.json").read_text())["request_sha256"] == proposal["请求摘要"]
    assert calls == [1] and len(network[1]) == 2
    assert json.loads((tmp_path / "run/preflight.json").read_text())["passed"]
    assert row["status"] == 503 and row["timeout_stage"] == stage and not row["retry"]
    assert json.loads((tmp_path / "run/result.json").read_text()) == row
    if error:
        assert row["failure"] == "MODEL_TIMEOUT" and row["stop"] == "unknown_usage"
        assert row["total_tokens"] is None and all(v is None for v in row["usage"].values())
    else:
        assert (row["failure"], row["total_tokens"], row["stop"]) == (
            "MODEL_INCOMPLETE", 26, "failure")
    for path in (tmp_path / "run").iterdir():
        data = path.read_text(encoding="utf8")
        assert "private" not in data and requests[0]["instruction"] not in data
