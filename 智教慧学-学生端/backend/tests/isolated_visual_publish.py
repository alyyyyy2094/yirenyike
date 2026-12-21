"""显式运行的 Docker 联调。模拟模型和身份，真实执行生成流水线、历史复验和版本发布。"""
import asyncio
import json

from test_visual_regression_publish import environment, make_verification, run_job, submit
from app.services import visual_pipeline as pipeline
from app.services.visual_regression_gate import PRIVATE_KEY


HTML = """<button id="add">入队</button><button id="take">出队</button><output></output>
<script>
let queue=[], next=1, removed=null;
function draw(){
  document.querySelector("output").textContent="队列 "+JSON.stringify(queue)+" 取出 "+removed;
  LearningUI.stateChanged({queue,next,removed})
}
document.querySelector("#add").addEventListener("click",()=>{queue.push(next++);draw()})
document.querySelector("#take").addEventListener("click",()=>{removed=queue.shift()??null;draw()})
LearningUI.on("restore",s=>{queue=s.queue;next=s.next;removed=s.removed;draw()})
draw()
</script>"""


def test_isolated_history_publish(monkeypatch):
    asyncio.run(_exercise(monkeypatch))


async def _exercise(monkeypatch):
    mode = "first"
    observed = []
    browser = pipeline.inspect_browser

    async def inspect(html, cases):
        rows = await browser(html, cases)
        if cases:
            observed.append(rows)
        return rows

    async def model(self, path, payload, **kwargs):
        phase = path.split("/")[-1]
        if phase == "plan":
            meta = make_verification([], goal="队列", convention="先进先出")
            return dict(intent=meta["intent"], plan=dict(slots=[dict(meta["slot"], risk="low")]))
        if phase == "compose":
            html = HTML.replace("入队", "加入队尾") if mode != "first" else HTML
            if mode == "broken":
                html = html.replace("queue.shift()", "queue.pop()")
            return dict(slot_id="s1", title="队列", state_schema="custom", runtime_version="2",
                        plan_hash=payload["plan_hash"], html=html)
        if phase == "tests":
            actions = ["add", "add", "take"] if mode == "first" else ["add"]
            expected = dict(queue=[2], removed=1) if mode == "first" else dict(queue=[1])
            return dict(cases=[dict(name="队列操作", expected=expected,
                                    steps=[dict(action="click", selector="#"+a) for a in actions])])
        assert phase == "review", phase
        return dict(verdict="pass", checks=[dict(id="a", status="pass", reason="合成评审")])

    monkeypatch.setattr(pipeline.PlanningClient, "_post", model)
    async with environment(monkeypatch, pipeline.generate, inspect) as (client, _, user):
        async def publish(request_id, **options):
            response = await submit(client, request_id=request_id, **options)
            assert response.status_code == 202, response.text
            return await run_job(client, response.json()["job_id"])

        first = await publish("new")
        assert first["status"] == "ready", first
        aid = first["slots"][0]["app_id"]
        app = "/a/" + aid
        url = app + "/versions/"
        snapshot = json.loads(observed[0][0]["trace"][-1]["snapshot"])
        assert snapshot == dict(queue=[2], removed=1, next=3)
        saved = await client.put(url+"1/state", json=dict(schema="custom", revision=0, last_seq=1,
                                                          snapshot=snapshot))
        assert saved.json()["revision"] == 1
        stale = await submit(client, request_id="stale", app_id=aid, mode="edit",
                             base_version=1, state_revision=0)
        assert stale.status_code == 409
        mode = "edit"
        edit = await publish("edit", app_id=aid, mode="edit", base_version=1, state_revision=1)
        assert edit["status"] == "ready", edit
        second = (await client.get(url+"2")).json()
        assert "加入队尾" in second["artifact"]["html"]
        assert PRIVATE_KEY not in second["verification"]
        assert (await client.get(url+"1")).json()["state"]["snapshot"] == snapshot
        mode = "broken"
        rejected = await publish("broken", app_id=aid, mode="edit", base_version=2, state_revision=0)
        assert rejected["status"] == "failed" and rejected["code"] == "regression_failed", rejected
        assert (await client.get(url+"2")).json()["head_version"] == 2
        assert (await client.get(url+"3")).status_code == 404
        assert (await client.get(url+"2")).json()["artifact"] == second["artifact"]
        assert [len(batch) for batch in observed] == [4, 4, 4, 4, 8]
        assert all(row["ok"] for batch in observed[:-1] for row in batch)
        # 两例同名，按每个宽度内的冻结顺序核对，不能把四次失败都算在同一屏。
        for index, width in enumerate((960, 360, 390, 768)):
            old, new = observed[-1][2*index:2*index+2]
            assert old["width"] == new["width"] == width
            assert not old["matched"] and not old["ok"]
            assert new["matched"] and new["ok"]
        restored = await client.post(app+"/restore", json=dict(
            request_id="restore", target_version=1, expected_head=2))
        assert restored.json()["version"] == 3 and restored.json()["state"]["snapshot"] == snapshot
        user["id"] = 2
        assert (await client.get(url+"3")).status_code == 404
