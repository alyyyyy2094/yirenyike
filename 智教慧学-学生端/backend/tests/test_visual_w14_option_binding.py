"""开放控件的可辨识性：测试动作、控件发现与学生实际选项。"""
import asyncio
import json
import shutil
import subprocess
from copy import deepcopy

from app.services import visual_pipeline as pipeline
from app.services.visual_mismatch_audit import operation_path
from test_visual_w14_deque_open import PANEL, DEQUE, suites
from test_visual_w14_fixed_browser_e2e import FRONTEND, _install_real_browser_bridge


def fixture(variant):
    source = PANEL.replace("算法", DEQUE)
    # 保持选项顺序、初始值和标签不变。只有界面映射错误的页面将首尾删除接反。
    front, rear = ("R", "L") if variant in ("互换", "接反") else ("L", "R")
    if variant == "同名冲突":
        front = "队尾删除"
    source = source.replace('value="pop_front"', f'value="{front}"')
    source = source.replace('value="pop_rear"', f'value="{rear}"')
    if variant == "接反":
        front, rear = "L", "R"
    source = source.replace("const op=document.querySelector('#choice').value",
                            f"""const value=document.querySelector('#choice').value
  const op=value==='{front}'?'pop_front':value==='{rear}'?'pop_rear':value""")
    page = pipeline.bundle_trace(source)
    pipeline.check_html(page)
    return page


def probes():
    _, alternate = suites()
    original = alternate[-1]
    # 仅借用已冻结的动作路径，预期来自独立教学规格，不借用页面输出。
    assert operation_path(original)[2] == ("select", "#choice", "pop_rear")
    cases = []
    for name, value in [("记录值", "R"), ("可见名称", "队尾删除")]:
        case = deepcopy(original)
        case["name"] = name
        case["steps"] = case["steps"][:4]
        case["steps"][2]["value"] = value
        case["expected"] = case["steps"][-1]["expected"]
        assert case["expected"] == {"items": ["B"], "size": 1, "last_result": "C"}
        cases.append(case)
    return cases


def test_opaque_option_pair(monkeypatch):
    _install_real_browser_bridge(monkeypatch)
    cases = probes()
    observations = {}
    for variant, expected in [("原始", (True, True)), ("互换", (False, True)),
                              ("接反", (True, False)), ("同名冲突", (True, False))]:
        html = fixture(variant)
        observations[variant] = asyncio.run(pipeline.inspect_browser(html, None))
        rows = asyncio.run(pipeline.inspect_browser(html, cases))
        for case, passed in zip(cases, expected, strict=True):
            group = [r for r in rows if r["name"] == case["name"]]
            assert sorted(r["width"] for r in group) == [360, 390, 768, 960]
            for row in group:
                assert row["ok"] == passed and row["matched"] == passed, (variant, row["mismatches"])
                if not passed:
                    assert {m["key"] for m in row["mismatches"] if m["index"] == 4} >= {"items", "last_result"}
    assert all(row == observations["原始"] for row in observations.values())


# 仅对本文件的合成页使用独立浏览器，观察选择后学生看到的选项与首次删除结果。
DRIVER = """
import {chromium} from 'playwright'
import {sandbox,validSnapshot} from './src/features/visual-apps/runtime.ts'
import {selectUniqueLabel} from './tools/visual-option-binding.mjs'
import {randomUUID} from 'node:crypto'
let input=''
for await(const chunk of process.stdin)input+=chunk
const browser=await chromium.launch({channel:'chrome',chromiumSandbox:true})
try {
  const page=await browser.newPage({offline:true,serviceWorkers:'block'})
  page.setDefaultTimeout(3000)
  await page.route('**/*',route=>route.abort())
  await page.route('https://validator.invalid/',route=>route.fulfill({
    contentType:'text/html',body:'<iframe sandbox="allow-scripts"></iframe>'}))
  const results=[]
  const pages=JSON.parse(input)
  for(const width of [360,390,768,960])for(const html of pages){
    await page.setViewportSize({width,height:720})
    await page.goto('https://validator.invalid/')
    const channel=randomUUID()
    await page.evaluate(({channel,src})=>{
      const frame=document.querySelector('iframe')
      addEventListener('message',e=>{
        if(e.source===frame.contentWindow && e.data?.channel===channel && e.data.type==='stateChanged')
          window.current=e.data.payload
      })
      frame.srcdoc=src
    },{channel,src:sandbox(html,channel)})
    await page.waitForFunction(()=>window.current?.index===0)
    const frame=page.frameLocator('iframe')
    const bound=await selectUniqueLabel(frame.locator('#choice'),'队尾删除')
    if(bound){
      await frame.locator('#next').click()
      await page.waitForFunction(()=>window.current?.index===1)
    }
    const state=await page.evaluate(()=>window.current)
    if(!validSnapshot(state))throw Error('非法快照')
    results.push([bound,state.index,state.items,state.last_result])
  }
  console.log(JSON.stringify(results))
}finally{await browser.close()}
"""


def test_exact_option_binding():
    pages = [fixture(v) for v in ("原始", "互换", "接反", "同名冲突")]
    for replacement in ('<option value="R">另一动作', '<option value="L">队尾删除',
                        '<option value="R" disabled>队尾删除', '<option value="R" hidden>队尾删除',
                        '<option value="R">队尾删除</option><option value="Z">队尾删除'):
        pages.append(pages[0].replace('<option value="R">队尾删除', replacement))
    # 选择事件可能导致界面重绘。绑定失效时不得再提交。
    pages.append(pages[0].replace("function read()", """
document.querySelector('#choice').addEventListener('change',e=>{
  e.target.selectedOptions[0].label='含义已变化'
})
function read()"""))
    for page in pages:
        pipeline.check_html(page)
    proc = subprocess.run([shutil.which("node"), "--experimental-strip-types", "--input-type=module",
                           "-e", DRIVER], cwd=FRONTEND, input=json.dumps(pages).encode(),
                          capture_output=True, timeout=55)
    assert proc.returncode == 0, proc.stderr.decode("utf8", "replace")[:600]
    correct = [True, 1, ["B"], "C"]
    wrong = [True, 1, ["C"], "B"]
    unknown = [False, 0, ["B", "C"], None]
    assert json.loads(proc.stdout) == ([correct, correct, wrong, correct] + [unknown] * 6) * 4
