"""合成工作台任务与隔离浏览器。固定模型通信，宿主单独保留未公开轨迹。"""
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy import select

import test_visual_w14_entry_restore_isolation as workspace
from test_visual_w14_fixed_reopen import reopen

import test_visual_w14_blind_repair as dx
from app.services import visual_pipeline as pipeline
from test_visual_w14_entry_restore_isolation import intent, slot
from test_visual_w14_product_recovery import agent
from test_visual_w14_tree_loop import cases as extra_cases

TASK = "初始树 A 左 B 右 C，B 左 D。支持插入孩子和删除叶子，展示三序。" + dx.TREE_TASK


def public_cases():
    case = dx.tree.teaching_cases()[0]
    steps = [{k: v for k, v in step.items() if k != "expected"} for step in case["steps"]]
    return [dict(name="删叶", steps=steps[:2], expected=case["steps"][1]["expected"]),
            dict(name="重插", steps=steps, expected=case["expected"])]


@pytest.mark.parametrize("mode", ["corrected", "unknown", "still_wrong", "correct", "audited"])
def test_pipeline(monkeypatch, agent, mode):
    page, public, hidden = dx.scenario("树")
    historical = mode in ("unknown", "audited")
    if historical:
        path = Path(__file__).resolve().parents[2] / "tmp/w14-dy-92f3159c-run01/1/candidate.json"
        if not path.exists():
            pytest.skip("缺少历史原件，不计入 DY 复验")
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == "c96e4a4c2956f3f347fe2dd4439cdf13f0a96c768ddd6c49b8bd8015b5af9843"
        page["html"] = json.loads(raw)["html"]
        evidence = path.with_name("check.json").read_bytes()
        assert hashlib.sha256(evidence).hexdigest() == "b696619375d151bed9132bdd64fd9f711391de5785405c7e4f4e76ffd88af9f9"
        reviewed = json.loads(evidence)["details"]
    elif mode == "correct":
        page["html"] = page["html"].replace(dx.STALE, dx.ACCURATE)
    snapshots = []
    errors = []
    generate = pipeline.generate
    isolated = pipeline.isolated_report
    phases, grades, calls = [], [], []
    inspect = pipeline.inspect_browser
    private = public + hidden
    names = {c["name"] for c in private}

    async def browser(html, cases):
        if cases is None:
            return await inspect(html, None)
        assert names.isdisjoint(c["name"] for c in cases)
        rows = await inspect(html, cases + private)
        held = [r for r in rows if r["name"] in names]
        assert all(r["ok"] and r["matched"] and not r["mismatches"] for r in held)
        # 手列三序独立于制品和判据，保留公开恢复轨迹的真实浏览器快照。
        first = [r for r in held if r["name"] == public[0]["name"]]
        assert {r["width"] for r in first} == {360, 390, 768, 960}
        for row in first:
            text = row["layout"]["text"]
            assert "前序 ABCD" in text and "中序 BACD" in text and "后序 BDCA" in text
        if historical:
            # 第 126 节已按题意逐项复核。只对原件和相同可见证据回放人工结论。
            assert html == pipeline.bundle_trace(page["html"])
            assert len(held) == len(reviewed) == 12
            assert {(r["name"], r["width"], r["layout"]["text"]) for r in held} == {
                (r["name"], r["width"], r["text"]) for r in reviewed}
            assert not any(r["layout"].get("clipped") for r in held)
        desktop, = [r for r in first if r["width"] == 960]
        snapshots.append(json.loads(desktop["trace"][-1]["snapshot"]))
        grades.append(dx.verdicts("树", held, private))
        return [r for r in rows if r["name"] not in names]

    def no_leak(data):
        text = json.dumps(data, ensure_ascii=False)
        assert all(name not in text for name in names)
        assert "B right C" not in text
        compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        assert '["D","C","B","A"]' not in compact and "DCBA" not in text

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        no_leak(payload)

        async def complete(messages, **options):
            assert options["thinking"] and not options["retries"]
            calls.append(phase)
            data = json.loads(messages[1]["content"])
            no_leak(data)
            if phase == "plan":
                planned = dict(slot("lesson.tree.v1"), form="可编辑二叉树", required_actions=["插入和删除"],
                               acceptance=[dict(id="a", check=TASK)])
                result = dict(intent=dict(intent(), goal=TASK, required=[TASK], convention="节点字母唯一"),
                              plan=dict(needed=True, dominance="ui", slots=[planned]))
            elif phase == "compose":
                result = page
            elif phase == "tests":
                tests = public_cases()
                if phases.count("tests") > 1:
                    extra = extra_cases()[1]
                    for step in extra["steps"]:
                        step.pop("expected", None)
                    tests = [extra]
                result = dict(cases=tests)
                agent.Suite.model_validate(result)
            elif phase == "review":
                # 固定审查替身仅使用宿主归纳的结论。原始轨迹和答案不作为模型输入。
                marks = grades[-1]
                public_marks = marks[::3]
                if mode == "audited":
                    assert marks.count("待复核") == 8 and marks.count("一致") == 4
                    status, reason = "pass", "已复核同一原件，重插与拒绝后的提示均与实际三序一致"
                elif all(x == "一致" for x in marks):
                    status, reason = "pass", "三序及最近删除提示相符"
                elif public_marks == ["矛盾"] * 4:
                    status, reason = "fail", "删除 D 并在 C 右侧重插后，三序已含 D，提示仍称移出"
                else:
                    status, reason = "unknown", "提示含义缺少可核实证据"
                result = dict(verdict=status, checks=[dict(id="a", status=status, reason=reason)])
            else:
                assert phase == "repair" and mode in ("corrected", "still_wrong")
                assert data["artifact"]["html"] == page["html"] and "重插" in str(data["issues"])
                replacement = dx.ACCURATE if mode == "corrected" else "('已移出三序')"
                result = dx.patch(dx.STALE, replacement)
            return SimpleNamespace(content=json.dumps(result), prompt_tokens=100, completion_tokens=50)

        return await agent.run_app(agent.ModelSettings(api_key=SecretStr("offline")), phase,
                                   agent.Request.model_validate(payload), transport=SimpleNamespace(complete=complete))

    async def strict(payload, progress=None):
        try:
            return await generate(payload, progress, strict_experiment=True)
        except Exception as exc:
            errors.append((type(exc).__name__, str(exc)[:120], type(exc.__cause__).__name__))
            raise

    async def exercise():
        async with workspace.environment(monkeypatch, route="c", model=post, browser=browser, generate=strict) as env:
            monkeypatch.setattr(pipeline, "isolated_report", isolated)
            async with env.session() as db:
                await workspace.seed_workspace(db, workspace.STUDENT_A, "tree", TASK)
                await db.commit()
            job = await workspace.submit_job(env.client, request_id="tree-ea", source_kind="workspace",
                                             source_id="tree", instruction=TASK)
            assert await workspace.store.run_one()
            result = (await env.client.get(f"/a/jobs/{job}")).json()
            assert phases == calls and phases[:4] == ["plan", "compose", "tests", "review"], (phases, errors)
            async with env.session() as db:
                stored = (await db.scalars(select(workspace.store.Job))).one()
                usage, pending = workspace.store.budget(stored)
                assert pending == 0 and usage["calls"] == len(phases) and usage["tokens"] == 150 * len(phases), (errors, phases, usage)
                if mode in ("unknown", "still_wrong"):
                    assert result["status"] == "failed", (phases, errors)
                    for model in (workspace.App, workspace.Version):
                        assert not (await db.scalars(select(model))).all()
                    if mode == "unknown":
                        assert phases[4:] == ["tests", "review"] and errors[0][0] == "EvidenceIncomplete", (phases, errors)
                    else:
                        assert phases[4:] == ["repair", "review"] and errors[0][0] == "BudgetExceeded", (phases, errors)
                    return
            assert result["status"] == "ready", (phases, errors)
            assert phases[4:] == (["repair", "review"] if mode == "corrected" else [])
            if mode != "audited":
                assert grades[-1] == ["一致"] * 12
            base = f"/a/{result['slots'][0]['app_id']}/versions/1"
            save = dict(schema="lesson.tree.v1", revision=0, last_seq=1, snapshot=snapshots[-1])
            saved = await env.client.put(base + "/state", json=save)
            assert saved.status_code == 200, saved.text[:200]
            env.user["id"] = workspace.STUDENT_B
            assert (await env.client.get(base)).status_code == 404
            assert (await env.client.put(base + "/state", json=save)).status_code == 404
            env.user["id"] = workspace.STUDENT_A
            detail = (await env.client.get(base)).json()
            assert detail["state"]["snapshot"] == snapshots[-1]
            html = detail["artifact"]["html"]
            assert html == pipeline.bundle_trace(page["html"].replace(dx.STALE, dx.ACCURATE)
                                                  if mode == "corrected" else page["html"])
            frames = await reopen(dict(html=html, snapshot=snapshots[-1]), [["", 2], ["back", 1], ["reset", 0]])
            assert [s["preorder"] for s, _ in frames] == [list("ABCD"), list("ABC"), list("ABDC")]
            assert ("已重新插入" if historical else "当前在树中") in frames[0][1]
            assert "已移出三序" in frames[1][1] and "暂无删除" in frames[2][1]

    asyncio.run(exercise())
