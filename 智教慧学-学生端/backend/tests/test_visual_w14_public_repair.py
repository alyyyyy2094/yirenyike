"""仅针对 DD 已冻结合成原件的公开差异修复。测试不访问供应商。"""
import asyncio
import hashlib
import json

import httpx
import pytest

import test_visual_w14_replay_tree as replay
import test_visual_w14_tree_loop as tree
from test_visual_w14_fixed_browser_e2e import FRONTEND

RECEIPT = "4ee02006e917dc5e23266ef3c58b56146416cb2ae61c36e8ffc57124e5d63ef7"


def payload(directory):
    raw = (directory / "receipt.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != RECEIPT:
        raise ValueError("回执不符")
    receipt = json.loads(raw)
    source = (directory / "failed.json").read_bytes()
    if hashlib.sha256(source).hexdigest() != receipt["source"]:
        raise ValueError("原件不符")
    page = json.loads(source)
    return receipt, page, public_messages(page, receipt["feedback"])


def public_messages(page, feedback):
    if not feedback:
        raise ValueError("缺少公开差异")
    return tree.repair(page["html"], feedback)


def settle(record, error=None):
    if error is not None:
        record["timeout_stage"] = replay.timeout_stage(error)
    a, b = record["prompt"], record["output"]
    record["unknown_calls"] = int(bool(record["calls"]) and
                                  (a is None or b is None or a + b == 0))


def test_public_input(tmp_path):
    page = replay.faulty()
    public, hidden = tree.cases()[:2]
    diff = dict(index=4, key="last_deleted", actual="null", expected="哨兵")
    row = dict(name=hidden["name"], mismatches=[diff], width=960)
    with pytest.raises(ValueError, match="缺少公开差异"):
        public_messages(page, replay.public_diff([row]))
    feedback = replay.public_diff([row, dict(row, name=public["name"])])
    messages = public_messages(page, feedback)
    assert json.loads(messages[1]["content"]) == dict(task=tree.TASK, html=page["html"], feedback=feedback)
    assert all(case["name"] not in str(messages) for case in tree.cases()[1:])
    assert "哨兵" not in str(messages) and "s.last_deleted=x" not in str(messages)
    (tmp_path / "receipt.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="回执不符"):
        payload(tmp_path)


@pytest.mark.parametrize("a,b,unknown", [(None, None, 1), (10, None, 1), (None, 12, 1),
                                          (0, 0, 1), (10, 20, 0)])
def test_usage(a, b, unknown):
    record = dict(calls=1, pending=0, prompt=a, output=b)
    settle(record)
    assert record == dict(calls=1, pending=0, prompt=a, output=b, unknown_calls=unknown)


@pytest.mark.parametrize("kind,stage", [(httpx.ConnectTimeout, "connect"), (httpx.ReadTimeout, "read")])
def test_timeout_ledger(monkeypatch, kind, stage):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, ModelTimeout
    ledger = dict(calls=0, pending=0, prompt=None, output=None)

    def send(req):
        ledger.update(calls=ledger["calls"] + 1, pending=1)
        raise kind("不应写入", request=req)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(send), trust_env=False) as client:
            with pytest.raises(ModelTimeout) as exc:
                await DeepSeekTransport(ModelSettings(api_key="offline"), client).complete(
                    [], max_tokens=24576, thinking=True, retries=0, timeout_seconds=120)
            settle(ledger, exc.value)

    asyncio.run(run())
    assert ledger == dict(calls=1, pending=1, prompt=None, output=None,
                          unknown_calls=1, timeout_stage=stage)
