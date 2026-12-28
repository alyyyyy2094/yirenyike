"""无行号的树提示单补丁诊断。只构建请求并离线复验，不连接模型。"""
import asyncio
import json

import test_visual_w14_blind_repair as dx
from app.services import visual_pipeline as pipeline
from test_visual_w14_product_recovery import agent, request_for
from test_visual_w14_tree_loop import answer
from tools import visual_w14_repair_lab as lab


def inputs():
    page, public, hidden = dx.scenario("树")
    return page, public, hidden, dx.render_region(page["html"])


async def baseline():
    messages = await dx.baseline("树")
    assert messages and len(messages) == 2
    task = json.loads(messages[1]["content"])
    assert task["html"] == inputs()[0]["html"]
    assert set(task) == {"html", "task", "feedback"}
    assert set(task["feedback"]) == {"actions", "issue"}
    assert "B right C" not in str(messages)
    return messages


async def validate(agent, completion, folder):
    original, public, hidden, region = inputs()
    req = request_for(agent, original)
    req.instruction = dx.TREE_TASK
    req.artifact = agent._parse_completion(
        "compose", req, agent.Slot.model_validate(req.slot), answer(original))
    cases = public + hidden
    path = folder / "behavior.json"
    candidate = await lab.evaluate(req, completion, lines=region, cases=cases,
                                   report_path=path, prior_tokens=0)
    if candidate is None:
        report = json.loads(path.read_text("utf8"))
        return dict(stage=report["stage"], reason=report["reason"])
    assert req.artifact["html"] == original["html"]
    with (folder / "candidate.json").open("x", encoding="utf8") as f:
        json.dump(candidate, f, ensure_ascii=False)
    rows = await pipeline.inspect_browser(pipeline.bundle_trace(candidate["html"]), cases)
    grades = dx.verdicts("树", rows, cases)
    evidence = [dict(name=r["name"], width=r["width"], grade=g, text=r["layout"]["text"][:800],
                     matched=r["matched"], ok=r["ok"], clipped=r["layout"].get("clipped"))
                for r, g in zip(rows, grades, strict=True)]
    passed = grades.count("一致")
    return dict(stage="teaching", reason="verified" if passed == 12 else "needs_review",
                passed=passed, total=12, hidden_pass=sum(
                    e["grade"] == "一致" and e["name"] != public[0]["name"] for e in evidence),
                details=evidence)


def test_probe(agent, tmp_path):
    messages = asyncio.run(baseline())
    assert "s.last_deleted" not in messages[0]["content"]
    reply = answer(dict(changes=[dict(before=dx.STALE, after=dx.ACCURATE)]))
    result = asyncio.run(validate(agent, reply, tmp_path))
    assert result["passed"] == 12 and result["hidden_pass"] == 8
