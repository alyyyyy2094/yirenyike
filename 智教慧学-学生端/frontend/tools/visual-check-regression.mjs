import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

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
