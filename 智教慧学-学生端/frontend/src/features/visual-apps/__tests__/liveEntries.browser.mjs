import { navigateMaterialExperiment, navigateWrongRecordsExperiment } from '../../visual-entry-sources/hostNavigationSteps.mjs'
// 仅配合 tools.visual_entries_probe 使用，真实组件与本机 API，禁止替换网络响应。
import { observeActivation, clickStable } from './observeActivation.mjs'
import assert from 'node:assert/strict'
import { appendFileSync, mkdtempSync, readFileSync, realpathSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'

const [port, dir, ...kinds] = process.argv.slice(2)
const password = readFileSync(0, 'utf8')
const hostOnly = kinds.length===1 && ['material-host','wrong-host'].includes(kinds[0])
if(hostOnly) kinds[0]=kinds[0].split('-')[0]
const entries = {
  workspace: ['turn-1','互动实验','按工作台原始要求。'],
  wrong: ['1','对照纠错','保留原题，对照本人错误答案与正确演示，推测标明推测。'],
  diagnosis: ['diag-1','补救挑战','针对诊断中的主要错误给出补救，并提供可跳过的探索挑战。'],
  material: ['1','资料实验','引用笔记例题。'],
}
assert.match(port, /^\d+$/)
assert.ok(kinds.length && kinds.every(k=>Object.hasOwn(entries,k)))
const cache = mkdtempSync(join(tmpdir(),'lab-live-'))
const server = await createServer({
  configFile:false, envFile:false, cacheDir:cache, resolve:{alias:{'@':resolve('src')}},
  server:{fs:{allow:[resolve('.'),realpathSync('node_modules/@fontsource/inconsolata')]},host:'127.0.0.1',port:0,strictPort:false,proxy:{'/api':'http://127.0.0.1:'+port}},
  plugins:[vue(),{name:'live-lab',configureServer(s){
    s.middlewares.use(async(req,res,next)=>{
      if(req.url!='/lab')return next()
      res.setHeader('Content-Type','text/html; charset=utf-8')
      res.end(await s.transformIndexHtml('/lab',`<html lang="zh"><body style="margin:30px;background:#f6f8fc;color:#122035"><div id="app"></div>
      <script type="module">
      import {createApp,h} from 'vue'
      import Lab from '/src/features/visual-apps/VisualLab.vue'
      const kind=location.hash.slice(1)
      if(kind)createApp({render:()=>h(Lab,{kind,id:${JSON.stringify(entries)}[kind][0]})}).mount('#app')
      </script></body></html>`))
    })
  }}],
})
let browser
async function run(kind,origin){
  const context=await browser.newContext({viewport:{width:1366,height:950},serviceWorkers:'block'})
  const page=await context.newPage()
  page.setDefaultTimeout(12000)
  await context.route('**/*',route=>route.request().url().startsWith(origin+'/')?route.continue():route.abort())
  const log=(stage,extra={})=>{
    const row=JSON.stringify({kind,stage,at:new Date().toISOString(),...extra})
    appendFileSync(join(dir,'steps.jsonl'),row+'\n')
    console.log(row)
  }
  const shot=name=>page.screenshot({path:join(dir,kind+'-'+name+'.png'),fullPage:true})
  const button=name=>page.getByRole('button',{name,exact:true})
  const lab=page.locator('.lab article').first()
  const frame=lab.frameLocator('iframe')
  const req=page.getByLabel('实验要求')
  let last=''
  page.on('pageerror',e=>log('页面异常',{error:e.name}))
  page.on('response',async r=>{
    const path=new URL(r.url()).pathname
    if(!path.startsWith('/api/'))return
    if(path.endsWith('/state')&&r.request().method()==='PUT'){
      const state=r.request().postDataJSON()
      log('快照响应',{status:r.status(),version:path.split('/').at(-2),length:state.snapshot?.queue?.length})
    }
    if(!r.ok())log('接口错误',{path,status:r.status()})
    if(/\/jobs(?:\/[^/]+)?$/.test(path)){
      const data=await r.json().catch(()=>null)
      if(data?.status&&data.status!==last){
        last=data.status
        log(last,{code:data.code})
      }
    }
  })
  const version=async (v,action)=>{
    last=''
    const [submitted]=await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/jobs')&&r.request().method()==='POST'),action(),
    ])
    assert.ok(submitted.ok())
    const body=submitted.request().postDataJSON()
    assert.equal(body.source.kind,kind)
    assert.equal(body.source.id,entries[kind][0])
    if(v===2){
      assert.equal(body.base_version,1)
      assert.ok(body.state_revision>0)
    }
    log('任务已受理',{version:v,job:(await submitted.json()).job_id})
    const deadline=Date.now()+610000
    while(Date.now()<deadline&&!['ready','failed','cancelled','degraded','skipped','needs_input'].includes(last))await page.waitForTimeout(300)
    assert.equal(last,'ready')
    await lab.locator('strong').filter({hasText:'· v'+v}).first().waitFor()
    await frame.locator('#value').waitFor()
    await button('取消生成').waitFor({state:'hidden'})
    await frame.locator('#enqueue').click({trial:true})
    await shot('v'+v)
    log('版本已挂载',{version:v})
  }
  const operate=async (v,number)=>{
    await frame.locator('#value').fill(String(number))
    const target=frame.locator('#enqueue')
    const finish=await observeActivation(page,target,lab.locator('iframe'),'/versions/'+v+'/state')
    const saved=page.waitForResponse(r=>r.url().endsWith('/versions/'+v+'/state')&&r.request().method()==='PUT'&&r.request().postDataJSON().snapshot?.queue?.at(-1)===number)
    // 仅执行一次鼠标点击，失败也记录事件，不自动改用键盘。
    const [response]=await Promise.all([saved,clickStable(page,target,point=>log('点击位置',point))]).finally(async()=>{
      log('鼠标链路',{version:v,...await finish()})
    })
    assert.ok(response.ok())
    const sent=response.request().postDataJSON()
    const ack=await response.json()
    assert.equal(ack.revision,sent.revision+1)
    assert.equal(ack.last_seq,sent.last_seq)
    assert.deepEqual(ack.snapshot,sent.snapshot)
    const app=new URL(response.url()).pathname.split('/').at(-4)
    log('保存回执',{app,version:v,revision:ack.revision,seq:ack.last_seq})
    const queue=ack.snapshot.queue
    assert.deepEqual(queue,[number])
    log('入队已保存',{version:v,queue})
    await shot('op'+v)
  }
  try{
    await page.goto(origin+'/lab')
    await page.evaluate(async password=>{
      const r=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:'lab@example.org',password})})
      if(!r.ok)throw Error('登录失败')
      localStorage.token=(await r.json()).access_token
    },password)
    log('登录')
    async function reopen(){
      await page.reload()
      if(kind==='wrong'){
        await page.locator('.course-shell').waitFor()
        await navigateWrongRecordsExperiment(page,{recordStem:'空队列依次入队7、8'})
        assert.equal(new URL(page.url()).pathname,'/student/practice')
        log('错题记录已打开')
      }
      if(kind==='material'){
        await page.locator('.course-shell').waitFor()
        await navigateMaterialExperiment(page,{filename:'队列笔记'})
        assert.equal(new URL(page.url()).pathname,'/student/library')
        await page.locator('.md-card').filter({hasText:'队列先进先出'}).waitFor()
        log('资料原文已打开')
      }
    }
    const routed=['wrong','material'].includes(kind)
    await page.goto(routed ? origin+'/student/library' : origin+'/lab#'+kind)
    await reopen()
    await button(entries[kind][1]).click()
    if(hostOnly){
      await req.waitFor()
      // 缩短预检等待，在同一合成会话验证学习时长批量上报。
      const recorded=await page.evaluate(async scene=>{
        const end=Date.now()
        const r=await fetch('/api/learning/time-log',{method:'POST',
          headers:{Authorization:'Bearer '+localStorage.token,'Content-Type':'application/json'},
          body:JSON.stringify({logs:[{scene,duration_seconds:5,started_at:new Date(end-5000),ended_at:new Date(end)}]})})
        return r.ok ? (await r.json()).recorded : null
      },kind==='wrong'?'practice':'knowledge')
      assert.equal(recorded,1)
      log('合成时长已写入')
      await shot('host')
      log('宿主入口通过')
      return
    }
    await req.fill(entries[kind][2]+'只做一个可操作的先进先出队列，从空队列开始，可复位。输入框id=value，入队按钮id=enqueue，出队按钮id=dequeue，快照queue为从队首到队尾的整数数组。队列内容显示在id=items，支持恢复。')
    await version(1,()=>button('新建实验').click())
    await operate(1,17)
    if(await button('选中此实验').isVisible())await button('选中此实验').click()
    await req.fill('保留全部原功能、初始为空、快照字段和元素id，增加一个实时显示队列长度的数字标签，id为size。')
    await version(2,()=>button('结合当前状态修改').click())
    await operate(2,28)
    assert.match(await frame.locator('#size').innerText(),/\b1\b/)
    await button('收藏').click()
    await button('取消收藏').waitFor()
    log('收藏')
    await reopen()
    await button('取消收藏').waitFor()
    await frame.locator('#items').filter({hasText:'28'}).waitFor()
    await shot('restored')
    log('刷新恢复')
    await page.getByLabel('当前实验问题').fill('按目前队列状态，下一次出队的值是什么？只回答十进制整数。')
    const answer=page.waitForResponse(r=>r.url().endsWith('/explain'),{timeout:125000})
    const [r]=await Promise.all([answer,button('询问当前状态').click()])
    assert.ok(r.ok())
    assert.equal((await r.json()).answer.trim(),'28')
    await page.locator('.explanation').filter({hasText:'28'}).waitFor()
    await shot('answer')
    log('复问正确')
  }catch(e){
    log('中断',{error:e.message.slice(0,250)})
    await shot('stop').catch(()=>{})
    process.exitCode=1
  }finally{await context.close()}
}
try{
  await server.listen()
  const origin=server.resolvedUrls.local[0].replace(/\/$/,'')
  console.log('联调前端',origin)
  browser=await chromium.launch({channel:'chrome',chromiumSandbox:true,args:['--disable-extensions']})
  for(const kind of kinds)await run(kind,origin)
}finally{
  await browser?.close()
  await server.close()
  rmSync(cache,{recursive:true,force:true})
}
