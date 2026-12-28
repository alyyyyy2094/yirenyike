"""递归合并的离线可见证据。只验证合成页面，不向模型提供隐藏轨迹。"""
import asyncio
import json
import re
import unicodedata
from collections import Counter

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_frozen_alignment import run
from test_visual_w14_product_recovery import agent, request_for
from test_visual_w14_recursion_teaching import TASK, fixture
from test_visual_w14_repair_probe import patch
from test_visual_w14_tree_loop import answer
from tools import visual_w14_repair_lab as lab

BAD = "s.current+' + '+s.last_return+' = '+(s.pending+1)"
GOOD = "s.current+' + '+s.last_return+' = '+s.pending"
WORDS = "s.last_return+' 加 '+s.current+' 等于 '+s.pending"
SPECIAL = "s.current+' + '+s.last_return+' = '+(s.input_value===3?s.pending:s.pending+1)"
WIDTHS = (360, 390, 768, 960)


def inspect_text(text, parent, child):
    # 仅识别单独一行的明确算式。多行冲突、否定、解释性段落等保留给复核。
    lines = unicodedata.normalize("NFKC", text).splitlines()
    candidates = [line.strip() for line in lines if re.search(r"[+=]|加|等于", line)]
    if len(candidates) != 1:
        return "证据不足"
    match = re.fullmatch(r"([0-9]{1,3})\s*(?:加|\+)\s*([0-9]{1,3})\s*(?:等于|=)\s*([0-9]{1,3})",
                         candidates[0])
    if not match:
        return "证据不足"
    a, b, result = map(int, match.groups())
    if sorted([a, b]) != sorted([parent, child]) or result != parent + child:
        return "算式错误"
    return "算式一致"


def page(expr):
    product = fixture(False)
    html = product["html"].replace("function render(s){", """function render(s){
  document.querySelector('#cmd').disabled=s.phase!=='idle'
  const explanation=s.phase==='consume'?(""" + expr + """):''
""").replace("JSON.stringify(s)", r"'步骤 '+s.index+' 栈 '+JSON.stringify(s.call_stack)+'\n'+explanation")
    product["html"] = html
    return product


def probe(n, index, parent, child):
    steps = [] if n == 3 else [dict(action="fill", selector="#cmd", value=str(n))]
    steps.extend(dict(action="click", selector="#next") for _ in range(index))
    return dict(name=f"输入{n}第{index}步", steps=steps, restoreAfter=len(steps)-1,
                expected=dict(index=index, input_value=n, current=parent, last_return=child,
                              last_return_from=parent-1, call_stack=list(range(n, parent-1, -1)),
                              finished=False))


def judge(rows, cases):
    facts = {c["name"]: c["expected"] for c in cases}
    if not cases or len(facts) != len(cases):
        return ["证据不完整"]
    if Counter((r["name"], r["width"]) for r in rows) != Counter(
            (name, w) for name in facts for w in WIDTHS):
        return ["证据不完整"]
    results = []
    for row in rows:
        state = facts[row["name"]]
        layout = row["layout"]
        if not row["ok"] or not row["matched"] or row["mismatches"] or layout.get("clipped") or len(layout["text"]) >= 800:
            results.append("交互或布局异常")
        else:
            results.append(inspect_text(layout["text"], state["current"], state["last_return"]))
    return results


def test_text():
    for text in ("2＋1＝3", "1 加 2 等于 3", "合并\n2 + 1 = 3"):
        assert inspect_text(text, 2, 1) == "算式一致"
    for text in ("2+1=4", "3+0=3"):
        assert inspect_text(text, 2, 1) == "算式错误"
    for text in ("已合并", "不是 2+1=3", "2+1=3\n2+1=4", "2+1", ""):
        assert inspect_text(text, 2, 1) == "证据不足"


@pytest.mark.parametrize("expr,expected", [(WORDS, "算式一致"), ("'已经合并'", "证据不足"),
                                            (BAD, "算式错误")])
def test_evidence(expr, expected):
    cases = [probe(3, 9, 2, 1)]
    rows = run(pipeline.bundle_trace(page(expr)["html"]), cases)
    assert judge(rows, cases) == [expected] * 4, [(r["width"], r["layout"]["text"]) for r in rows]


def first_failure(rows, public):
    results = judge(rows, public)
    if any(result not in ("算式一致", "算式错误") for result in results):
        return None
    for case in public:
        for row, result in zip(rows, results, strict=True):
            if row["name"] == case["name"] and result == "算式错误":
                state = case["expected"]
                return dict(step=state["index"], parent=state["current"],
                            child=state["last_return"], issue=result)
    return None


async def repair_once(agent, request, public, hidden, respond, path, monkeypatch):
    original = request.artifact["html"]
    public_rows = await pipeline.inspect_browser(pipeline.bundle_trace(original), public)
    feedback = first_failure(public_rows, public)
    if not feedback:
        return None, Counter()
    line, = [i for i, text in enumerate(original.splitlines(), 1) if "const explanation=" in text]
    completion = respond(dict(task=TASK, html=original, feedback=feedback))
    observed = []
    inspect = pipeline.inspect_browser

    async def record(html, cases):
        rows = await inspect(html, cases)
        observed.extend(rows)
        return rows

    # 保留原行为报告，另判教学文字。复用同一次隔离浏览器观测。
    suite = public + hidden
    with monkeypatch.context() as ctx:
        ctx.setattr(pipeline, "inspect_browser", record)
        candidate = await lab.evaluate(request, completion, lines=(line, line), cases=suite,
                                       report_path=path, prior_tokens=150)
    if candidate is None:
        return None, Counter()
    results = judge(observed, suite)
    return (candidate if all(item == "算式一致" for item in results) else None,
            Counter((r["name"], result) for r, result in zip(observed, results, strict=True)))


@pytest.mark.parametrize("change", [GOOD, SPECIAL], ids=["通用修复", "仅修公开输入"])
def test_repair_once(agent, tmp_path, monkeypatch, change):
    public = [probe(3, 7, 1, 0), probe(3, 9, 2, 1), probe(3, 11, 3, 3)]
    hidden = [probe(4, 14, 4, 6)]
    req = request_for(agent, {"title": "递归调用与返回"})
    req.instruction = TASK
    req.slot.update(state_schema="lesson.recursion.v1", acceptance=[dict(id="a", check="显示合并算式")])
    original = page(BAD)
    req.artifact = agent._parse_completion(
        "compose", req, agent.Slot.model_validate(req.slot), answer(original))
    calls = []

    def respond(message):
        calls.append(message)
        assert message == dict(task=TASK, html=original["html"],
                               feedback=dict(step=7, parent=1, child=0, issue="算式错误"))
        return answer(patch(BAD, change))

    path = tmp_path / "behavior.json"
    candidate, evidence = asyncio.run(repair_once(agent, req, public, hidden, respond, path, monkeypatch))
    assert len(calls) == 1 and req.artifact["html"] == original["html"]
    report = json.loads(path.read_text("utf8"))
    assert report["reason"] == "verified" and report["passed"] == 16, report
    for case in public:
        assert evidence[case["name"], "算式一致"] == 4
    assert evidence[hidden[0]["name"], "算式一致" if change == GOOD else "算式错误"] == 4
    if change == GOOD:
        assert candidate and candidate["html"] == original["html"].replace(BAD, GOOD)
    else:
        assert candidate is None


def test_incomplete_feedback():
    case = probe(3, 9, 2, 1)
    rows = [dict(name=case["name"], width=w, ok=True, matched=True, mismatches=[],
                 layout=dict(text="2+1=4")) for w in WIDTHS]
    assert first_failure(rows[:-1] + rows[:1], [case]) is None
    assert first_failure(rows, [case]) == dict(step=9, parent=2, child=1, issue="算式错误")
    for text in ("已合并", "提示" * 400 + "\n2+1=4"):
        rows[0]["layout"]["text"] = text
        assert first_failure(rows, [case]) is None
    rows[0]["layout"] = dict(text="2+1=4", clipped=["提示"])
    assert first_failure(rows, [case]) is None
