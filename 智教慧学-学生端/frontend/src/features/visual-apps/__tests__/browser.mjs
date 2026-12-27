import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'node:path'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'

// 只使用本地计数器夹具与模拟响应，验证真实宿主组件、桥接和刷新。
const server=await createServer({configFile:false,resolve:{alias:{'@':resolve('src')}},server:{host:'127.0.0.1',port:0},plugins:[vue(),{
  name:'fixture',configureServer(s){
    s.middlewares.use('/fixture',async (_,res)=>{
      res.setHeader('Content-Type','text/html; charset=utf-8')
      res.end(await s.transformIndexHtml('/fixture',`<div id="app"></div><script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
      <script type="module" >import {createApp} from "vue";import Lab from "/src/features/visual-apps/VisualLab.vue";createApp(Lab,{kind:"material",id:"1"}).mount("#app")</script>`))
    })
  },
}]})
await server.listen()
let browser
try{
  browser=await chromium.launch({channel:'chrome',chromiumSandbox:true})
  for(const width of [390,768,1366]){
    const page=await browser.newPage({viewport:{width,height:850}})
    page.setDefaultTimeout(6000)
    const errors=[]
    page.on('console',m=>console.log(m.text().slice(0,200)))
    page.on('pageerror',e=>console.log(e.message))
    page.on('pageerror',e=>errors.push(e.message))
    const app={app_id:'a',title:'操作计数',version:1,head_version:1,source:{kind:'material',id:'1'},verification:{},
      artifact:{runtime_version:'2',state_schema:'s',html:`<button id="counter">0</button>
      <script>counter.onclick=()=>LearningUI.stateChanged({n:++counter.textContent})
      LearningUI.on('restore',s=>counter.textContent=s.n)</script>`}}
    await page.route('**/api/**',r=>{
      const url=r.request().url()
      if(url.endsWith('/state'))app.state={...r.request().postDataJSON(),revision:1}
      return r.fulfill({json:url.endsWith('/state')?app.state:url.endsWith('/preferences')?{layout:'inline'}:url.endsWith('/versions/1')?app:{items:[app]}})
    })
    await page.goto(server.resolvedUrls.local[0]+'fixture')
    await page.getByText('资料实验',{exact:true}).click()
    let polls=0
    let disconnected=false
    const steps=['accepted','planning','planning','composing','validating','repairing','validating']
    const url='**/api/visual-apps/jobs'
    await page.route(url,r=>r.fulfill({json:{job_id:'demo'}}))
    await page.route(url+'/demo',r=>{
      if(polls===1&&!disconnected){
        disconnected=true
        return r.fulfill({status:503,json:{}})
      }
      polls++
      const sequence=polls===1?4:steps.length
      return r.fulfill({json:{sequence,status:polls>2?'ready':steps[sequence-1]}})
    })
    await page.route(url+'/demo/events?*',r=>{
      const cursor=Number(new URL(r.request().url()).searchParams.get('cursor'))
      const body=steps.map((stage,i)=>'data: '+JSON.stringify({seq:i+1,stage,elapsed_ms:i*1300})+'\n\n').slice(cursor).join('')
      return r.fulfill({contentType:'text/event-stream',body})
    })
    await page.getByRole('button',{name:'新建实验',exact:true}).click()
    const progress=page.getByRole('region',{name:'实验生成进度'})
    await progress.getByText('构建实验',{exact:true}).first().waitFor()
    await progress.getByText(/状态同步中断/).waitFor()
    await page.getByRole('button',{name:'重连',exact:true}).click()
    await progress.getByText(/修复实验/).waitFor()
    assert.equal(await progress.locator('li').count(),6)
    assert.match(await progress.innerText(),/本次等待/)
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await progress.screenshot({path:resolve(tmpdir(),'gui-progress-'+width+'.png')})
    await page.getByText('已完成',{exact:true}).waitFor()
    assert.equal(await progress.count(),0)
    await page.getByText(/操作计数/).click()
    const counter=page.frameLocator('iframe').locator('button')
    await Promise.all([page.waitForResponse(r=>r.url().endsWith('/state')),counter.click()])
    await page.getByRole('button',{name:'分栏'}).click()
    assert.equal(await counter.textContent(),'1')
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:resolve(tmpdir(),'gui-lab-'+width+'.png')})
    await page.reload()
    await page.frameLocator('iframe').getByText('1',{exact:true}).waitFor()
    assert.deepEqual(errors,[])
    console.log(width,'通过',tmpdir())
    await page.close()
  }
}finally{await browser?.close();await server.close()}
