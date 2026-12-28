"""仅供无凭据进程和离线测试使用。公开差异须经重新运行确认。"""
import asyncio
import hashlib
import json

import pytest
from pydantic import ValidationError

from app.services import visual_pipeline as pipeline
import test_visual_w14_compact_tree as compact
import test_visual_w14_public_repair as public
import test_visual_w14_replay_tree as replay
import test_visual_w14_tree_loop as tree
from test_visual_w14_product_recovery import agent


TASK = tree.TASK + """
我常把中序和后序弄反。请用紧凑的竖屏练习页，画出带左右标记的树，用三行彩色字母卡对照遍历，
用一句话解释根的访问时机。显示最近一次成功删除的节点。将操作和当前结果放在上方，便于手机查看。"""


def messages(task=TASK):
    return [dict(role="system", content=compact.SYSTEM + """
运行时会用 applyInput 的返回对象重放每步，包括拒绝，初态和返回值都应包含三序数组。
仅 read 读取输入框。避免使用宿主名称 parent、location、opener。"""),
            dict(role="user", content=task)]


def repair(page, feedback, task=TASK):
    items = public.public_messages(page, feedback)
    data = json.loads(items[1]["content"])
    data["task"] = task
    items[1]["content"] = json.dumps(data, ensure_ascii=False)
    return items


def save(directory, name, obj):
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    if len(raw) > 262144:
        raise ValueError("超出留存上限")
    with (directory / name).open("xb") as out:
        out.write(raw)
    return hashlib.sha256(raw).hexdigest()


async def inspect(agent, directory, completion, report, task):
    report["stage"] = "parse"
    request = tree.request(agent)
    request.instruction = task
    page = agent._parse_completion("compose", request, agent.Slot.model_validate(request.slot), completion)
    report["stage"] = "static"
    html = pipeline.bundle_trace(page["html"])
    pipeline.check_html(html)
    report["stage"] = "browser"
    # 仅保存经过解析与静态检查的合成制品，避免将供应商回执或宿主字段加入复验输入。
    source = agent.parse_json_object(completion.content)
    receipt = dict(source=save(directory, "source.json", source), bundle=pipeline.digest(html),
                   cases=pipeline.digest(tree.cases()))
    report["original"] = receipt["source"]
    rows = await pipeline.inspect_browser(html, tree.cases())
    if len(rows) != 24 or any(type(r.get("matched")) is not bool or
                              not isinstance(r.get("mismatches"), list) for r in rows):
        raise ValueError("报告不完整")
    passed = sum(r["ok"] and r["matched"] and not r["mismatches"] for r in rows)
    report.update(total=24, passed=passed, source=hashlib.sha256(page["html"].encode()).hexdigest())
    if passed == 24:
        report["reason"] = "verified"
        save(directory, "verified.json", page)
        return None

    feedback = replay.public_diff(rows)
    receipt.update(passed=passed, feedback=feedback)
    report["audit"] = save(directory, "audit.json", receipt)
    if not feedback:
        report["reason"] = "no_public_difference"
        return None
    report["stage"] = "replay"
    tree.region(page["html"])
    raw = (directory / "source.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt["source"]:
        raise ValueError("复验原件变化")
    again, evidence = await replay.examine(agent, json.loads(raw))
    if dict(evidence, source=receipt["source"]) != receipt or again["html"] != page["html"]:
        report["reason"] = "unstable"
        return None
    report.update(reason="behavior_mismatch", feedback=feedback)
    return source


async def evaluate(agent, directory, completion, *, task=TASK, diagnostic=None):
    report = dict(stage="parse", response=hashlib.sha256(completion.content.encode()).hexdigest())
    candidate = None
    try:
        candidate = await inspect(agent, directory, completion, report, task)
    except agent._ProductViolation as exc:
        report.update(stage="contract", reason=exc.rule)
    except ValidationError as exc:
        report.update(stage="contract", reason="schema", errors=[e["type"] for e in exc.errors()[:6]])
    except pipeline.FragmentRejected as exc:
        report.update(stage="static", reason=exc.code)
        if diagnostic is not None:
            hint = diagnostic(exc)
            if hint:
                report["diagnostic"] = hint
    except (ValueError, AssertionError, pipeline.ActionFailure, pipeline.VerificationUnavailable) as exc:
        report["reason"] = type(exc).__name__
    save(directory, "check.json", report)
    return candidate


def test_reproduced(agent, tmp_path):
    page = replay.faulty()
    original = asyncio.run(evaluate(agent, tmp_path, tree.answer(page)))
    report = json.loads((tmp_path / "check.json").read_bytes())
    assert original == page and report["passed"] == 16 and report["reason"] == "behavior_mismatch"
    data = json.loads(repair(original, report["feedback"])[1]["content"])
    assert data["task"] == TASK and data["feedback"]["field"] == "last_deleted"
    assert all(case["name"] not in str(data) for case in tree.cases()[1:])


@pytest.mark.parametrize("mode", ["hidden", "unstable", "verified", "static"])
def test_stop(agent, tmp_path, monkeypatch, mode):
    calls = []

    async def browser(html, cases):
        calls.append(1)
        pos = 1 if mode == "hidden" else 0
        rows = [dict(name=c["name"], width=w, ok=True, matched=True, mismatches=[])
                for w in (960, 360, 390, 768) for c in cases]
        if mode != "verified" and len(calls) == 1:
            rows[pos].update(matched=False, mismatches=[dict(index=4, key="last_deleted", actual="null")])
        return rows

    monkeypatch.setattr(pipeline, "inspect_browser", browser)
    page = replay.faulty()
    if mode == "static":
        page["html"] += "<script>parent.postMessage('x')</script>"
    assert asyncio.run(evaluate(agent, tmp_path, tree.answer(page))) is None
    report = json.loads((tmp_path / "check.json").read_bytes())
    assert report["reason"] == dict(hidden="no_public_difference", unstable="unstable",
                                    verified="verified", static="global")[mode]
    assert "feedback" not in report
    assert len(calls) == dict(hidden=1, unstable=2, verified=1, static=0)[mode]
    assert (tmp_path / "source.json").exists() == (mode != "static")
