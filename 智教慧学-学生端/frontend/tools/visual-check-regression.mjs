import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const runner = fileURLToPath(new URL('./visual-isolation/run.mjs', import.meta.url))
const widths = [960, 360, 390, 768]

function runCases(html, cases) {
  const output = JSON.parse(execFileSync(process.execPath, [runner], {
    input: JSON.stringify({ html, cases }), windowsHide: true, timeout: 100000, encoding: 'utf8'
  }))
  assert.ok(Array.isArray(output), JSON.stringify(output))
  return output
}

function assertRows(rows, cases, check) {
  assert.equal(rows.length, widths.length * cases.length)
  rows.forEach((row, index) => {
    const width = widths[Math.floor(index / cases.length)]
    const testCase = cases[index % cases.length]
    assert.equal(row.name, testCase.name)
    assert.equal(row.width, width)
    assert.equal(typeof row.ok, 'boolean')
    check(row, width)
  })
}

test('保留最后一次操作前后的独立观测，终态仍按冻结预期判定', () => {
  const html = `<button id="next" class="active">0</button><script>
    let n=0
    const button=document.querySelector('#next')
    function render(){button.textContent=String(n);LearningUI.stateChanged({n,done:n===6})}
    button.addEventListener('click',()=>{n++;render()})
    render()
  </script>`
  const steps = Array.from({length:6},()=>({action:'click',selector:'#next'}))
  const cases = [6,7].map(n=>({name:String(n),steps,expected:{n}}))
  cases.push({name:'连续推进',steps:[{action:'advance',selector:'#next'}],expected:{n:6}})
  const rows = JSON.parse(execFileSync(process.execPath, [
    fileURLToPath(new URL('./visual-isolation/run.mjs',import.meta.url))
  ], {input:JSON.stringify({html,cases}),windowsHide:true,timeout:100000}))
  assert.deepEqual(rows.map(row=>row.width),[960,360,390,768].flatMap(w=>[w,w,w]))
  assert.deepEqual(rows.map(row=>row.ok),Array(4).fill([true,false,true]).flat())
  const frames=rows[2].trace.filter(entry=>entry.clickNumber)
  assert.deepEqual(frames.map(entry=>JSON.parse(entry.snapshot).n),[1,2,3,4,5,6])
  assert.deepEqual(rows[0].trace.map(entry=>JSON.parse(entry.snapshot).n),[0,1,2,3,4,5,6])
  for(const index of [0,5,6]){
    const entry=rows[0].trace.find(item=>item.index===index)
    assert.deepEqual(JSON.parse(entry.snapshot),{n:index,done:index===6})
    assert.equal(entry.visibleText,String(index))
    assert.deepEqual(entry.active,['next'])
  }
})

test('复位前确有可见状态改变才允许回到首帧', () => {
  const html = `<style>button{appearance:none;outline:none;border:none;background:#eee}</style><button id="go">推进</button><button id="reset">复位</button><output>0</output>
    <script>
      function render(n){
        document.querySelector('output').textContent=String(n)
        LearningUI.stateChanged({n})
      }
      document.querySelector('#go').addEventListener('click',()=>render(1))
      document.querySelector('#reset').addEventListener('click',()=>render(0))
      render(0)
    </script>`
  const cases = ['#go','#reset'].map(first=>({
    name:first,steps:[first,'#reset'].map(selector=>({action:'click',selector})),expected:{n:0}
  }))
  const rows = JSON.parse(execFileSync(process.execPath, [
    fileURLToPath(new URL('./visual-isolation/run.mjs',import.meta.url))
  ], {input:JSON.stringify({html,cases}),windowsHide:true,timeout:100000}))
  for(const row of rows){
    assert.equal(row.before,row.after)
    assert.equal(row.ok,row.name==='#go',JSON.stringify(row))
    assert.equal(row.intermediate!==null,row.name==='#go')
  }
})

test('窄屏部分遮挡按真实命中判定，宽屏不受影响', () => {
  const html = `<style>
    body{margin:0;padding:10px}
    .box{position:relative;width:140px}
    #b{width:120px;height:40px}
    #cover{position:absolute;left:70px;top:0;width:50px;height:40px;background:rgba(0,0,0,.01);display:none}
    @media(max-width:420px){#cover{display:block}}
  </style>
  <div class="box"><button id="b">0</button><div id="cover"></div></div>
  <script>
    let n=0
    const b=document.querySelector('#b')
    function render(){b.textContent=String(n);LearningUI.stateChanged({n})}
    b.addEventListener('click',()=>{n++;render()})
    render()
  </script>`
  const cases = [{ name: '窄屏遮挡', steps: [{ action: 'click', selector: '#b' }], expected: { n: 1 } }]
  const rows = runCases(html, cases)
  assertRows(rows, cases, (row, width) => {
    const narrow = width === 360 || width === 390
    assert.equal(row.ok, !narrow, JSON.stringify(row))
    assert.equal(row.layout.obscured.includes('b'), narrow)
    assert.equal(row.layout.overflow, false)
  })
})

test('透明遮挡按行失败且不阻断同批正常用例', () => {
  const html = `<style>
    body{margin:0;padding:10px}
    .box{position:relative;width:140px}
    #b{width:120px;height:40px}
    #cover{position:absolute;left:0;top:0;width:120px;height:40px;background:rgba(0,0,0,.01)}
  </style>
  <div class="box"><button id="b">0</button><div id="cover"></div></div>
  <button id="dismiss">关闭遮挡</button><button id="ok">0</button>
  <script>
    const state={n:0,box:0,ok:0}
    const b=document.querySelector('#b'),ok=document.querySelector('#ok'),cover=document.querySelector('#cover')
    function render(){
      b.textContent=String(state.box);ok.textContent=String(state.ok)
      LearningUI.stateChanged({...state})
    }
    b.addEventListener('click',()=>{state.box++;state.n++;render()})
    ok.addEventListener('click',()=>{state.ok++;state.n++;render()})
    document.querySelector('#dismiss').addEventListener('click',()=>{cover.style.display='none';state.n++;render()})
    render()
  </script>`
  const cases = [
    { name: '透明遮挡', steps: [{ action: 'click', selector: '#b' }], expected: { n: 1, box: 1 } },
    { name: '关闭遮挡后正常', steps: [{ action: 'click', selector: '#dismiss' }, { action: 'click', selector: '#ok' }],
      expected: { n: 2, ok: 1 } },
  ]
  const rows = runCases(html, cases)
  assertRows(rows, cases, (row) => {
    if (row.name === '透明遮挡') {
      assert.equal(row.ok, false, JSON.stringify(row))
      assert.equal(row.layout.obscured.includes('b'), true)
    } else {
      assert.equal(row.ok, true, JSON.stringify(row))
      assert.deepEqual(row.layout.obscured, [])
    }
  })
})

test('禁用、aria 禁用和 inert 控件不误报遮挡', () => {
  const html = `<style>
    body{margin:0;padding:10px}
    .box{position:relative;width:140px}
    #aria{width:120px;height:40px}
    #cover{position:absolute;left:0;top:0;width:120px;height:40px;background:rgba(0,0,0,.01)}
  </style>
  <div inert><button id="dead">禁用</button></div>
  <div class="box"><button id="aria" aria-disabled="true">禁用</button><div id="cover"></div></div>
  <button id="ok">0</button>
  <script>
    let n=0
    const ok=document.querySelector('#ok')
    function render(){ok.textContent=String(n);LearningUI.stateChanged({n})}
    ok.addEventListener('click',()=>{n++;render()})
    render()
  </script>`
  const cases = [{ name: '禁用控件', steps: [{ action: 'click', selector: '#ok' }], expected: { n: 1 } }]
  const rows = runCases(html, cases)
  assertRows(rows, cases, row => {
    assert.equal(row.ok, true, JSON.stringify(row))
    assert.deepEqual(row.layout.obscured, [])
    assert.equal(row.layout.overflow, false)
  })
})

test('横向内容裁切被拒绝，正常内部滚动通过', () => {
  const clipHtml = `<style>.box{width:120px;overflow:hidden;white-space:nowrap;border:1px solid}</style>
    <div id="clip" class="box">很长的内容会被裁切但检查应该发现横向裁切问题</div>
    <button id="ok">0</button><script>
      let n=0
      const ok=document.querySelector('#ok')
      function render(){ok.textContent=String(n);LearningUI.stateChanged({n})}
      ok.addEventListener('click',()=>{n++;render()})
      render()
    </script>`
  const clipCases = [{ name: '横向裁切', steps: [{ action: 'click', selector: '#ok' }], expected: { n: 1 } }]
  const clipRows = runCases(clipHtml, clipCases)
  assertRows(clipRows, clipCases, row => {
    assert.equal(row.ok, false, JSON.stringify(row))
    assert.equal(row.layout.overflow, true)
    assert.equal(row.layout.clipped.includes('clip'), true)
  })

  const scrollHtml = `<style>
    .vbox{width:200px;height:80px;overflow:auto;border:1px solid}
    .vpad{height:140px}
    .hbox{width:160px;height:60px;overflow-x:auto;white-space:nowrap;border:1px solid}
    .hinner{width:500px}
  </style>
  <div class="vbox"><div class="vpad">纵向内容</div><button id="scrollV">0</button></div>
  <div class="hbox"><div class="hinner">横向内容</div></div>
  <button id="ok">0</button><script>
    let n=0
    const scrollV=document.querySelector('#scrollV'),ok=document.querySelector('#ok')
    function render(){scrollV.textContent=String(n);ok.textContent=String(n);LearningUI.stateChanged({n})}
    scrollV.addEventListener('click',()=>{n++;render()})
    ok.addEventListener('click',()=>{n++;render()})
    render()
  </script>`
  const scrollCases = [
    { name: '垂直滚动可达', steps: [{ action: 'click', selector: '#scrollV' }], expected: { n: 1 } },
    { name: '横向内部滚动', steps: [{ action: 'click', selector: '#ok' }], expected: { n: 1 } },
  ]
  const scrollRows = runCases(scrollHtml, scrollCases)
  assertRows(scrollRows, scrollCases, row => {
    assert.equal(row.ok, true, JSON.stringify(row))
    assert.equal(row.layout.overflow, false)
    assert.deepEqual(row.layout.obscured, [])
  })
})

test('焦点与滚动造成的截图差异不算交互成功，隐藏 DOM 更新不算可见反馈', () => {
  const html = `<style>
    body{margin:0;padding:10px}
    button{appearance:none;border:0;padding:8px;background:#eee}
    button:focus{outline:none}
    #focus:focus{outline:3px solid red}
  </style>
  <button id="focus">不动</button><button id="real">0</button>
  <button id="hidden">固定</button><span id="secret" style="display:none">0</span>
  <div style="height:900px"></div><button id="far">不动</button>
  <script>
    let n=0
    const secret=document.querySelector('#secret'),real=document.querySelector('#real')
    function render(){secret.textContent=String(n);LearningUI.stateChanged({n})}
    document.querySelector('#hidden').addEventListener('click',()=>{n++;render()})
    real.addEventListener('click',()=>{n++;real.textContent=String(n);render()})
    render()
  </script>`
  const cases = [
    { name: '焦点样式', steps: [{ action: 'click', selector: '#focus' }], expected: { n: 0 } },
    { name: '真实点击', steps: [{ action: 'click', selector: '#real' }], expected: { n: 1 } },
    { name: '隐藏DOM', steps: [{ action: 'click', selector: '#hidden' }], expected: { n: 1 } },
    { name: '滚动差异', steps: [{ action: 'click', selector: '#far' }], expected: { n: 0 } },
  ]
  const rows = runCases(html, cases)
  assertRows(rows, cases, row => {
    const expectOk = row.name === '真实点击'
    assert.equal(row.ok, expectOk, JSON.stringify(row))
    if (row.name === '焦点样式' || row.name === '滚动差异') {
      assert.equal(row.domChanged, false)
      assert.equal(row.stateChanged, false)
    }
    if (row.name === '隐藏DOM') {
      assert.equal(row.domChanged, true)
      assert.equal(row.stateChanged, true)
    }
  })
})

test('复位重建后继续执行并保持逐步断言', () => {
  const html = `<button id="inc">0</button><script>
    let n=0
    const b=document.querySelector('#inc')
    function render(){b.textContent=String(n);LearningUI.stateChanged({n})}
    b.addEventListener('click',()=>{n++;render()})
    LearningUI.on('restore',snapshot=>{n=snapshot.n;render()})
    render()
  </script>`
  const cases = [{
    name: '恢复后继续',
    steps: [
      { action: 'click', selector: '#inc', expected: { n: 1 } },
      { action: 'click', selector: '#inc', expected: { n: 2 } },
    ],
    expected: { n: 2 },
    restoreAfter: 1,
  }]
  const rows = runCases(html, cases)
  assertRows(rows, cases, row => {
    assert.equal(row.ok, true, JSON.stringify(row))
    assert.deepEqual(row.mismatches, [])
  })
})
