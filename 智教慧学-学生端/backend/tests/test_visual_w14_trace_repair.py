"""开放工作台 C：固定生成替身，独立判据只消费审查请求中的真实页面证据。"""
import asyncio
import json

import pytest
from sqlalchemy import select

import test_visual_w14_entry_restore_isolation as workspace
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import QUESTION, TRACE, fixed_page

SCHEMA = "lesson.fenwick.v1"
REASON = "首步漏更新祖先节点，检查更新循环的容量上界"


def audit(observations):
    rows = observations["runs"]
    assert sorted(row["width"] for row in rows) == [360, 390, 768, 960]
    findings = []
    for row in rows:
        assert row["ok"] and row["matched"]
        layout = row.get("layout") or rows[row["same_layout_as_run_index"]]["layout"]
        events = json.loads(layout["text"].split("操作记录")[-1])
        assert len(events) == 5
        findings.append(verify_trajectory(QUESTION, {"events": events}))
    assert all(item == findings[0] for item in findings)
    return findings[0]


@pytest.mark.parametrize("unchanged", [False, True], ids=["修复", "重复故障"])
def test_trace_repair(monkeypatch, unchanged):
    asyncio.run(run_repair(monkeypatch, unchanged))


async def run_repair(monkeypatch, unchanged):
    prompt = build_model_input(QUESTION)["prompt"]
    phases, reviews = [], []
    fields = dict(events=dict(kind="array", item_kind="object", meaning="操作记录"),
                  inputs=dict(kind="array", item_kind="string", meaning="操作序号"),
                  index=dict(kind="number", meaning="步号"))
    usage = dict(prompt_tokens=10, completion_tokens=5)

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        protocol = payload["context"].get("experiment_control_protocol")
        assert protocol == ("playTrace" if phase in ("compose", "repair") else None)
        if phase == "plan":
            slot = dict(workspace.slot(SCHEMA), form="树状数组", required_actions=["下一步"],
                        acceptance=[dict(id="a", check="逐步核验树节点、更新路径与区间和")])
            return dict(intent=dict(workspace.intent(), goal=prompt, required=[prompt], convention="下标从一开始"),
                        plan=dict(slots=[slot]), usage=usage)
        if phase in ("compose", "repair"):
            assert payload["instruction"] == prompt
            if phase == "compose":
                page = fixed_page(payload["instruction"], TRACE, faulty=True)
            else:
                assert payload["issues"]["review"]["checks"][0]["reason"] == REASON
                current = payload["artifact"]["html"]
                assert current == fixed_page(prompt, TRACE, faulty=True) and current.count("i<size") == 1
                # 对实际收到的制品作一次局部修改。反例重交未装配的原片段，装配后应命中重复检测。
                page = (fixed_page(payload["instruction"], TRACE, faulty=True) if unchanged
                        else current.replace("i<size", "i<=size", 1))
            return dict(workspace.product(payload, page, fields), title="树状数组")
        if phase == "tests":
            steps = [dict(action="click", selector="#next") for _ in range(4)]
            return dict(cases=[dict(name="依次更新并查询", steps=steps, expected={"index": 4})], usage=usage)
        assert phase == "review"
        violations = audit(payload["observations"])
        reviews.append(violations)
        status = "fail" if violations else "pass"
        return dict(verdict=status, checks=[dict(id="a", status=status,
                    reason=REASON if violations else "更新路径、节点和区间和一致")], usage=usage)

    async with workspace.environment(monkeypatch, route="c", model=post) as env:
        log = _install_real_browser_bridge(monkeypatch)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, "fenwick", prompt)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="trace-repair", source_kind="workspace",
                                         source_id="fenwick", instruction=prompt)
        assert await workspace.store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        assert reviews and "fenwick_update_path_mismatch:step=1" in reviews[0], phases
        if unchanged:
            assert phases == ["plan", "compose", "tests", "review", "repair"]
            assert result["status"] == "failed"
            async with env.session() as db:
                assert (await db.scalars(select(workspace.Version))).all() == []
            return
        assert result["status"] == "ready", (result, phases, reviews)
        assert phases == ["plan", "compose", "tests", "review", "repair", "review"]
        assert not reviews[1]
        runs = [call for call in log["calls"] if not call["discover"]]
        assert len(runs) == 2 and runs[0]["cases"] == runs[1]["cases"]
        base = f"/a/{result['slots'][0]['app_id']}/versions/1"
        detail = (await env.client.get(base)).json()
        html = detail["artifact"]["html"]
        assert html.count("function playTrace(") == 1 and "i<=size" in html
        desktop = next(r for r in runs[1]["raw_observations"] if r["width"] == 960)
        snapshot = json.loads(desktop["trace"][-1]["snapshot"])
        assert not verify_trajectory(QUESTION, {"events": snapshot["events"]})
        saved = await env.client.put(base + "/state", json=dict(
            schema=SCHEMA, revision=0, last_seq=1, snapshot=snapshot))
        assert saved.status_code == 200, saved.text
        assert (await env.client.get(base)).json()["state"]["snapshot"] == snapshot
        env.user["id"] = workspace.STUDENT_B
        assert (await env.client.get(base)).status_code == 404
