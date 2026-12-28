"""二叉树精简请求与传输诊断。仅在隔离实验使用，不修改生产默认值。"""
import asyncio
import json

import httpx
import pytest

import test_visual_w14_tree_loop as tree
from test_visual_w14_fixed_browser_e2e import FRONTEND

OUTPUT = 49152
READ = 240
SYSTEM = """为数据结构学生制作紧凑的交互教学应用，直接输出单个 JSON 对象，仅有 title 中文标题、
snapshot_fields 和 html 三个键。snapshot_fields 是快照字段名到描述对象的映射，描述含 meaning 中文含义和
kind（string、number、object 或 array，字符串数组另加 item_kind 为 string，可空另加 nullable 为 true）。
声明所有状态字段及运行时追加的 inputs 字符串数组和 index 数字。
html 是片段字符串，第一行只有 @playTrace:read，随后写自适应样式、控件和一个普通 script。
脚本定义 const initial 初态对象、function read(op) 返回操作名与输入拼接的短字符串、
function applyInput(s,input) 纯计算并返回新状态、function render(s) 用 DOM 和 textContent 绘制。
运行时自动调用，不要自行启动。操作按钮加 data-trace="操作名"，运行时接管点击、回退、复位、历史、
快照及恢复，不要自写事件或 inputs、index。使用原生安全 DOM，禁止 innerHTML、外链、网络、存储、
动态执行、定时器和宿主通信。适配360像素宽。保持实现简洁。"""


def messages():
    return [dict(role="system", content=SYSTEM), dict(role="user", content=tree.TASK)]


def finish(data):
    try:
        value = data["choices"][0]["finish_reason"]
    except (KeyError, IndexError, TypeError):
        return "missing"
    if isinstance(value, str) and value in ("stop", "length", "content_filter", "tool_calls", "insufficient_system_resource"):
        return value
    return "other"


def reserve(size, prior):
    return size + (24576 if prior else OUTPUT)


@pytest.mark.parametrize("value,expected", [("length", "length"), ("stop", "stop"),
                                            ("不可记录", "other"), ([], "other"), (None, "other")])
def test_finish(value, expected):
    assert finish({"choices": [{"finish_reason": value}]}) == expected
    assert finish({"choices": []}) == "missing"


@pytest.mark.parametrize("failure", ["length", "timeout"])
def test_transport(monkeypatch, failure):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, RoleRejected
    calls = []

    def send(req):
        calls.append(req)
        body = json.loads(req.content)
        assert body["max_tokens"] == OUTPUT and body["reasoning_effort"] == "high"
        assert body["thinking"] == {"type": "enabled"} and req.extensions["timeout"]["read"] == READ
        if failure == "timeout":
            raise httpx.ReadTimeout("模拟超时", request=req)
        return httpx.Response(200, json=dict(choices=[dict(finish_reason="length")],
                                             usage=dict(prompt_tokens=800, completion_tokens=OUTPUT)))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
            with pytest.raises(RoleRejected) as exc:
                await DeepSeekTransport(ModelSettings(api_key="offline"), client).complete(
                    messages(), max_tokens=OUTPUT, thinking=True, retries=0, timeout_seconds=READ)
            if failure == "length":
                assert exc.value.code == "MODEL_INCOMPLETE" and exc.value.completion_tokens == OUTPUT

    asyncio.run(run())
    assert len(calls) == 1
    assert reserve(50848, 0) == 100000
    assert 50000 + reserve(25425, 50000) > 100000
