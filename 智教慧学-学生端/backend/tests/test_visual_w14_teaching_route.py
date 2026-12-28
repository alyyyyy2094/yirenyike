"""离线回放教学证据到既有审查决策。只对本项作判断，不授权发布。"""
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

import test_visual_w14_blind_repair as dx
from app.services import visual_pipeline as pipeline
from test_visual_w14_frozen_alignment import run

BUDGET = dict(calls_left=3, tokens_left=60000, seconds_left=200, repairs_left=1,
              supplements_left=1, next_tokens=6000, reserve_tokens=9000,
              next_seconds=1, reserve_seconds=10)


def review(topic, evidence, budget, *, fixed=False):
    page, rows = evidence
    _, public, hidden = dx.scenario(topic)
    suite = public + hidden
    expected = Counter((c["name"], w) for c in suite for w in dx.merge.WIDTHS)
    if Counter((r.get("name"), r.get("width")) for r in rows) != expected:
        return "stop", None
    # 行为失败交回原浏览器分支，不用教学反馈覆盖状态、布局或验证器故障。
    if any(r.get("ok") is not True or r.get("matched") is not True or r.get("mismatches") != []
           or not isinstance(r.get("layout"), dict) for r in rows):
        return "stop", None
    if pipeline.diagnose(dict(phase="browser", runs=rows), budget)["action"] != "review":
        return "stop", None
    by_case = []
    for case in suite:
        group = [r for r in rows if r["name"] == case["name"]]
        # 合成页只有一个教学区。附加段落可能否定算式或陈述相反事实，不做自动裁决。
        def complete(row):
            layout = row["layout"]
            text = layout.get("text")
            if not isinstance(text, str) or len(text) >= 800 or layout.get("clipped"):
                return False
            lines = text.strip().splitlines()
            if topic == "递归":
                return len(lines) == 3 and lines[1].startswith("步骤 ")
            reason = case["expected"]["reason"]
            return len(lines) == 5 + bool(reason) and (not reason or lines[-1] == reason)

        grades = set(dx.verdicts(topic, group, [case])) if all(map(complete, group)) else set()
        by_case.append("pass" if grades == {"一致"} else "fail" if grades == {"矛盾"} else "unknown")
    # 未公开错误不产生提示，也不把隐藏用例、文字或浏览器行放进反馈。
    status = "pass" if all(g == "pass" for g in by_case) else "unknown"
    if by_case[0] == "fail" and "unknown" not in by_case:
        status = "fail"
    check = dict(id="teaching", status=status, reason="公开轨迹显示与独立状态冲突" if status == "fail" else "")
    observation = dict(phase="review", runs=rows, checks=[check], verdict=status, expected_ids=["teaching"])
    action = pipeline.diagnose(observation, budget)["action"]
    if action == "supplement" and fixed:
        # 冻结用例不允许生成额外测试，沿用 generate 的缺证据停止策略。
        return "stop", None
    if action == "repair" and status == "fail":
        visible = [r for r in rows if r["name"] == public[0]["name"]]
        return action, dx.messages(topic, page, visible, public)
    return action, None


def replay(topic, html):
    page, public, hidden = dx.scenario(topic)
    page["html"] = html
    return page, run(pipeline.bundle_trace(html), public + hidden)


def test_saved_candidate():
    path = Path(__file__).resolve().parents[2] / "tmp/w14-dy-92f3159c-run01/1/candidate.json"
    if not path.exists():
        pytest.skip("本地未留存 DY 原件，不能计入历史复验")
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "c96e4a4c2956f3f347fe2dd4439cdf13f0a96c768ddd6c49b8bd8015b5af9843"
    page = json.loads(raw)
    original = dx.scenario("树")[0]["html"]
    assert dx.lab._scope(original, page["html"], dx.render_region(original)) is None
    evidence = replay("树", page["html"])
    assert review("树", evidence, BUDGET) == ("supplement", None)
    assert review("树", evidence, BUDGET, fixed=True) == ("stop", None)
    assert review("树", evidence, dict(BUDGET, supplements_left=0)) == ("stop", None)


@pytest.mark.parametrize("topic", ["树", "递归"])
def test_after_restore(topic):
    page, public, hidden = dx.scenario(topic)
    assert all(c["restoreAfter"] < len(c["steps"]) for c in public + hidden)
    evidence = replay(topic, page["html"])
    action, prompt = review(topic, evidence, BUDGET)
    assert action == "repair" and prompt
    assert json.loads(prompt[1]["content"])["html"] == page["html"]
    assert not any(c["name"] in str(prompt) for c in hidden)
    assert review(topic, evidence, dict(BUDGET, repairs_left=0)) == ("stop", None)
    assert review(topic, evidence, dict(BUDGET, tokens_left=1)) == ("stop", None)
    page, rows = evidence
    rows[0]["layout"]["text"] = ""
    assert review(topic, evidence, BUDGET) == ("supplement", None)
    assert review(topic, (page, rows[:-1] + rows[:1]), BUDGET) == ("stop", None)
    rows[0]["matched"] = False
    assert review(topic, evidence, BUDGET) == ("stop", None)


def test_equivalent_arithmetic():
    evidence = replay("递归", dx.merge.page(dx.merge.WORDS)["html"])
    assert review("递归", evidence, BUDGET) == ("accept", None)
    # 同一公开轨迹仅一个窄屏冲突，不能把局部现象当作全局修复指令。
    mobile = next(r for r in evidence[1] if r["width"] == 360)
    mobile["layout"]["text"] = "按钮\n步骤 7 栈 [3,2,1]\n1+0=2"
    assert review("递归", evidence, BUDGET) == ("supplement", None)
    for text in ("不是 1+0=2", "本次合并结果为一", "1+0=1\n1+0=2", "错误示例\n1+0=2", ""):
        for r in evidence[1]:
            r["layout"]["text"] = "按钮\n步骤 7\n" + text
        assert review("递归", evidence, BUDGET) == ("supplement", None)


def test_hidden_only():
    page, public, _ = dx.scenario("树")
    evidence = replay("树", page["html"].replace(dx.STALE, dx.ONLY_D))
    assert review("树", evidence, BUDGET) == ("supplement", None)
    assert review("树", evidence, dict(BUDGET, supplements_left=0)) == ("stop", None)
    for text in ("最近删除D并非已移出三序", "最近删除D当前在树中\n最近删除D已移出三序", ""):
        for r in evidence[1]:
            if r["name"] == public[0]["name"]:
                lines = r["layout"]["text"].splitlines()
                r["layout"]["text"] = "\n".join([lines[0], text, *lines[-3:]])
        assert review("树", evidence, BUDGET) == ("supplement", None)
