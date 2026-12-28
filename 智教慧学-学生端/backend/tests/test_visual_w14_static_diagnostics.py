"""合成拒绝样例只验诊断，不执行脚本、不记录原文。"""
import asyncio
import json

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_product_recovery import agent
from test_visual_w14_recursion_teaching import evaluate, fixture
from test_visual_w14_tree_loop import answer


@pytest.mark.parametrize("text,name,form", [
    ("function consume(parent,child){}", "parent", "comma"),
    ("parent.postMessage('哨兵')", "parent", "member"),
    ("location = '哨兵'", "location", "equals"),
    ("opener['哨兵']", "opener", "bracket"),
    ("eval('哨兵')", "eval", "paren"),
    ("Function('哨兵')", "function", "paren"),
    ("const parent = 1;parent" + " " * 50 + ".value", "parent", "member"),
])
def test_global(text, name, form):
    with pytest.raises(pipeline.FragmentRejected) as caught:
        pipeline.check_html(f"<script>{text}</script>")
    assert caught.value.diagnostic == dict(rule="global", name=name, form=form)


def test_no_message_parsing():
    pipeline.check_html("<script>const parent = 1;function sum() {return 2}</script>")
    assert pipeline.FragmentRejected("global", "禁止标签或接口 parent.，位置 2").diagnostic is None
    assert pipeline.FragmentRejected("tag", "禁止标签 meta").diagnostic is None
    with pytest.raises(pipeline.FragmentRejected) as caught:
        pipeline.check_html('<img src="private">')
    assert caught.value.code == "resource" and caught.value.diagnostic is None


@pytest.mark.parametrize("injected,expected", [
    ("<form>哨兵</form>", dict(rule="tag", tag="form")),
    ("<script>function f(parent,child){return '哨兵'}</script>",
     dict(rule="global", name="parent", form="comma")),
])
def test_recursion_report(tmp_path, monkeypatch, agent, injected, expected):
    monkeypatch.setattr(pipeline, "inspect_browser", lambda *_: pytest.fail("不应执行被拒原件"))
    page = fixture(False)
    page["html"] += injected
    assert asyncio.run(evaluate(agent, tmp_path, answer(page))) is None
    assert [p.name for p in tmp_path.iterdir()] == ["check.json"]
    raw = (tmp_path / "check.json").read_text("utf8")
    assert "哨兵" not in raw
    report = json.loads(raw)
    assert report["stage"] == "static" and report["diagnostic"] == expected
