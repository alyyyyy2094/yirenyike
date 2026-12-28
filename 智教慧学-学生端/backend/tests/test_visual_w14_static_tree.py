"""静态拦截仅返回固定类别。补丁仍须通过原安全门及独立浏览器。"""
import asyncio
import json
import re

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_product_recovery import agent, sample
from test_visual_w14_repair_probe import patch
import test_visual_w14_tree_loop as tree


def static_hint(exc):
    if exc.code != "global":
        return None
    match = re.match(r"禁止标签或接口 ([a-zA-Z]+)\s*[.(=,\[]，位置 ", str(exc))
    if match and match[1].lower() in {"parent", "location", "opener"}:
        return {"rule": "global", "name": match[1].lower()}
    return None


@pytest.mark.parametrize("code,name", [
    ("function visit(parent,node){return parent.left}", "parent"),
    ("const location={};location.x=1", "location"),
    ("parent.postMessage('哨兵','*')", "parent"),
    ("eval('哨兵')", None),
])
def test_hint(code, name):
    with pytest.raises(pipeline.FragmentRejected) as error:
        pipeline.check_html(f"<script>{code}</script>")
    hint = static_hint(error.value)
    assert hint == ({"rule": "global", "name": name} if name else None)


def test_static_repair(agent, tmp_path):
    page, _ = sample(tree=True)
    del page["snapshot_fields"]["reason"]["text_data"]
    old = "const nodes=s.nodes"
    local = "const parent=s;const nodes=parent.nodes"
    page["html"] = page["html"].replace(old, local)
    with pytest.raises(pipeline.FragmentRejected) as error:
        asyncio.run(tree.inspect(agent, tree.answer(page)))
    assert static_hint(error.value) == {"rule": "global", "name": "parent"}
    req = tree.request(agent)
    req.artifact = page
    for i, replacement in enumerate(["const nodes=parent.nodes", "const owner=s;const nodes=owner.nodes"]):
        path = tmp_path / f"{i}.json"
        candidate = asyncio.run(tree.lab.evaluate(req, tree.answer(patch(local, replacement)),
                                lines=tree.region(page["html"]), cases=tree.cases(),
                                report_path=path, prior_tokens=18812))
        result = json.loads(path.read_text("utf8"))
        if i:
            assert candidate and result["passed"] == 24
        else:
            assert candidate is None and result["stage"] == "static" and result["reason"] == "global"


def messages():
    from test_visual_w14_compact_tree import messages as compact
    items = compact()
    items[1]["content"] += "用分层圆点和连线画树，三种遍历分别用不同颜色。在脚本中避免使用宿主全局名称作为局部变量。"
    return items


def repair(html, feedback):
    items = tree.repair(html, feedback)
    if feedback.get("rule") == "global":
        items[0]["content"] += "静态检查拒绝了该名称。局部变量请改名，涉及宿主访问则移除，严禁绕过安全检查。"
    return items
