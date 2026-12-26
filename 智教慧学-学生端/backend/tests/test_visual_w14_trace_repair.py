"""开放工作台 C：进程内 Agent 接收真实委托，仅替换模型传输，独立判据只消费审查请求中的真实页面证据。"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.services import planning_client, visual_pipeline
from visual_w14_open_result import record, summarize
import test_visual_w14_entry_restore_isolation as workspace
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import QUESTION, TRACE, fixed_page, scenario

SCHEMA = "lesson.fenwick.v1"
REASON = "首步漏更新祖先节点，检查更新循环的容量上界"


def audit(observations):
    rows = observations["runs"]
    for name in {row["name"] for row in rows}:
        assert sorted(row["width"] for row in rows if row["name"] == name) == [360, 390, 768, 960]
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
@pytest.mark.parametrize("declared", [False, True])
def test_trace_repair(monkeypatch, unchanged, declared):
    asyncio.run(run_repair(monkeypatch, unchanged, declared))


async def run_repair(monkeypatch, unchanged, declared):
    prompt = build_model_input(QUESTION)["prompt"]
    original = fixed_page(prompt, TRACE, faulty=True)
    if declared:
        original = "@playTrace:read\n" + fixed_page(prompt, """
let cursor = 0
const read = () => String(cursor)
function render(state) { cursor = state.index; paint(state) }
const applyInput = advance
""", faulty=True).replace("function render({events})", "function paint({events})")
    phases, reviews, prompts = [], [], []
    fields = dict(events=dict(kind="array", item_kind="object", meaning="操作记录"),
                  inputs=dict(kind="array", item_kind="string", meaning="操作序号"),
                  index=dict(kind="number", meaning="步号"))
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agents" / "learning_agent"))
    from learning_agent.service import create_app, DeepSeekTransport
    from learning_agent.settings import ModelSettings

    def respond(phase, payload):
        if phase == "plan":
            slot = dict(workspace.slot(SCHEMA), form="树状数组", required_actions=["下一步"],
                        acceptance=[dict(id="a", check="逐步核验树节点、更新路径与区间和")])
            return dict(intent=dict(workspace.intent(), goal=prompt, required=[prompt], convention="下标从一开始"),
                        plan=dict(needed=True, dominance="ui", slots=[slot]))
        if phase in ("compose", "repair"):
            assert payload["instruction"] == prompt
            if phase == "compose":
                page = original
            else:
                assert REASON in json.dumps(payload, ensure_ascii=False)
                current = payload["artifact"]["html"]
                assert current == original and current.count("i<size") == 1
                if not unchanged:
                    # 只给局部补丁，由真实 Agent 执行唯一匹配、合并和契约校验。
                    return dict(changes=[dict(before="i<size", after="i<=size")])
                page = current
            return dict(title="树状数组", html=page, snapshot_fields=fields)
        if phase == "tests":
            steps = [dict(action="click", selector="#next") for _ in range(4)]
            return dict(cases=[dict(name="依次更新并查询", steps=steps, expected={"index": 4})])
        assert phase == "review"
        violations = audit(payload["observations"])
        reviews.append(violations)
        status = "fail" if violations else "pass"
        return dict(verdict=status, checks=[dict(id="a", status=status,
                    reason=REASON if violations else "更新路径、节点和区间和一致")])

    requests = []
    failures = []

    async def capture(request):
        data = json.loads(request.content)
        assert request.headers["X-Student-ID"] == data["student_id"] == str(workspace.STUDENT_A)
        phase = request.url.path.rsplit("/", 1)[-1]
        protocol = data["context"].get("experiment_control_protocol")
        assert protocol == ("playTrace" if phase in ("compose", "repair") else None)
        requests.append(phase)

    async def complete(self, messages, **kwargs):
        phase = requests[-1]
        phases.append(phase)
        try:
            system, user = messages
            assert ("@playTrace:fixedInputs" in system["content"]) == (phase in ("compose", "repair"))
            data = json.loads(user["content"])
            assert "student_id" not in data
            assert "experiment_control_protocol" not in data.get("context", {})
            if phase in ("compose", "repair"):
                prompts.append(system["content"])
            answer = respond(phase, data)
            return SimpleNamespace(content=json.dumps(answer, ensure_ascii=False),
                                   prompt_tokens=10, completion_tokens=5)
        except Exception as error:
            failures.append(error)
            raise

    monkeypatch.setattr(DeepSeekTransport, "complete", complete)
    token = SecretStr("offline-agent")
    agent = create_app(ModelSettings(api_key=SecretStr("offline-model")), token)
    monkeypatch.setattr(planning_client, "settings", SimpleNamespace(
        AGENTARTS_WORKSPACE_RUNTIME=False, PLANNING_AGENT_URL="http://offline-agent",
        AI_SERVICE_TOKEN=token.get_secret_value(), PLANNING_AGENT_SIGNING_SECRET=SecretStr(""),
        PLANNING_AGENT_CONNECT_TIMEOUT_SECONDS=1))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=agent),
                                 event_hooks={"request": [capture]}) as client, \
            workspace.environment(monkeypatch, route="c") as env:
        monkeypatch.setattr(planning_client, "_shared_client", client)
        log = _install_real_browser_bridge(monkeypatch)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, "fenwick", prompt)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="trace-repair", source_kind="workspace",
                                         source_id="fenwick", instruction=prompt)
        assert await workspace.store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        if failures:
            raise failures[0]
        assert requests == phases
        assert reviews and "fenwick_update_path_mismatch:step=1" in reviews[0], phases
        runs = [call for call in log["calls"] if not call["discover"]]
        assert len(runs[0]["cases"]) == 3
        assert runs[0]["cases"][2]["restoreAfter"] == 2 and runs[0]["cases"][2]["resumeOnly"]
        assert runs[0]["cases"][1]["restoreAfter"] == 4
        first = record("c", prompts[0], original, visual_pipeline.bundle_trace(original),
                       runs[0]["cases"], runs[0]["raw_observations"],
                       observed_digest=runs[0]["artifact_digest"], violations=reviews[0])
        assert first["entry"] and first["bundled"] and first["offered"]
        assert first["status"] == "semantic_failed"
        if unchanged:
            assert phases == ["plan", "compose", "tests", "review", "repair"]
            assert result["status"] == "failed"
            async with env.session() as db:
                assert (await db.scalars(select(workspace.Version))).all() == []
            return
        assert result["status"] == "ready", (result, phases, reviews)
        assert phases == ["plan", "compose", "tests", "review", "repair", "review"]
        assert not reviews[1]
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
        restored = (await env.client.get(base)).json()
        persisted = restored["state"]["snapshot"]
        assert persisted == snapshot
        # 检查器重建 iframe 并恢复现场快照。以后端读回值核对回退重做后的全部字段。
        replay = scenario("存档重载后回退再查询", [1, 2, 3, 4, 3, 4], restore=4)
        replay["expected"] = persisted
        rows = await visual_pipeline.inspect_browser(restored["artifact"]["html"], [replay])
        assert not audit({"runs": rows})
        env.user["id"] = workspace.STUDENT_B
        denied = (await env.client.get(base)).status_code == 404
        assert denied
        final = record("c", prompts[1], original.replace("i<size", "i<=size", 1), html,
                       runs[1]["cases"], runs[1]["raw_observations"],
                       observed_digest=runs[1]["artifact_digest"], violations=reviews[1],
                       restored=all(row["matched"] for row in rows), saved=persisted == snapshot,
                       isolated=denied)
        summary = summarize([[first, final]])
        assert summary["tasks"] == summary["complete"] == summary["bundled"] == 1
        assert summary["first_complete"] == summary["fallback"] == 0
