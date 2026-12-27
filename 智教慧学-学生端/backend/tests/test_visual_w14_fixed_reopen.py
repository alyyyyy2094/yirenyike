"""开放工作台固定序列：从版本接口读回原件和断点，在新浏览器中直接恢复。"""
import asyncio
import json
import shutil
import subprocess
from types import SimpleNamespace

from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
import test_visual_w14_entry_restore_isolation as workspace
from test_visual_w14_fixed_browser_e2e import FRONTEND, _install_real_browser_bridge

TITLE = "依次插入 5、2、4，演示直接插入排序，支持回退、完成和复位"
SCHEMA = "lesson.insertion.v1"
PAGE = """@playTrace:fixedInputs
<h2>直接插入排序</h2>
<button id="next">插入</button><button id="back">回退</button>
<button id="runAll">完成</button><button id="reset">复位</button>
<pre id="view"></pre><script>
const initial={items:[]}, fixedInputs=['5','2','4']
function applyInput(s,input){
  const v=Number(input)
  let j=s.items.length
  while(j>0 && s.items[j-1]>v)j--
  s.items.splice(j,0,v)
  return s
}
function render(s){
  document.querySelector('#view').textContent=s.index+' 步：'+s.items.join(' ')
}
</script>"""


def state(i):
    values = [5, 2, 4][:i]
    return dict(items=sorted(values), inputs=list(map(str, values)), index=i, done=i == 3)


# 使用前端沙箱与消息协议，首个断点来自存档，不通过补点按钮重建。
REOPEN = """
import {chromium} from 'playwright'
import {sandbox,validSnapshot} from './src/features/visual-apps/runtime.ts'
import {randomUUID} from 'node:crypto'
let input=''
for await(const part of process.stdin)input+=part
const {html,snapshot,actions}=JSON.parse(input)
const browser=await chromium.launch({channel:'chrome',chromiumSandbox:true})
try {
  const page=await browser.newPage({offline:true,serviceWorkers:'block'})
  page.setDefaultTimeout(3000)
  await page.route('**/*',r=>r.abort())
  await page.route('https://validator.invalid/',r=>r.fulfill({
    contentType:'text/html',body:'<iframe sandbox="allow-scripts"></iframe>'}))
  await page.goto('https://validator.invalid/')
  const channel=randomUUID()
  await page.evaluate(({channel,src,snapshot})=>{
    const frame=document.querySelector('iframe')
    window.states=[]
    addEventListener('message',e=>{
      if(e.source!==frame.contentWindow||e.data?.channel!==channel)return
      if(e.data.type==='ready'){
        // 顺序发送两份坏断点和真实存档，以最后一次成功上报为同步点。
        for(const payload of [{...snapshot,items:[5,2]},
                              {...snapshot,inputs:['9','2'],items:[2,9]},snapshot]){
          frame.contentWindow.postMessage({channel,type:'restore',payload},'*')
        }
      }
      if(e.data.type==='stateChanged')states.push(e.data.payload)
    })
    frame.srcdoc=src
  },{channel,src:sandbox(html,channel),snapshot})
  const frames=[]
  for(const [button,index] of actions){
    if(button==='arg'){
      await page.frameLocator('iframe').locator('#arg').fill(index)
      continue
    }
    if(button)await page.frameLocator('iframe').locator('#'+button).click()
    await page.waitForFunction(i=>window.states.at(-1)?.index===i,index)
    const s=await page.evaluate(()=>window.states.at(-1))
    if(!button && await page.evaluate(()=>window.states.length)!==2)throw Error('错误断点被接受')
    if(!validSnapshot(s))throw Error('非法快照')
    frames.push([s,await page.frameLocator('iframe').locator('#view').innerText()])
  }
  console.log(JSON.stringify(frames))
}finally{await browser.close()}
"""


def test_saved_fixed_sequence(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    asyncio.run(run_saved(monkeypatch))


async def run_saved(monkeypatch):
    from learning_agent.visual_apps import Request, run_app
    from learning_agent.settings import ModelSettings

    phases = []
    fields = dict(items=dict(kind="array", item_kind="number", meaning="有序区"),
                  inputs=dict(kind="array", item_kind="string", meaning="插入历史"),
                  done=dict(kind="boolean", meaning="完成"), index=dict(kind="number", meaning="步号"))

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)

        async def complete(messages, **options):
            data = json.loads(messages[1]["content"])
            if phase == "plan":
                slot = dict(workspace.slot(SCHEMA), form="插入排序", required_actions=["插入、回退与复位"],
                            acceptance=[dict(id="a", check=TITLE)])
                answer = dict(intent=dict(workspace.intent(), goal=TITLE, required=[TITLE], convention="升序"),
                              plan=dict(needed=True, dominance="ui", slots=[slot]))
            elif phase == "compose":
                assert "@playTrace:fixedInputs" in messages[0]["content"]
                answer = dict(title="插入排序", html=PAGE, snapshot_fields=fields)
            elif phase == "tests":
                assert "html" not in data["artifact"]
                answer = dict(cases=[dict(name=f"插入{i}次", steps=[dict(action="click", selector="#next")]*i,
                                          expected=state(i)) for i in (2, 3)])
            else:
                assert phase == "review"
                runs = data["observations"]["runs"]
                assert runs and all(r["ok"] and r["matched"] for r in runs)
                answer = dict(verdict="pass", checks=[dict(id="a", status="pass", reason="有序区符合预期")])
            return SimpleNamespace(content=json.dumps(answer), prompt_tokens=10, completion_tokens=5)

        return await run_app(ModelSettings(api_key=SecretStr("offline")), phase, Request.model_validate(payload),
                             transport=SimpleNamespace(complete=complete))

    async with workspace.environment(monkeypatch, route="c", model=post) as env:
        log = _install_real_browser_bridge(monkeypatch)
        async with env.session() as db:
            await workspace.seed_workspace(db, workspace.STUDENT_A, "fixed", TITLE)
            await db.commit()
        job = await workspace.submit_job(env.client, request_id="fixed-reopen", source_kind="workspace",
                                         source_id="fixed", instruction=TITLE)
        assert await workspace.store.run_one()
        result = (await env.client.get(f"/a/jobs/{job}")).json()
        assert result["status"] == "ready", (result, phases)
        assert phases == ["plan", "compose", "tests", "review"]
        rows = log["calls"][-1]["raw_observations"]
        assert all(r["ok"] and r["matched"] for r in rows)
        assert sorted(r["width"] for r in rows if r["name"] == "插入2次") == [360, 390, 768, 960]
        desktop, = [r for r in rows if r["width"] == 960 and r["name"] == "插入2次"]
        snapshot = json.loads(desktop["trace"][-1]["snapshot"])
        assert snapshot == state(2)
        base = f"/a/{result['slots'][0]['app_id']}/versions/1"
        saved = await env.client.put(base+"/state", json=dict(schema=SCHEMA, revision=0, last_seq=1, snapshot=snapshot))
        assert saved.status_code == 200, saved.text
        env.user["id"] = workspace.STUDENT_B
        assert (await env.client.get(base)).status_code == 404
        other = dict(schema=SCHEMA, revision=1, last_seq=2, snapshot=state(0))
        assert (await env.client.put(base+"/state", json=other)).status_code == 404
        env.user["id"] = workspace.STUDENT_A
        detail = (await env.client.get(base)).json()
        assert detail["state"]["snapshot"] == snapshot and detail["state"]["revision"] == 1
        html = detail["artifact"]["html"]
        assert html == pipeline.bundle_trace(PAGE)
        data = dict(html=html, snapshot=detail["state"]["snapshot"])
        frames = await reopen(data, [['', 2], ['back', 1], ['runAll', 3], ['reset', 0]])
        assert frames == [[state(i), f"{i} 步：" + " ".join(map(str, state(i)["items"]))]
                          for i in (2, 1, 3, 0)]


async def reopen(data, actions):
    data = dict(data, actions=actions)
    proc = await asyncio.to_thread(subprocess.run, [shutil.which("node"), "--experimental-strip-types",
                                   "--input-type=module", "-e", REOPEN], cwd=FRONTEND,
                                   input=json.dumps(data).encode(), capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stderr.decode("utf8", "replace")[:700]
    return json.loads(proc.stdout)
