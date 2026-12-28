"""片段边界离线实验。只返回由现有检查器确认的标签名，原件不运行、不留存。"""
import asyncio
import json
import re

import pytest

from app.services import visual_pipeline as pipeline
import test_visual_w14_generated_repair as generated
import test_visual_w14_tree_loop as tree
from test_visual_w14_product_recovery import agent, sample
from test_visual_w14_repair_probe import patch


def tag_hint(exc):
    if exc.code != "tag":
        return None
    match = re.fullmatch(r"禁止标签 ([a-z]{1,16})", str(exc))
    if not match:
        return None
    name = match[1]
    # 由同一静态门确认，避免维护两套标签清单或转发任意异常文本。
    try:
        pipeline.FragmentGuard().handle_starttag(name, [])
    except pipeline.FragmentRejected as confirmed:
        if confirmed.code == "tag":
            return dict(rule="tag", tag=name)
    return None


def messages():
    items = generated.messages()
    items[0]["content"] += ("输出嵌入现有页面的局部片段。宿主提供文档外壳和视口，"
                            "无需文档声明、页面头部或元数据。控件用普通容器和按钮，不用表单、链接或嵌入页面。")
    return items


def inspect_fragment(html):
    try:
        pipeline.check_html(pipeline.bundle_trace(html))
    except pipeline.FragmentRejected as exc:
        return {"reason": exc.code, "feedback": tag_hint(exc)}
    return None


def markup_region(html):
    # 仅开放声明后、唯一脚本前的标记，保留模式行、脚本和后缀。
    lines = html.splitlines()
    scripts = list(re.finditer(r"<\s*/?\s*script\b", html, re.I))
    if (not lines or lines[0] != "@playTrace:read" or len(scripts) != 2
            or lines.count("<script>") != 1 or lines.count("</script>") != 1
            or not 1 < lines.index("<script>") < lines.index("</script>")):
        raise ValueError("无法明确标记区域")
    return 2, lines.index("<script>")


@pytest.mark.parametrize("tag", ["meta", "form", "a", "body", "iframe", "object"])
def test_tag_only(tag):
    result = inspect_fragment(f'<{tag} title="私有哨兵" src="不可转发">')
    assert result == {"reason": "tag", "feedback": {"rule": "tag", "tag": tag}}


@pytest.mark.parametrize("code,message", [("tag", "禁止标签 div"), ("resource", "禁止标签 meta"),
                                          ("tag", "禁止标签 meta 私有哨兵"), ("tag", "禁止标签 secret")])
def test_no_arbitrary_text(code, message):
    assert tag_hint(pipeline.FragmentRejected(code, message)) is None


def test_markup_boundary():
    html = "@playTrace:read\n<p>控件</p>\n<script>\nrender()\n</script>"
    for invalid in (html + "<SCRIPT>1</SCRIPT>", html.replace("<script>", "<script async>"),
                    html.replace("@playTrace:read", "未知")):
        with pytest.raises(ValueError):
            markup_region(invalid)


def test_markup_repair(agent, tmp_path):
    page, _ = sample(tree=True)
    del page["snapshot_fields"]["reason"]["text_data"]
    marker = '<meta name="viewport" content="width=device-width">'
    page["html"] = page["html"].replace("<input", marker + "<input")
    assert inspect_fragment(page["html"])["feedback"] == dict(rule="tag", tag="meta")
    req = tree.request(agent)
    req.artifact = page
    for i, (answer, reason) in enumerate([
        (patch("s.last_deleted=x", "s.last_deleted=null"), "outside_region"),
        (patch(marker, "<script>1</script>"), "script_boundary"),
        (patch(marker, "<iframe></iframe>"), "tag"),
        (patch(marker, ""), "verified"),
    ]):
        report = tmp_path / f"{i}.json"
        candidate = asyncio.run(tree.lab.evaluate(req, tree.answer(answer), lines=markup_region(page["html"]),
                                                  cases=tree.cases(), report_path=report, prior_tokens=150))
        result = json.loads(report.read_text("utf8"))
        assert result["reason"] == reason
        if candidate:
            assert reason == "verified" and result["passed"] == 24
            assert candidate["html"] == page["html"].replace(marker, "")
        else:
            assert reason != "verified"
