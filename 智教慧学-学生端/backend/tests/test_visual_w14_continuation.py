"""W14-BF：只读冻结路径，派生同一断点的重载与继续两项证据。"""
import asyncio
import hashlib
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_oracle import freeze_cases, same_value


def checkpoints(case, initial, position):
    """只消费已核验、全点击、逐步有预期的路径。无法证明时不产生用例。"""
    steps = case["steps"]
    if (case.get("restoreAfter") is not None or type(position) is not int or not 0 < position < len(steps)
            or not isinstance(initial, dict) or not case.get("expected")
            or not all(step["action"] == "click" and isinstance(step.get("expected"), dict)
                       and step["expected"] for step in steps)):
        return []
    target = steps[position - 1]["expected"]
    if not any(key in initial and not same_value(initial[key], value) for key, value in target.items()):
        return []
    prefix = deepcopy(case)
    prefix.update(name=f"重载第{position}步", steps=prefix["steps"][:position],
                  expected=deepcopy(target), restoreAfter=position)
    resume = dict(deepcopy(case), name=f"重载第{position}步后继续", restoreAfter=position)
    return freeze_cases([], [prefix, resume]).cases


def test_frozen_checkpoint():
    case = dict(name="前进", steps=[dict(action="click", selector="#next", expected={"n": i})
                                   for i in (1, 2, 3)], expected={"n": 3})
    before = deepcopy(case)
    prefix, resume = checkpoints(case, {"n": 0}, 2)
    assert prefix["expected"] == {"n": 2} and prefix["steps"] == case["steps"][:2]
    assert resume["expected"] == {"n": 3} and resume["steps"] == case["steps"]
    assert prefix["restoreAfter"] == resume["restoreAfter"] == 2
    assert checkpoints(dict(case, restoreAfter=None), {"n": 0}, 2) == [prefix, resume]
    assert not checkpoints(resume, {"n": 0}, 2)
    assert not checkpoints(case, {"n": 2}, 2)
    for pos in (0, True, 3, 4):
        assert not checkpoints(case, {"n": 0}, pos)
    prefix["steps"][0]["expected"]["n"] = 99
    assert case == before and resume["steps"] == before["steps"]
    case["steps"][0]["action"] = "fill"
    assert not checkpoints(case, {"n": 0}, 2)
    del before["steps"][1]["expected"]
    assert not checkpoints(before, {"n": 0}, 2)


def adapt_frozen_page(source):
    """仅适用于已核对摘要的 BE 副本。保留算法、渲染和按钮，运行时接管历史。"""
    assert hashlib.sha256(source.encode()).hexdigest() == (
        "c2ba01bf1bfb47520122dfb201a5aa03f64d04abe713af7197e07d13015c7002")
    prefix, marker, _ = source.partition("let state=clone(initial);")
    assert marker and prefix.count("const read=()=>'';") == 1
    prefix = prefix.replace("const read=()=>'';", """let cursor=0;
const read=()=>{
 const op=OPS[cursor];
 return op.type==='add'?`add(${op.pos},${op.delta})`:`query(${op.l},${op.r})`;
};""")
    # 运行时只绑定前进、后退、复位。额外按钮委托现有前进事件，限制点击次数。
    return prefix + """const paint=snap=>{cursor=snap.index;render(snap);};
document.getElementById('runAll').onclick=()=>{
 const next=document.getElementById('next');
 for(let i=0;i<OPS.length&&!next.disabled;i++)next.click();
};
</script><script>playTrace({initial,read,applyInput},paint)</script>"""


@pytest.mark.skipif(os.getenv("W14_BF_REPLAY") != "1", reason="须显式选择本地 BE 证据与隔离镜像")
def test_local_frozen_replay():
    root = Path(__file__).resolve().parents[2] / "tmp"
    folder = root / "w14-be-3ec3429d-run01"
    image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}",
                                     "gui-visual-check:v2"], text=True).strip()
    assert image == "sha256:967c01f5eb77d99912ce52e50a96f3ae4813b227b07e72d7e2a502c7a97d099f"
    raw = (folder / "cases.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "7167d2027702a4f2cdde315b753c16e7126750ec8d5bc2ae755642b981e0f363"
    cases = json.loads(raw)
    source = json.loads((folder / "product.json").read_bytes())["html"]
    adapted = adapt_frozen_page(source)
    html = pipeline.bundle_trace(adapted)
    assert html != adapted and pipeline.bundle_trace(html) == html
    assert not pipeline.restoration_probe(cases[:3], {"index": 0}, [], [])
    extra = [item for pos in (1, 2, 3) for item in checkpoints(cases[0], {"index": 0}, pos)]
    assert len(extra) == 6
    # 浏览器夹具使用 null，正式冻结用例以省略该字段表示不重建。
    base = deepcopy(cases[0])
    del base["restoreAfter"]
    derived = pipeline.workspace_restore_cases([base], {"index": 0})
    assert len(derived) == 2
    for probe, expected in zip(freeze_cases([], derived).cases, extra[2:4]):
        assert dict(probe, name=expected["name"]) == expected
    from tempfile import mkdtemp
    out = Path(mkdtemp(prefix="w14-bf-", dir=root))
    print(out)

    def save(name, data):
        with (out / (name + ".json")).open("x", encoding="utf8") as stream:
            json.dump(data, stream, ensure_ascii=False)

    save("adapted", dict(fragment=adapted, model_generated=False))
    save("extra", extra)
    for name, page, suite in (("original-extra", source, extra), ("runtime-base", html, cases),
                              ("runtime-extra", html, extra)):
        pipeline.check_html(page)
        rows = asyncio.run(pipeline.inspect_browser(page, suite))
        save(name, dict(digest=hashlib.sha256(page.encode()).hexdigest(), rows=rows))
        print(name, sum(row["ok"] for row in rows), len(rows))
        assert len(rows) == len(suite) * 4
        if name == "original-extra":
            assert all(not row["matched"] and not row["ok"] and row["mismatches"] for row in rows)
        else:
            assert all(row["matched"] and row["ok"] for row in rows)
            for row in rows:
                if row["width"] == 960:
                    assert row["trace"]
                    for frame in row["trace"]:
                        state = json.loads(frame["snapshot"])
                        assert state["inputs"] == ["add(1,3)", "add(4,5)", "add(2,2)", "query(1,4)"][:state["index"]]


@pytest.mark.parametrize("route", ["a", "c"])
@pytest.mark.parametrize("repaired", [False, True])
@pytest.mark.parametrize("mixed", [False, True])
def test_restore_failure_blocks_publication(monkeypatch, route, repaired, mixed):
    import test_visual_w14_entry_restore_isolation as workspace
    from sqlalchemy import select

    async def run():
        calls, suites, issues = [], [], []
        base = workspace.cases_basic()[0]
        if mixed:
            base["steps"][:0] = [dict(action="fill", selector="#item", value="A"),
                                 dict(action="select", selector="#side", value="left")]
        checkpoint = len(base["steps"])
        source = [base, dict(base, name="再入队", steps=base["steps"] + [base["steps"][-1]],
                             expected={"items": ["A", "A"], "size": 2})]
        handler = workspace.model_handler(calls, cases=lambda: source)

        async def model(self, path, payload, **kwargs):
            if path.endswith("/repair"):
                issues.append(payload["issues"])
                return workspace.product(payload, f"<div>修改版{len(issues)}</div>", workspace.fields_basic())
            return await handler(self, path, payload, **kwargs)

        async def browser(html, cases):
            rows = await workspace.browser_ok()(html, cases)
            if cases is None:
                return rows
            suites.append(deepcopy(cases))
            for row in rows:
                if row["name"] == f"重建沙箱后从第{checkpoint}步继续" and not (issues and repaired):
                    row.update(ok=False, matched=False,
                               mismatches=[dict(index=checkpoint + 1, key="size", expected="2", actual="1")])
            return rows

        async with workspace.environment(monkeypatch, route=route, model=model, browser=browser) as env:
            async with env.session() as db:
                await workspace.seed_workspace(db, workspace.STUDENT_A, "resume", workspace.INSTRUCTION)
                await db.commit()
            job = await workspace.submit_job(env.client, request_id="restore-check", source_kind="workspace",
                                             source_id="resume")
            assert await workspace.store.run_one()
            result = (await env.client.get(f"/a/jobs/{job}")).json()
            assert issues and all(item["first_failure"]["restore_after"] == checkpoint for item in issues)
            assert len(suites[0]) == 4 and all(suite == suites[0] for suite in suites)
            assert len(issues) == (1 if repaired else 2)
            assert len([call for call in calls if call["phase"] == "review"]) == int(repaired)
            assert result["status"] == ("ready" if repaired else "failed")
            async with env.session() as db:
                assert len((await db.scalars(select(workspace.Version))).all()) == int(repaired)

    asyncio.run(run())
