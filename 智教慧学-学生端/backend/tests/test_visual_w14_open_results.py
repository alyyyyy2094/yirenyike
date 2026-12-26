"""W14-AV：复用开放 A/C 真实消息与合成页面，演练结果分类。"""
import asyncio
import json

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import MANUAL, QUESTION, fixed_page, scenario
from test_visual_w14_open_pair import ROOT, capture
from visual_w14_open_result import record, summarize


def test_manual_fallback_and_incomplete(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    prompt = build_model_input(QUESTION)["prompt"]
    log = _install_real_browser_bridge(monkeypatch)
    cases = [scenario("按序操作", [1, 2, 3, 4])]
    fragment = fixed_page(prompt, MANUAL, False) + "<!-- <script>playTrace()</script> -->"
    rows = asyncio.run(pipeline.inspect_browser(fragment, cases))
    digest = log["calls"][-1]["artifact_digest"]
    events = [json.loads(row["layout"]["text"].split("操作记录")[-1]) for row in rows]
    assert len(events) == 4 and all(event == events[0] for event in events)
    findings = verify_trajectory(QUESTION, {"events": events[0]})
    assert findings == []
    for route in ("a", "c"):
        calls = asyncio.run(capture(monkeypatch, route, prompt))
        system = calls[1][1][0]["content"]
        args = (route, system, fragment, fragment, cases)
        # 同一页面用作分类对照，不将一次浏览器执行计为两次。
        item = record(*args, rows, observed_digest=digest, violations=findings)
        assert item["offered"] == item["fallback"] == (route == "c")
        assert not item["entry"] and not item["bundled"]
        assert item["status"] == "missing_evidence"  # 未做存档与隔离
        # 以下只验证记录逻辑，不作为额外实测。
        checks = dict(restored=True, saved=True, isolated=True, observed_digest=digest)
        changed = fragment + "<p>第二版</p>"
        stale = record(route, system, changed, changed, cases, rows, violations=[], **checks)
        assert stale["status"] == "evidence_conflict"
        assert record(*args, rows, **checks)["status"] == "missing_evidence"
        duplicate = rows[:-1] + rows[:1]
        assert record(*args, duplicate, violations=[], **checks)["status"] == "missing_evidence"
        full = record(*args, rows, violations=[], **checks)
        assert full["status"] == "complete"
        totals = summarize([[item, full], [], [item]])
        assert totals["tasks"] == 3 and totals["complete"] == 1 and totals["first_complete"] == 0
        assert totals["no_artifact"] == totals["missing_evidence"] == 1
        assert totals["bundled"] == 0 and totals["fallback"] == (2 if route == "c" else 0)
