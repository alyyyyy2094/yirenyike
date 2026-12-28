"""多按钮工作台经真实发布接口保存，从新浏览器恢复并换端续做。"""
import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy import select

import test_visual_w14_entry_restore_isolation as workspace
from app.services import visual_pipeline as pipeline
from test_visual_w14_action_buttons import DEQUE, source_page, fill
from test_visual_w14_fixed_browser_e2e import FRONTEND, _install_real_browser_bridge
from test_visual_w14_fixed_reopen import reopen

TITLE = "双端队列初始 B、C，容量4。首尾插入和删除，空删拒绝并保留上次删除结果，支持回退与复位。"
SCHEMA = "lesson.deque.v1"


def state(items, inputs, last=None, reason=""):
    return dict(items=list(items), size=len(items), inputs=inputs, index=len(inputs),
                last_result=last, reason=reason)


@pytest.mark.parametrize("scenario", ["correct", "unchanged", "patch"])
def test_buttons_reopen(monkeypatch, scenario):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    asyncio.run(run(monkeypatch, scenario))


def test_recovered_matches_canonical(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    with monkeypatch.context() as baseline:
        canonical = asyncio.run(run(baseline, "correct"))
    recovered = asyncio.run(run(monkeypatch, "correct", recover=True))
    assert canonical == recovered


def test_recovered_wrong_algorithm_cannot_publish(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    asyncio.run(run(monkeypatch, "unchanged", recover=True))


async def run(monkeypatch, scenario, *, recover=False, lab=None):
    from learning_agent import visual_apps
    from test_visual_w14_product_recovery import recheck_candidate
    from learning_agent.visual_apps import Request, run_app
    from learning_agent.settings import ModelSettings

    code = DEQUE
    if scenario == "size":
        code = code.replace("s.size=s.items.length", "s.size=s.items.length\n  s.size=1;")
    elif scenario == "decoy":
        code = code.replace("if(!s.size)return", "// s.last_result=null;\n    if(!s.size)s.last_result=initial.last_result;\n    if(!s.size)return")
    elif scenario != "correct":
        code = code.replace("if(!s.size)return 'empty_removal_rejected'",
                            "if(!s.size){s.last_result=null;return 'empty_removal_rejected'}")
    page = source_page(code, dict(push_front="队首插入", push_rear="队尾插入",
                                  pop_front="队首删除", pop_rear="队尾删除"))
    phases, issues, corrections = [], [], []
    fields = dict(items=dict(kind="array", item_kind="string", meaning="从首到尾"),
                  size=dict(kind="number", meaning="长度"),
                  inputs=dict(kind="array", item_kind="string", meaning="输入历史"),
                  reason=dict(kind="string", meaning="拒绝原因"),
                  last_result=dict(kind="string", nullable=True, meaning="最近成功删除结果"),
                  index=dict(kind="number", meaning="步号"))
    saved = state("ABCX", ["push_front A", "push_rear X"])
    rejected = state("", ["pop_front"] * 3, "C", "empty_removal_rejected")

    def click(op):
        return dict(action="click", selector="#do_" + op)

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        calls = []

        async def complete(messages, **options):
            assert options["thinking"] is True and options["retries"] == 0
            data = json.loads(messages[1]["content"])
            if phase == "plan":
                slot = dict(workspace.slot(SCHEMA), form="双端队列", required_actions=["首尾插入与删除"],
                            acceptance=[dict(id="a", check=TITLE)])
                answer = dict(intent=dict(workspace.intent(), goal=TITLE, required=[TITLE], convention="左端为首"),
                              plan=dict(needed=True, dominance="ui", slots=[slot]))
            elif phase in ("compose", "repair"):
                assert "data-trace" in messages[0]["content"]
                if phase == "repair":
                    assert data["artifact"]["html"] == page
                    issues.append(data["issues"])
                if phase == "repair" and lab is not None:
                    # 定位实验不接收夹具预写的修复答案。
                    answer = None
                elif phase == "repair" and scenario == "patch":
                    answer = dict(changes=[dict(before="s.last_result=null;return", after="return")])
                else:
                    answer = dict(title="双端队列", html=page, snapshot_fields=fields)
                    if recover and phase == "compose":
                        answer["snapshot_fields"] = dict(fields, reason=dict(fields["reason"], text_data=True))
            elif phase == "tests":
                assert "html" not in data["artifact"]
                answer = dict(cases=[
                    dict(name="两端插入", steps=[fill("A"), click("push_front"), fill("X"), click("push_rear")],
                         expected=saved),
                    dict(name="空删", steps=[click("pop_front")] * 3, expected=rejected)])
            else:
                assert phase == "review"
                # 不匹配的原件必须在进入审查前转入修复。
                answer = dict(verdict="pass", checks=[dict(id="a", status="pass", reason="操作符合要求")])
            if lab is not None:
                response = lab.respond(phase, messages, answer)
            else:
                response = SimpleNamespace(content=json.dumps(answer), prompt_tokens=10, completion_tokens=5)
            calls.append(response)
            return response

        if lab is not None and phase == "repair":
            payload = dict(payload, context=dict(payload["context"], host_api=lab.host_api))
        request = Request.model_validate(payload)
        try:
            return await run_app(ModelSettings(api_key=SecretStr("offline")), phase, request,
                                 transport=SimpleNamespace(complete=complete))
        except visual_apps.InvalidVisualResponse as exc:
            if not recover or phase != "compose":
                raise
            # 只在替身传输边界模拟首次拒绝后的本地修正，后端走原发布流程。
            candidate = recheck_candidate(visual_apps, request, calls, exc)
            assert candidate["html"] == page and candidate["snapshot_fields"] == fields
            corrections.append(phase)
            return candidate

    async with workspace.environment(monkeypatch, route="c", model=post,
                                     generate=lab.generate if lab is not None else None) as env:
        log = _install_real_browser_bridge(monkeypatch)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, "deque", TITLE)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="buttons-reopen", source_kind="workspace",
                                         source_id="deque", instruction=TITLE)
        assert await workspace.store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        assert corrections == (["compose"] if recover else []), (result, phases)
        async with env.session() as db:
            stored_job = (await db.scalars(select(workspace.store.Job))).one()
            usage, pending = workspace.store.budget(stored_job)
            assert pending == 0 and usage["calls"] == len(phases)
            assert usage["tokens"] == (lab.tokens if lab is not None else 15 * len(phases))
        assert phases[:3] == ["plan", "compose", "tests"] and log["calls"], (result, phases)
        runs = [call for call in log["calls"] if not call["discover"]]
        if lab is not None:
            lab.check(result, phases, runs, usage)
            if result["status"] == "failed":
                async with env.session() as db:
                    for model in (workspace.App, workspace.Version):
                        assert not (await db.scalars(select(model))).all()
                return
        assert len(runs) == (2 if scenario in ("patch", "size") else 1), (result, phases)
        assert all(call["cases"] == runs[0]["cases"] and len(call["raw_observations"]) == 16
                   for call in runs)
        rows = runs[0]["raw_observations"]
        for width in (360, 390, 768, 960):
            group = [r for r in rows if r["width"] == width]
            assert [r["name"] for r in group[:2]] == ["两端插入", "空删"]
            assert [r["name"] for r in group[2:]] == ["重建沙箱并核对第3步", "第1步重建后继续（仅复核终态）"]
        if scenario != "correct":
            assert phases[3] == "repair" and len(issues) == 1, phases
            if scenario == "size":
                assert "size" in json.dumps(issues[0]["first_failure"]["mismatches"])
            else:
                assert "last_result" in json.dumps(issues[0]["first_failure"]["mismatches"])
            for r in rows:
                if scenario == "size":
                    if r["name"] == "两端插入":
                        assert not r["ok"] and any(m["key"] == "size" for m in r["mismatches"])
                elif r["name"] != "两端插入":
                    assert not r["ok"] and {m["key"] for m in r["mismatches"]} == {"last_result"}, r
                else:
                    assert r["ok"], r
        if scenario == "unchanged":
            assert result["status"] == "failed" and phases[-1] == "repair", (result, phases)
            async with env.session() as db:
                for model in (workspace.App, workspace.Version):
                    assert not (await db.scalars(select(model))).all()
            return
        assert phases == ["plan", "compose", "tests"] + (["repair"] if scenario != "correct" else []) + ["review"], (result, phases)
        assert result["status"] == "ready", result
        rows = runs[-1]["raw_observations"]
        assert all(r["ok"] and r["matched"] for r in rows)
        desktop, = [r for r in rows if r["width"] == 960 and r["name"] == "两端插入"]
        snapshot = json.loads(desktop["trace"][-1]["snapshot"])
        assert snapshot == saved
        base = f"/a/{result['slots'][0]['app_id']}/versions/1"

        async def save(rev, value):
            return await env.client.put(base+"/state", json=dict(schema=SCHEMA, revision=rev,
                                                                  last_seq=rev+1, snapshot=value))

        assert (await save(0, snapshot)).status_code == 200
        env.user["id"] = workspace.STUDENT_B
        assert (await env.client.get(base)).status_code == 404
        assert (await save(1, state("BC", []))).status_code == 404
        env.user["id"] = workspace.STUDENT_A
        detail = (await env.client.get(base)).json()
        assert detail["state"]["snapshot"] == saved and detail["state"]["revision"] == 1
        async with env.session() as db:
            version = (await db.scalars(select(workspace.Version))).one()
            assert version.digest == workspace.store.digest(version.artifact)
            artifact_digest = version.digest
        html = detail["artifact"]["html"]
        expected_page = page.replace("s.size=1;", "") if scenario == "size" else page.replace(
            "s.last_result=null;return", "return")
        assert html == pipeline.bundle_trace(expected_page)
        frames = await reopen(dict(html=html, snapshot=detail["state"]["snapshot"]),
                              [["", 2], ["back", 1], ["arg", "Y"], ["do_push_front", 2], ["do_pop_rear", 3]])
        branch = ["push_front A", "push_front Y"]
        expected = [saved, state("ABC", branch[:1]), state("YABC", branch),
                    state("YAB", branch + ["pop_rear Y"], "C")]
        assert [s for s, _ in frames] == [json.loads(view) for _, view in frames] == expected
        assert (await save(1, frames[-1][0])).status_code == 200
        final = (await env.client.get(base)).json()["state"]
        assert final["revision"] == 2 and final["snapshot"] == expected[-1]
        return dict(artifact_digest=artifact_digest, cases=runs[0]["cases"], frames=frames,
                    snapshot=final["snapshot"], phases=phases, tokens=usage["tokens"])
