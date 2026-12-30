"""历史回执回放，真实队列、无网浏览器与内存库。规划和审查使用替身。"""
import asyncio
import hashlib
import json
import os

import pytest

import test_visual_w14_entry_restore_isolation as workspace
from test_visual_browser_feedback import FakeModel, base_handler, slot_def
from test_visual_w14_cross_mutation import ROOT, compare, pipeline


@pytest.mark.skipif(os.getenv("W14_WORKSPACE_SHELL") != "1", reason="需本机回执与隔离浏览器")
@pytest.mark.parametrize("interrupt", [False, True], ids=["normal", "reclaimed"])
@pytest.mark.parametrize("delivery", ["canvas", "steps"])
def test_workspace_shell(monkeypatch, interrupt, delivery):
    asyncio.run(replay(monkeypatch, interrupt, delivery))


async def replay(mp, interrupt, delivery):
    raw = (ROOT / "tree/reply.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "174496efeaaad8373bfb8ae57f23b9a48fc58f23e64fc1d47223e7c8679cc1ce"
    fragment = json.loads(json.loads(raw)["answer"])["html"]
    task = json.loads((ROOT / "plan.json").read_bytes())["tasks"]["tree"][0]
    steps = []
    for value in "5284":
        steps.extend([dict(action="fill", selector="#arg", value=value), dict(action="click", selector="#next")])
    steps[3]["expected"] = {"index": 2, "root": dict(v=5, l=dict(v=2, l=None, r=None), r=None)}
    root = dict(v=5, l=dict(v=2, l=None, r=dict(v=4, l=None, r=None)), r=dict(v=8, l=None, r=None))
    cases = [dict(name="插入", steps=steps, expected={"index": 4, "root": root})]
    handler, repairs = base_handler(slot_def("s1", delivery=delivery, state_schema="lesson.tree.v1", risk="low"), cases, product_title="树实验")
    snapshots = []

    def respond(phase, payload):
        result = handler(phase, payload)
        if phase == "plan":
            # 模拟已结算的规划；缺少计数时重领必须被阻断。
            result["usage"] = {"prompt_tokens": 8, "completion_tokens": 3}
        if phase == "compose":
            assert payload["context"]["experiment_control_protocol"] == "playTrace"
            result["html"] = fragment
            result["snapshot_fields"] = {
                "root": dict(kind="object", nullable=True, meaning="树根及子树"),
                "paths": dict(kind="array", item_kind="string", meaning="比较路径"),
                "inputs": dict(kind="array", item_kind="string", meaning="提交历史"),
                "index": dict(kind="number", meaning="操作步数"),
            }
        if phase == "review":
            runs = payload["observations"]["runs"]
            expected = {"插入": "5248", "重建沙箱并核对第4步": "52", "重建沙箱后从第4步继续": "5248"}
            assert len(runs) == 12
            assert {(r["name"], r["width"]) for r in runs} == {
                (name, width) for name in expected for width in (360, 390, 768, 960)
            }
            for row in runs:
                layout = row.get("layout") or runs[row["same_layout_as_run_index"]]["layout"]
                truth = expected[row["name"]]
                assert compare(truth, truth, layout["text"]) == (True, True)
                if row["width"] != 960 or truth == "52":
                    continue
                trace = row.get("trace") or runs[row["same_trace_as_run_index"]]["trace"]
                snapshots.append(json.loads(trace[-1]["snapshot"]))
        return result

    isolated = pipeline.isolated_report
    async with workspace.environment(mp, route="c") as env:
        mp.setattr(pipeline, "isolated_report", isolated)
        model = FakeModel(respond).install(mp)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, "t-shell", task)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="shell-replay-01", source_kind="workspace",
                                         source_id="t-shell", instruction=task)
        if interrupt:
            reached = asyncio.Event()
            generate = pipeline.generate

            async def pause(payload, progress):
                async def stage(name):
                    await progress(name)
                    if name == "validating":
                        reached.set()
                        await asyncio.Event().wait()
                return await generate(payload, stage)

            with mp.context() as worker_patch:
                worker_patch.setattr(pipeline, "generate", pause)
                worker = asyncio.create_task(workspace.store.run_one())
                try:
                    await asyncio.wait_for(reached.wait(), 5)
                finally:
                    worker.cancel()
                    await asyncio.gather(worker, return_exceptions=True)
            assert [c["phase"] for c in model.calls] == ["plan", "compose"]
            async with env.session() as db:
                row = await db.get(workspace.Job, job)
                usage, pending = workspace.store.budget(row)
                assert not pending and not usage.get("unknown_calls")
                assert any("candidate" in e.get("resume_plan", {}) for e in row.events)
                row.lease = 0
                await db.commit()
        assert await workspace.store.run_one()
        assert [c["phase"] for c in model.calls] == ["plan", "compose", "tests", "review"]
        summary = (await env.client.get("/a/jobs/" + job)).json()
        assert summary["status"] == "ready", (summary, [c["phase"] for c in model.calls])
        assert not repairs and len(snapshots) == 2
        snapshot = snapshots[0]
        assert snapshot["root"] == root
        assert snapshot["inputs"] == list("5284") and all(s == snapshot for s in snapshots)
        path = "/a/" + summary["slots"][0]["app_id"] + "/versions/1"
        saved = await env.client.put(path + "/state", json={"schema": "lesson.tree.v1", "revision": 0,
                                                           "last_seq": 1, "snapshot": snapshot})
        assert saved.status_code == 200
        detail = (await env.client.get(path)).json()
        assert detail["state"]["snapshot"] == snapshot
        assert detail["artifact"]["html"] == pipeline.workspace_trace(fragment, True)


def playback_page(mode):
    inputs = "const fixedInputs=['A','B','C']" if mode == "fixedInputs" else "function read(s){return 'ABC'[s.result.length]}"
    return f"""@playTrace:{mode}
@controls
<div id="view"></div><script>
const initial={{result:'',done:false}}
{inputs}
function applyInput(s,x){{return {{result:s.result+x,done:s.result.length===2}}}}
function render(s){{document.getElementById('view').textContent='序列：'+s.result}}
</script>"""


@pytest.mark.parametrize("mode", ["fixedInputs", "batch"])
def test_playback_controls_explicit_only(mode):
    source = playback_page(mode)
    page = pipeline.workspace_trace(source, True)
    pipeline.check_html(page)
    assert pipeline.workspace_trace(page, True) == page
    assert pipeline.workspace_trace(source, False) == source
    for name in ("next", "back", "runAll", "reset"):
        assert page.count(f'id="{name}"') == 1
    custom = source.replace("@controls", '<button id="next">自定</button>')
    assert "播放控制" not in pipeline.workspace_trace(custom, True)
    for invalid in (source.replace(mode, "read"), source.replace('id="view"', 'ID="ne&#120;t"')):
        with pytest.raises(pipeline.FragmentRejected):
            pipeline.workspace_trace(invalid, True)


@pytest.mark.skipif(os.getenv("W14_WORKSPACE_SHELL") != "1", reason="需隔离浏览器")
@pytest.mark.parametrize("mode", ["fixedInputs", "batch"])
def test_playback_restore_and_finish(mode):
    page = pipeline.workspace_trace(playback_page(mode), True)
    def click(name, value):
        return dict(action="click", selector="#" + name,
                    expected=dict(index=len(value), result=value, done=len(value) == 3))
    steps = [click("next", "A"), click("next", "AB"), click("back", "A"),
             click("runAll", "ABC"), click("reset", "")]
    cases = [dict(name="恢复后回退完成复位", steps=steps, restoreAfter=2, expected=steps[-1]["expected"])]
    rows = asyncio.run(pipeline.inspect_browser(page, cases))
    assert {r["width"] for r in rows} == {360, 390, 768, 960}
    for row in rows:
        assert row["ok"] and row["matched"], row.get("mismatches")
        assert not row["layout"]["overflow"]
