import { chromium } from 'playwright'
import { sandbox, validSnapshot } from '../src/features/visual-apps/runtime.ts'
import { randomUUID, createHash } from 'node:crypto'
import { isDeepStrictEqual } from 'node:util'

let input = ''
for await (const chunk of process.stdin) input += chunk
const {html, cases, discover} = JSON.parse(input)
const watchdog = setTimeout(() => process.exit(2), 75000)
const browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true, timeout: 8000 })
const results = []
let lastAction = null
try {
  const context = await browser.newContext({offline:true, serviceWorkers:'block', acceptDownloads:false})
  let unsafe = false
  await context.route('**/*', route => { unsafe=true; return route.abort() })
  for (const width of discover ? [960] : [960, 360, 390, 768]) {
    for (const test of cases) {
      const page = await context.newPage()
      page.setDefaultTimeout(2000)
      page.on('pageerror', () => { unsafe = true })
      await page.setViewportSize({width,height:720})
      const channel = randomUUID()
      await page.route('https://validator.invalid/', route => route.fulfill({contentType:'text/html',body:'<body style="margin:0"><iframe sandbox="allow-scripts" style="border:0;width:100%;height:710px"></iframe>'}))
      await page.goto('https://validator.invalid/')
      await page.evaluate(({channel,src}) => {
        const frame=document.querySelector('iframe')
        window.report={count:0}
        addEventListener('message', e=>{
          if(e.source!==frame.contentWindow || e.data?.channel!==channel)return
          if(++report.count>500 || e.data.type==='error') report.error=true
          if(e.data.type==='ready') report.ready=true
          if(e.data.type==='stateChanged'){
            try {
              const json=JSON.stringify(e.data.payload)
              if(json.length>16384) report.error=true
              else report.state=JSON.parse(json)
            } catch {report.error=true}
          }
        })
        frame.srcdoc=src
      },{channel,src:sandbox(html,channel)})
      await page.waitForFunction(()=>window.report.ready)
      let frame=page.frames()[1]
      if(discover){
        const controls=await frame.evaluate(()=>[...document.querySelectorAll(
          'button,input,textarea,select,[role=button]')].slice(0,48).map(el=>({
            tag:el.tagName, id:el.id.slice(0,64), disabled:!!el.disabled,
            label:(el.getAttribute('aria-label')||el.innerText||el.placeholder||'').slice(0,60),
            value:String(el.value??'').slice(0,50)
          })))
        const {state,error}=await page.evaluate(()=>window.report)
        results.push({controls,error,initial:validSnapshot(state)?state:null})
        await page.close()
        continue
      }
      const screenshot=async()=>{
        // 鼠标移出沙箱，避免悬停样式被当成实验结果变化。
        await page.mouse.move(width-1,719)
        return createHash('sha256').update(await page.screenshot()).digest('hex')
      }
      const before=await screenshot()
      const initialState=await page.evaluate(()=>window.report.state)
      let intermediate=null
      const mismatches=[]
      const trace=[]
      const sample=async(clickNumber)=>{
        const summary=await frame.evaluate(()=>({
          active:[...document.querySelectorAll('.active,[aria-current=true],.highlight')]
            .slice(0,24).map(n=>n.id||n.textContent.slice(0,40)),
          feedback:document.querySelector('[role=status],[aria-live],output')?.textContent.slice(0,100)
        }))
        // 离散操作保留中间快照，避免关键步骤只有终态而无法独立审核。
        if(clickNumber || index===0 || index>=test.steps.length-1 || initialState?.traversalKind==='tree-v1'){
          summary.visibleText=await frame.evaluate(()=>document.body.innerText.slice(0,600))
          summary.snapshot=await page.evaluate(()=>JSON.stringify(window.report.state)?.slice(0,600))
        }
        if(!summary.snapshot){
          summary.snapshot=await page.evaluate(()=>JSON.stringify(window.report.state)?.slice(0,600))
        }
        trace.push({index,clickNumber,...summary})
      }
      let index=0
      if(width===960 && test.steps.length)await sample()
      const compare=(expected,state)=>{
        for(const [key,value] of Object.entries(expected)){
          if(!isDeepStrictEqual(value,state?.[key]) && mismatches.length<4)
            mismatches.push({index,key,expected:JSON.stringify(value).slice(0,160),
              actual:JSON.stringify(state?.[key])?.slice(0,160)??'未上报该字段',
              keys:Object.keys(state??{}).slice(0,25)})
        }
      }
      for (const {action,selector,value,expected} of test.steps) {
        index++
        if (!/^[#.][a-zA-Z_][\w-]{0,79}$/.test(selector)) throw Error('selector')
        lastAction={width,step:index,action,selector}
        // 复位和撤销可能回到完全相同的首帧，保留末次操作前的实际变化证据。
        if(index>1 && index===test.steps.length && action==='click'){
          // 等待上一个控件发出的跨帧状态消息，移动视口也需等待。
          await page.waitForTimeout(60)
          const current=await page.evaluate(()=>window.report.state)
          if(validSnapshot(current) && !isDeepStrictEqual(initialState,current)){
            intermediate=await screenshot()
          }
        }
        const control=frame.locator(selector)
        if(action==='advance'){
          let clicks=0
          for(;clicks<40;clicks++){
            if(await control.isDisabled())break
            await control.click()
            await page.waitForTimeout(35)
            if(width===960 && trace.length<9)await sample(clicks+1)
            if(await page.evaluate(()=>window.report.state?.done===true)){
              clicks++
              break
            }
          }
          const done=await page.evaluate(()=>window.report.state?.done===true)
          trace.push({index,clicks,done})
          if(!clicks||(!done&&!await control.isDisabled()))mismatches.push({index,error:'未抵达终态'})
        }
        else if(action==='click') await control.click()
        else if(action==='fill') await control.fill(value)
        else if(action==='select') await control.selectOption(value)
        else throw Error('action')
        if(!expected && width===960 && (index===test.steps.length || action==='click' || action==='select' || trace.length<4)){
          await page.waitForTimeout(40)
          await sample()
        }
        if(expected){
          await page.waitForTimeout(40)
          compare(expected,await page.evaluate(()=>window.report.state))
          if(width===960 && trace.length<12)await sample()
          if(index===test.restoreAfter){
            await page.evaluate(({src,channel})=>{
              const snapshot=report.state
              const iframe=document.querySelector('iframe')
              report.ready=false
              report.state=null
              const restore=e=>{
                if(e.source!==iframe.contentWindow||e.data?.channel!==channel||e.data.type!=='ready')return
                removeEventListener('message',restore)
                iframe.contentWindow.postMessage({channel,type:'restore',payload:snapshot},'*')
              }
              addEventListener('message',restore)
              iframe.srcdoc=src
            },{channel,src:sandbox(html,channel)})
            await page.waitForFunction(()=>window.report.ready)
            frame=page.frames()[1]
            await page.waitForTimeout(80)
          }
        }
      }
      await page.waitForTimeout(120)
      const after=await screenshot()
      const {state,error}=await page.evaluate(()=>window.report)
      const layout=await frame.evaluate(()=>({
        overflow:document.documentElement.scrollWidth>innerWidth+2,
        text:document.body.innerText.slice(0,800),
        arrows:document.querySelectorAll('svg [marker-end],svg [marker-start]').length,
        labels:[...document.querySelectorAll('svg text')].slice(0,24).map(t=>t.textContent.slice(0,48)),
        obscured:[...document.querySelectorAll('button,input,select')].filter(el=>{
          const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2
          const style=getComputedStyle(el)
          if(el.disabled || style.visibility!=='visible' || style.pointerEvents==='none')return false
          if(!r.width || !r.height || y<=0 || y>=innerHeight || x<=0 || x>=innerWidth)return false
          const hit=document.elementFromPoint(x,y)
          return !el.contains(hit) && hit?.closest('label')?.control!==el
        }).slice(0,8).map(el=>el.id||el.tagName),
        shapes:document.querySelectorAll('svg path,svg line,canvas').length
      }))
      compare(test.expected,state)
      if(test.steps.length && !validSnapshot(state))mismatches.push({index,error:"快照缺失或不符合宿主协议"})
      const matched=!mismatches.length
      const ok=!unsafe&&!error&&!layout.overflow&&!layout.obscured.length&&!!(layout.text.trim()||layout.shapes)&&matched&&
        (!test.steps.length || ((before!==after || (intermediate!==null && intermediate!==before)) && Object.keys(test.expected).length>0))
      results.push({name:test.name,width,ok,layout,before,intermediate,after,matched,mismatches,trace})
      await page.close()
    }
  }
  process.stdout.write(JSON.stringify(results))
} catch (error) {
  process.stdout.write(JSON.stringify({failed:true,lastAction,reason:error.name}))
} finally {
  await browser.close()
  clearTimeout(watchdog)
}
