import { chromium } from 'playwright'
import { sandbox, validSnapshot, messageBudget } from '../src/features/visual-apps/runtime.ts'
import { SAMPLE_RATIOS, evaluateControl, evaluateInteraction, evaluateLayout } from './visual-check-layout.mjs'
import { randomUUID, createHash } from 'node:crypto'
import { isDeepStrictEqual } from 'node:util'

// 隔离镜像可能未打包诊断模块；缺失时保持原有输出，不阻断检查、不伪造诊断。
const actionDiagnostics = await import('./visual-action-diagnostics.mjs').catch(() => null)

let input = ''
for await (const chunk of process.stdin) input += chunk
const {html, cases, discover} = JSON.parse(input)
const watchdog = setTimeout(() => process.exit(2), 75000)
const browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true, timeout: 8000 })
const results = []
let lastAction = null
let lastDiagnostic = null
try {
  const context = await browser.newContext({offline:true, serviceWorkers:'block', acceptDownloads:false})
  let unsafe = false
  await context.route('**/*', route => { unsafe=true; return route.abort() })
  for (const width of discover ? [960] : [960, 360, 390, 768]) {
    for (const test of cases) {
      lastDiagnostic=null
      const page = await context.newPage()
      page.setDefaultTimeout(2000)
      page.on('pageerror', () => { unsafe = true })
      await page.setViewportSize({width,height:720})
      const channel = randomUUID()
      await page.route('https://validator.invalid/', route => route.fulfill({contentType:'text/html',body:'<body style="margin:0"><iframe sandbox="allow-scripts" style="border:0;width:100%;height:710px"></iframe>'}))
      await page.goto('https://validator.invalid/')
      // 仅注入本地可信的纯函数，跨窗口载荷在 JSON 转换之前校验。
      await page.addScriptTag({content: `${validSnapshot}\n${messageBudget}`})
      await page.evaluate(({channel,src}) => {
        const allowMessage=messageBudget()
        const frame=document.querySelector('iframe')
        window.report={count:0}
        addEventListener('message', e=>{
          if(e.source!==frame.contentWindow || e.data?.channel!==channel)return
          if(++report.count>500 || !allowMessage(performance.now()) || e.data.type==='error') report.error=true
          if(e.data.type==='ready') report.ready=true
          if(e.data.type==='stateChanged'){
            try {
              if(!validSnapshot(e.data.payload)) report.error=true
              else report.state=e.data.payload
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
        const row={controls,error,initial:validSnapshot(state)?state:null}
        if(error&&actionDiagnostics){
          row.diagnostic=actionDiagnostics.classifyBrowserFailure({stage:'discover',script_error:true})
          lastDiagnostic=row.diagnostic
        }
        results.push(row)
        await page.close()
        continue
      }
      const screenshot=async()=>{
        // 鼠标移出沙箱，避免悬停样式被当成实验结果变化。
        await page.mouse.move(width-1,719)
        return createHash('sha256').update(await page.screenshot()).digest('hex')
      }
      const readDom=async()=>frame.evaluate(()=>{
        const parts=[document.body?document.body.innerHTML:'']
        for(const el of document.querySelectorAll('input,textarea,select'))
          parts.push(el.tagName,el.type||'',String(el.value??''),el.checked?'1':'0')
        const source=parts.join('\u0001')
        let hash=2166136261
        for(let i=0;i<source.length;i++){hash^=source.charCodeAt(i);hash=Math.imul(hash,16777619)}
        return (hash>>>0).toString(16).padStart(8,'0')
      })
      function measurePage({selector,ratios}){
        const style=(el)=>getComputedStyle(el)
        const sameTarget=(el,hit)=>!!hit&&(hit===el||el.contains(hit)||hit.closest?.('label')?.control===el)
        const rawControls=selector?[document.querySelector(selector)].filter(Boolean):
          [...document.querySelectorAll('button,input,select,textarea,[role=button]')].slice(0,200)
        const controls=rawControls.map(el=>{
          const rect=el.getBoundingClientRect()
          const computed=style(el)
          const box={left:rect.left,top:rect.top,width:rect.width,height:rect.height}
          let left=Math.max(rect.left,0),top=Math.max(rect.top,0)
          let right=Math.min(rect.right,innerWidth),bottom=Math.min(rect.bottom,innerHeight)
          for(let parent=el.parentElement;parent;parent=parent.parentElement){
            const parentStyle=style(parent)
            if(parentStyle.overflowX==='visible'&&parentStyle.overflowY==='visible')continue
            const pr=parent.getBoundingClientRect()
            const pl=pr.left+parent.clientLeft,pt=pr.top+parent.clientTop
            const pright=pl+parent.clientWidth,pbottom=pt+parent.clientHeight
            if(parentStyle.overflowX!=='visible'){left=Math.max(left,pl);right=Math.min(right,pright)}
            if(parentStyle.overflowY!=='visible'){top=Math.max(top,pt);bottom=Math.min(bottom,pbottom)}
          }
          const visibleBox={left,top,width:Math.max(0,right-left),height:Math.max(0,bottom-top)}
          const samples=[]
          for(const [rx,ry] of ratios){
            if(visibleBox.width<=0||visibleBox.height<=0)break
            const x=visibleBox.left+visibleBox.width*rx
            const y=visibleBox.top+visibleBox.height*ry
            if(x<=0||x>=innerWidth||y<=0||y>=innerHeight)continue
            const key=`${Math.round(x*100)},${Math.round(y*100)}`
            if(samples.some(sample=>sample.key===key))continue
            const hit=document.elementFromPoint(x,y)
            samples.push({key,x:Math.round(x*100)/100,y:Math.round(y*100)/100,hit:sameTarget(el,hit)?'self':hit?'foreign':'none'})
          }
          const cx=rect.left+rect.width/2,cy=rect.top+rect.height/2
          const inside=cx>0&&cx<innerWidth&&cy>0&&cy<innerHeight
          const centerHit=inside?document.elementFromPoint(cx,cy):null
          return {
            id:(el.id||'').slice(0,64),tag:el.tagName,rect:box,visibleBox,
            visible:computed.display!=='none'&&computed.visibility==='visible',
            pointerEvents:computed.pointerEvents,
            disabled:!!el.disabled||(typeof el.matches==='function'&&el.matches(':disabled')),
            ariaDisabled:el.getAttribute('aria-disabled')==='true',
            inert:!!el.closest('[inert]'),
            samples:samples.map(({x,y,hit})=>({x,y,hit})),
            center:{inside,x:Math.round(cx*100)/100,y:Math.round(cy*100)/100,
              hit:inside&&sameTarget(el,centerHit)?'self':centerHit?'foreign':'none'}
          }
        })
        if(selector)return {viewport:{width:innerWidth,height:innerHeight},rootScrollWidth:document.documentElement.scrollWidth,controls,clipCandidates:[]}
        const clipCandidates=[]
        const candidates=document.body?[document.body,...document.body.querySelectorAll('*')].slice(0,600):[]
        for(const el of candidates){
          if(!(el instanceof HTMLElement))continue
          if(['INPUT','TEXTAREA','SELECT','OPTION','SVG','CANVAS','SCRIPT','STYLE'].includes(el.tagName))continue
          const computed=style(el)
          if(computed.display==='none'||computed.visibility!=='visible')continue
          const overflowX=computed.overflowX
          if(overflowX!=='hidden'&&overflowX!=='clip')continue
          if(!(el.clientWidth>0))continue
          if(!(el.scrollWidth>el.clientWidth+2))continue
          clipCandidates.push({id:(el.id||'').slice(0,64),tag:el.tagName,scrollWidth:el.scrollWidth,
            clientWidth:el.clientWidth,overflowX,visible:true})
        }
        return {
          viewport:{width:innerWidth,height:innerHeight},
          rootScrollWidth:document.documentElement.scrollWidth,
          controls,clipCandidates,
          overflow:document.documentElement.scrollWidth>innerWidth+2,
          text:document.body.innerText.slice(0,800),
          arrows:document.querySelectorAll('svg [marker-end],svg [marker-start]').length,
          labels:[...document.querySelectorAll('svg text')].slice(0,24).map(t=>t.textContent.slice(0,48)),
          shapes:document.querySelectorAll('svg path,svg line,canvas').length
        }
      }
      const measureLayout=async()=>{
        const raw=await frame.evaluate(measurePage,{selector:null,ratios:SAMPLE_RATIOS})
        const verdict=evaluateLayout(raw)
        return {
          overflow:verdict.overflow,
          text:raw.text,
          arrows:raw.arrows,
          labels:raw.labels,
          obscured:verdict.obscured,
          clipped:verdict.clipped,
          shapes:raw.shapes
        }
      }
      const measureTarget=async(selector)=>{
        const raw=await frame.evaluate(measurePage,{selector,ratios:SAMPLE_RATIOS})
        const control=raw.controls[0]
        const verdict=evaluateControl(control)
        return {...verdict,
          present:!!control,
          disabled:control?control.disabled===true:false,
          ariaDisabled:control?control.ariaDisabled===true:false,
          inert:control?control.inert===true:false,
          visible:control?control.visible!==false:false,
          pointerEvents:control?control.pointerEvents:null}
      }
      const before=await screenshot()
      const initialState=await page.evaluate(()=>window.report.state)
      const initialDom=await readDom()
      let previousDom=initialDom, previousState=initialState
      let domChanged=false, stateChanged=false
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
      const caseDiagnostics=[]
      const recordFailure=(input={})=>{
        if(!actionDiagnostics)return
        const diagnostic=actionDiagnostics.classifyBrowserFailure({
          step_index:index,...input,
          first_divergence:input.first_divergence ?? caseDiagnostics.length===0
        })
        lastDiagnostic=diagnostic
        if(caseDiagnostics.some(item=>item.code===diagnostic.code&&item.step_index===diagnostic.step_index&&item.stage===diagnostic.stage))return
        if(caseDiagnostics.length<4)caseDiagnostics.push(diagnostic)
      }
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
        if (!/^[#.][a-zA-Z_][\w-]{0,79}$/.test(selector)){
          recordFailure({action,stage:'action',selector_invalid:true})
          throw Error('selector')
        }
        lastAction={width,step:index,action,selector}
        // 复位和撤销可能回到完全相同的首帧，保留末次操作前的实际变化证据。
        if(index>1 && index===test.steps.length && action==='click'){
          // 等待上一个控件发出的跨帧状态消息，移动视口也需等待。
          await page.waitForTimeout(60)
          const current=await page.evaluate(()=>window.report.state)
          const currentDom=await readDom()
          if((validSnapshot(current) && !isDeepStrictEqual(initialState,current)) || currentDom!==initialDom){
            intermediate=await screenshot()
          }
        }
        const control=frame.locator(selector)
        let stopped=false
        if(action==='advance'){
          let clicks=0
          for(;clicks<40;clicks++){
            lastAction={width,step:index,action,selector,clickNumber:clicks+1}
            try{await control.scrollIntoViewIfNeeded()}catch(error){stopped=true;mismatches.push({index,error:'控件不可用'});recordFailure({action,stage:'action',raw_error:error});break}
            const target=await measureTarget(selector)
            if(!target.found||!target.actionable){recordFailure({action,stage:'action',control:target});break}
            if(target.blocked){mismatches.push({index,error:'控件被遮挡'});recordFailure({action,stage:'action',control:target});stopped=true;break}
            try{await control.click()}catch(error){mismatches.push({index,error:'操作未完成'});recordFailure({action,stage:'action',control:target,raw_error:error});stopped=true;break}
            await page.waitForTimeout(35)
            if(width===960 && trace.length<9)await sample(clicks+1)
            if(await page.evaluate(()=>window.report.state?.done===true)){
              clicks++
              break
            }
          }
          const done=await page.evaluate(()=>window.report.state?.done===true)
          trace.push({index,clicks,done})
          let disabled=false
          if(!done){try{disabled=await control.isDisabled()}catch{disabled=true}}
          if(!stopped && (!clicks || (!done && !disabled))){
            mismatches.push({index,error:'未抵达终态'})
            recordFailure({action,stage:'action',done:false})
          }
        }
        else {
          let target=null
          try{await control.scrollIntoViewIfNeeded()}catch(error){stopped=true;mismatches.push({index,error:'控件不可用'});recordFailure({action,stage:'action',raw_error:error})}
          if(!stopped){
            target=await measureTarget(selector)
            if(!target.found||!target.actionable){stopped=true;mismatches.push({index,error:'控件不可用'});recordFailure({action,stage:'action',control:target})}
            else if(target.blocked){stopped=true;mismatches.push({index,error:'控件被遮挡'});recordFailure({action,stage:'action',control:target})}
          }
          if(!stopped){
            try{
              if(action==='click')await control.click()
              else if(action==='fill')await control.fill(value)
              else if(action==='select')await control.selectOption(value)
              else throw Error('action')
            }catch(error){stopped=true;mismatches.push({index,error:'操作未完成'});recordFailure({action,stage:'action',control:target,raw_error:error})}
          }
        }
        if(stopped)break
        await page.waitForTimeout(40)
        const nowDom=await readDom()
        const nowState=await page.evaluate(()=>window.report.state)
        if(nowDom!==previousDom)domChanged=true
        if(!isDeepStrictEqual(nowState,previousState))stateChanged=true
        previousDom=nowDom
        previousState=nowState
        if(action!=='advance' && !expected && width===960 && (index===test.steps.length || action==='click' || action==='select' || trace.length<4)){
          await sample()
        }
        if(expected){
          compare(expected,nowState)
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
            try{await page.waitForFunction(()=>window.report.ready)}
            catch(error){recordFailure({stage:'restore',restore_failed:true,raw_error:error});throw error}
            frame=page.frames()[1]
            await page.waitForTimeout(80)
            previousDom=await readDom()
            previousState=await page.evaluate(()=>window.report.state)
            // 只检查恢复可逆性，算法预期仍来自冻结断言。
            if(!validSnapshot(nowState) || !isDeepStrictEqual(nowState,previousState)){
              mismatches.push({index,error:'恢复后快照不一致'})
              recordFailure({stage:'restore',restore_failed:true})
            }
          }
        }
      }
      await page.waitForTimeout(120)
      const after=await screenshot()
      const {state,error}=await page.evaluate(()=>window.report)
      const layout=await measureLayout()
      compare(test.expected,state)
      if(layout.overflow||layout.obscured.length||layout.clipped.length)
        recordFailure({stage:'layout',layout:{overflow:layout.overflow,obscured:layout.obscured,clipped:layout.clipped}})
      if(test.steps.length && !validSnapshot(state)){
        mismatches.push({index,error:"快照缺失或不符合宿主协议"})
        recordFailure({stage:'compare',state_missing:true})
      }
      const interaction=evaluateInteraction({
        steps:test.steps.length,
        expectedKeys:Object.keys(test.expected||{}).length,
        before,intermediate,after,domChanged,stateChanged
      })
      if(test.steps.length && interaction.visibleChange && !interaction.mutation){
        mismatches.push({index,error:'交互缺少真实变化'})
        recordFailure({stage:'compare',interaction})
      }
      if(error)recordFailure({stage:'review',script_error:true})
      if(unsafe)recordFailure({stage:'review',code:'unknown_error'})
      const matched=!mismatches.length
      const ok=!unsafe&&!error&&!layout.overflow&&!layout.obscured.length&&!!(layout.text.trim()||layout.shapes)&&matched&&interaction.ok
      const row={name:test.name,width,ok,layout,before,intermediate,after,matched,mismatches,domChanged,stateChanged,trace}
      if(caseDiagnostics.length){
        row.diagnostic=caseDiagnostics[0]
        row.diagnostics=caseDiagnostics.slice(0,4)
      }
      results.push(row)
      await page.close()
    }
  }
  process.stdout.write(JSON.stringify(results))
} catch (error) {
  const failure={failed:true,lastAction,reason:error.name}
  if(lastDiagnostic)failure.diagnostic=lastDiagnostic
  else if(actionDiagnostics)failure.diagnostic=actionDiagnostics.classifyBrowserFailure({raw_error:error})
  process.stdout.write(JSON.stringify(failure))
} finally {
  await browser.close()
  clearTimeout(watchdog)
}
