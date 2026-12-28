"""仅供无凭据实验进程使用。合成原件与宿主摘要分开，隐藏用例不进入反馈。"""
import asyncio
import hashlib
import json

import httpx
import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import FRONTEND
from test_visual_w14_product_recovery import agent, sample
from test_visual_w14_repair_probe import patch
import test_visual_w14_tree_loop as tree


def timeout_stage(exc):
    from learning_agent.llm_planning import ModelTimeout

    if isinstance(exc, ModelTimeout) and exc.stage in ("connect", "write", "read", "pool"):
        return exc.stage
    if isinstance(exc, TimeoutError):
        return "deadline"
    return "unknown"


def safe_actual(raw, expected):
    # 只开放公开题面字母及小整数，不回传任意字符串、嵌套对象或截断文本。
    if raw == "未上报该字段":
        return {"status": "missing"}
    if isinstance(raw, str) and len(raw) < 160:
        try:
            value = json.loads(raw)
        except (ValueError, RecursionError):
            return {"status": "redacted"}
        if value is None:
            return {"value": None}
        if type(expected) is int and type(value) is int and 0 <= value <= 26:
            return {"value": value}
        if isinstance(value, str) and value in ("", "A", "B", "C", "D", "E"):
            return {"value": value}
        if isinstance(value, list) and len(value) <= 6 and all(x in tuple("ABCDE") for x in value):
            return {"value": value}
    return {"status": "redacted"}


def public_diff(rows):
    # 只使用预先指定的公开恢复例，期望和操作均取自宿主。其余五例仅参与验收。
    case = tree.cases()[0]
    for row in rows:
        if row["name"] != case["name"] or row["width"] not in (960, 360, 390, 768):
            continue
        for diff in row["mismatches"]:
            key = diff.get("key")
            if (diff.get("index") != len(case["steps"]) or not isinstance(key, str)
                    or key not in case["expected"]):
                continue
            expected = case["expected"][key]
            steps = [{k: step[k] for k in ("action", "selector", "value") if k in step}
                     for step in case["steps"]]
            return dict(width=row["width"], steps=steps, restoreAfter=case["restoreAfter"],
                        field=key, expected=expected, actual=safe_actual(diff.get("actual"), expected))
    return None


async def examine(agent, page):
    req = tree.request(agent)
    product = agent._parse_completion("compose", req, agent.Slot.model_validate(req.slot), tree.answer(page))
    html = pipeline.bundle_trace(product["html"])
    pipeline.check_html(html)
    rows = await pipeline.inspect_browser(html, tree.cases())
    if len(rows) != 24 or any(type(r.get("matched")) is not bool or
                              not isinstance(r.get("mismatches"), list) for r in rows):
        raise ValueError("不完整报告")
    passed = sum(r["ok"] and r["matched"] and not r["mismatches"] for r in rows)
    return product, dict(bundle=pipeline.digest(html), cases=pipeline.digest(tree.cases()),
                         passed=passed, feedback=public_diff(rows))


async def retain(agent, directory, page):
    _, report = await examine(agent, page)
    if report["passed"] == 24:
        raise ValueError("无需保留通过件")
    raw = json.dumps(page, ensure_ascii=False, allow_nan=False).encode()
    if len(raw) > 262144:
        raise ValueError("原件超限")
    with (directory / "failed.json").open("xb") as out:
        out.write(raw)
    return dict(report, source=hashlib.sha256(raw).hexdigest())


async def replay(agent, directory, receipt):
    # 摘要由调用方独立持有，文件本身没有决定可信性的权限。
    with (directory / "failed.json").open("rb") as src:
        raw = src.read(262145)
    if len(raw) > 262144 or hashlib.sha256(raw).hexdigest() != receipt["source"]:
        raise ValueError("原件不一致")
    if receipt["cases"] != pipeline.digest(tree.cases()):
        raise ValueError("裁判不一致")
    page = json.loads(raw)
    if pipeline.digest(pipeline.bundle_trace(page["html"])) != receipt["bundle"]:
        raise ValueError("运行时不一致")
    product, report = await examine(agent, page)
    if dict(report, source=receipt["source"]) != receipt:
        raise ValueError("复验摘要不一致")
    return product


@pytest.mark.parametrize("kind,stage", [(httpx.ConnectTimeout, "connect"), (httpx.ReadTimeout, "read"),
                                        (httpx.WriteTimeout, "write"), (httpx.PoolTimeout, "pool"),
                                        (httpx.TimeoutException, "unknown")])
def test_timeout(monkeypatch, kind, stage):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent.llm_planning import DeepSeekTransport, ModelSettings, ModelTimeout
    calls = []

    def send(req):
        calls.append(req)
        raise kind("不可记录", request=req)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
            with pytest.raises(ModelTimeout) as caught:
                await DeepSeekTransport(ModelSettings(api_key="offline"), client).complete(
                    [], max_tokens=24576, thinking=True, retries=0)
            assert timeout_stage(caught.value) == stage

    asyncio.run(run())
    assert len(calls) == 1
    assert timeout_stage(TimeoutError()) == "deadline"
    assert timeout_stage(Exception("MODEL_TIMEOUT")) == "unknown"


def test_public_only():
    public, hidden = tree.cases()[:2]
    row = dict(name=hidden["name"], width=960, mismatches=[
        dict(index=4, key="preorder", expected="哨兵", actual='["A","哨兵"]')])
    assert public_diff([row]) is None
    result = public_diff([row, dict(row, name=public["name"])])
    assert result["actual"] == {"status": "redacted"}
    assert result["expected"] == list("ABDC")
    assert "哨兵" not in str(result) and hidden["name"] not in str(result)
    assert safe_actual("未上报该字段", []) == {"status": "missing"}
    assert safe_actual('["A","D"]', []) == {"value": ["A", "D"]}


def faulty():
    page, _ = sample(tree=True)
    del page["snapshot_fields"]["reason"]["text_data"]
    page["html"] = page["html"].replace("s.last_deleted=x", "s.last_deleted=null")
    return page


def test_rejected_not_saved(agent, tmp_path, monkeypatch):
    page = faulty()
    page["html"] += "<script>parent.postMessage('x')</script>"
    monkeypatch.setattr(pipeline, "inspect_browser", lambda *_: pytest.fail("不可运行"))
    with pytest.raises(pipeline.FragmentRejected):
        asyncio.run(retain(agent, tmp_path, page))
    assert not list(tmp_path.iterdir())


def test_replay(agent, tmp_path):
    receipt = asyncio.run(retain(agent, tmp_path, faulty()))
    assert json.loads((tmp_path / "failed.json").read_text("utf8")) == faulty()
    diff = receipt["feedback"]
    assert receipt["passed"] == 16
    assert diff["field"] == "last_deleted" and diff["expected"] == "E"
    assert diff["actual"] == {"value": None} and diff["restoreAfter"] == 2
    assert len(diff["steps"]) == 4
    with pytest.raises(ValueError, match="裁判不一致"):
        asyncio.run(replay(agent, tmp_path, dict(receipt, cases="changed")))
    with pytest.raises(ValueError, match="运行时不一致"):
        asyncio.run(replay(agent, tmp_path, dict(receipt, bundle="changed")))
    req = tree.request(agent)
    req.artifact = asyncio.run(replay(agent, tmp_path, receipt))
    answer = tree.answer(patch("s.last_deleted=null", "s.last_deleted=x"))
    path = tmp_path / "verified.json"
    candidate = asyncio.run(tree.lab.evaluate(req, answer, lines=tree.region(req.artifact["html"]),
                                            cases=tree.cases(), report_path=path, prior_tokens=150))
    assert candidate and json.loads(path.read_text("utf8"))["passed"] == 24
    # 另建反例副本，保留原始失败件。
    changed = tmp_path / "changed"
    changed.mkdir()
    (changed / "failed.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="原件不一致"):
        asyncio.run(replay(agent, changed, receipt))
