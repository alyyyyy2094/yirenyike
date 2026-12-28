"""四主题共用制品验证入口。合成样例只证明行为与已知反例，不签发教学通过。"""
import asyncio
import json
from collections import Counter

import pytest

import test_visual_w14_deque_teaching as deque
import test_visual_w14_recursion_teaching as recursion
import test_visual_w14_tournament_teaching as tournament
import test_visual_w14_tree_history as tree
from test_visual_w14_product_recovery import agent, request_for, sample
from test_visual_w14_recursion_reset import reset_cases
from test_visual_w14_tree_loop import answer


def candidate(topic):
    if topic == "tournament":
        return tournament.fixture(False), tournament.cases()
    if topic == "recursion":
        page = recursion.fixture(False)
        page["html"] = page["html"].replace(
            "function render(s){", "function render(s){\ndocument.querySelector('#cmd').disabled=s.phase!=='idle';")
        assert ".disabled=" in page["html"]
        # 运行期间不强填锁定输入。分别检验空闲草稿与运行态复位。
        suite = [c for c in recursion.cases() if c["name"] != "带草稿复位"]
        return answer(page), suite + reset_cases()
    page, _ = sample(tree=topic == "tree")
    del page["snapshot_fields"]["reason"]["text_data"]
    if topic == "deque":
        page["html"] = deque.source_page(deque.DEQUE, dict(
            push_front="首插", push_rear="尾插", pop_front="首删", pop_rear="尾删"))
        return answer(page), deque.cases()
    # 注入真实出现过的矛盾，保留算法和快照。
    page["html"] = page["html"].replace(
        "textContent=JSON.stringify(s)", "textContent='最近删除'+s.last_deleted+'已移出三序 '+JSON.stringify(s)")
    return answer(page), tree.teaching_cases()


def verdict(topic, suite, rows):
    expected = Counter((c["name"], width) for c in suite for width in (360, 390, 768, 960))
    if not rows or Counter((r["name"], r["width"]) for r in rows) != expected:
        return "证据不完整"
    if any(not r["ok"] or not r["matched"] or r["mismatches"] for r in rows):
        return "行为失败"
    if topic == "tree":
        for row in rows:
            flags = tree.teaching_flags(row)
            if flags["stale"] or flags["misleading_back"]:
                return "教学提示冲突"
    return "教学待复核"


def test_verdict():
    suite = tree.teaching_cases()[:1]
    rows = [dict(name=suite[0]["name"], width=w, ok=True, matched=True, mismatches=[],
                 layout=dict(text="最近删除 D，当前树中已有 D")) for w in (360, 390, 768, 960)]
    assert verdict("tree", suite, rows) == "教学待复核"
    assert verdict("tree", suite, rows[:-1] + rows[:1]) == "证据不完整"
    rows[0]["layout"]["text"] = "最近删除 D，已不在当前三序中"
    assert verdict("tree", suite, rows) == "教学提示冲突"
    rows[1]["matched"] = False
    assert verdict("tree", suite, rows) == "行为失败"


@pytest.mark.parametrize("topic,count", [("tree", 3), ("deque", 8), ("recursion", 10), ("tournament", 9)])
def test_candidate(agent, tmp_path, topic, count):
    completion, suite = candidate(topic)
    assert len(suite) == count
    req = request_for(agent, json.loads(completion.content))
    req.slot.update(state_schema=f"lesson.{topic}.v1")
    rows = asyncio.run(deque.evaluate_suite(agent, tmp_path, completion, req, suite))
    report = json.loads((tmp_path / "check.json").read_bytes())
    assert rows and report["passed"] == count * 4, report
    assert verdict(topic, suite, rows) == ("教学提示冲突" if topic == "tree" else "教学待复核")
    if topic == "tree":
        flags = [tree.teaching_flags(r) for r in rows]
        assert sum(f["stale"] for f in flags) == 8
        assert all(f["stale"] == ("重新插入" in f["name"]) for f in flags)
