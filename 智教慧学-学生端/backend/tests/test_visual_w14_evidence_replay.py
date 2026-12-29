"""仅显式回放本地固定制品，合成账号和内存库，不调用模型。"""

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pytest
import test_visual_w14_entry_restore_isolation as w
from app.services import visual_pipeline as p
from test_visual_w14_fixed_reopen import reopen
from tools.visual_w14_evidence_check import (
    Observation,
    assess_batch,
    checked_reference,
    collect,
    compose_read,
)

ROOT = Path(__file__).resolve().parents[2] / "tmp/w14-iterate-10b"
FILES = (
    "reference_check.json",
    "refrepair/live/result.json",
    "page/live/result.json",
    "cases.json",
    "mapping.json",
    "readout/live/frozen.json",
    "readout/live/result.json",
    "page/live/frozen.json",
)
DIGEST = "0b6e8081e10597467d10dbeaa6a4010c74cf6a0f86cda633bd8a6f8c9034a989"
TASK = "我在学最小栈，做个中文手机实验台。初始空，逐条输入 P n 压入整数（-9到9）、O 弹出、M 查询最小值。展示从底到顶的全部元素、当前最小值和本步解释，特别让我看懂重复最小值弹出一次后为什么仍然保留。空栈弹出、空栈查询、非法命令要说明原因且不改变栈。可以回退和复位。"


@pytest.mark.skipif(
    os.getenv("W14_EVIDENCE_REPLAY") != "1", reason="需要本地证据和无网浏览器"
)
def test_workspace_replay(monkeypatch):
    raw = {key: (ROOT / key).read_bytes() for key in FILES}
    assert (
        hashlib.sha256(
            b"".join(hashlib.sha256(blob).digest() for blob in raw.values())
        ).hexdigest()
        == DIGEST
    )
    asyncio.run(exercise(monkeypatch, {k: json.loads(v) for k, v in raw.items()}))


async def exercise(monkeypatch, files):
    def result(key):
        return json.loads(files[key + "/live/result.json"]["answer"])

    iso = p.isolated_report
    snap = None

    async def generate(payload, progress=None):
        nonlocal snap
        assert payload["instruction"] == TASK
        await progress("composing")

        async def replay(messages):
            # 连同宿主约定与原始指令逐字核对，禁止借用其他请求的回执。
            assert messages == files["page/live/frozen.json"]["body"]["messages"]
            return files["page/live/result.json"]["answer"]

        h, adapted = await compose_read(payload["instruction"], replay)
        assert adapted
        await progress("validating")
        tests = files["reference_check.json"]
        out = await checked_reference(
            result("refrepair")["program"], tests["inputs"], tests["expected"]
        )
        cs = files["cases.json"]
        points = {}
        for c in cs:
            i, n = map(int, c["name"].split("-"))
            ops = tests["inputs"][i][:n]
            assert [v["value"] for v in c["steps"] if v["action"] == "fill"] == ops
            points[c["name"]] = (ops, out[i][n - 1])
        rows = []
        for i in range(0, len(cs), 4):
            rows += await p.inspect_browser(h, cs[i : i + 4])
        obs = collect(rows, points)
        pages = {z.name: z for z in obs if z.width == 360}
        assert all(z.text == pages[z.name].text for z in obs)
        keys = files["mapping.json"]
        inputs = json.loads(
            files["readout/live/frozen.json"]["body"]["messages"][0]["content"].split(
                "。样本："
            )[1]
        )
        byid = {}
        for i, k in enumerate(keys):
            src = pages[k.removesuffix("-copy")]
            byid[str(i)] = (
                src
                if k in pages
                else Observation(
                    k, 360, inputs[str(i)]["text"], src.expected, src.operations
                )
            )
        report = assess_batch(byid, inputs, files["readout/live/result.json"]["answer"])
        actual = {keys[int(i)]: v for i, v in report.items()}
        assert {k for k, v in actual.items() if v == "consistent"} == set(pages)
        assert (
            actual["0-4-copy"] == "teaching_review"
            and actual["6-7-copy"] == actual["4-4-copy"] == "value_review"
        )
        snap = json.loads(
            next(t["snapshot"] for t in rows[0]["trace"] if t["index"] == 6)
        )
        assert snap["stack"] == [3, 1, 1]
        a = {
            "title": "最小栈",
            "slot_id": "s1",
            "state_schema": "minstack.lab.v1",
            "runtime_version": "2",
            "html": h,
            "plan_hash": p.digest(TASK),
        }
        return [
            {
                "title": a["title"],
                "slot_id": "s1",
                "status": "ready",
                "artifact": a,
                "verification": {
                    "experimental": True,
                    "replay": True,
                    "results": actual,
                },
            }
        ]

    async with w.environment(monkeypatch, route="c", generate=generate) as env:
        monkeypatch.setattr(p, "isolated_report", iso)
        async with env.session() as db:
            await w.seed_workspace(db, w.STUDENT_A, "minstack", TASK)
            await db.commit()
        job = await w.submit_job(
            env.client,
            request_id="minstack-live",
            source_kind="workspace",
            source_id="minstack",
            instruction=TASK,
        )
        assert await w.store.run_one()
        state = (await env.client.get(f"/a/jobs/{job}")).json()
        assert state["status"] == "ready", state
        base = f"/a/{state['slots'][0]['app_id']}/versions/1"
        body = {
            "schema": "minstack.lab.v1",
            "revision": 0,
            "last_seq": 1,
            "snapshot": snap,
        }
        assert (await env.client.put(base + "/state", json=body)).status_code == 200
        assert (await env.client.put(base + "/state", json=body)).status_code == 409
        env.user["id"] = w.STUDENT_B
        assert (await env.client.get(base)).status_code == 404
        assert (await env.client.put(base + "/state", json=body)).status_code == 404
        env.user["id"] = w.STUDENT_A
        readback = (await env.client.get(base)).json()
        assert readback["state"]["snapshot"] == snap
        frames = await reopen(
            {
                "html": readback["artifact"]["html"],
                "snapshot": readback["state"]["snapshot"],
            },
            [["", 3], ["arg", "O"], ["next", 4], ["back", 3], ["reset", 0]],
        )
        assert (
            frames[0][0] == frames[2][0] == snap
            and frames[1][0]["stack"] == [3, 1]
            and frames[1][0]["mins"][-1] == 1
            and frames[3][0]["stack"] == []
        )

        assert "还有相同的 1" in frames[1][1]
