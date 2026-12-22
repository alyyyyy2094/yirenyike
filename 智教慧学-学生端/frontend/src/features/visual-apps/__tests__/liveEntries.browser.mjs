import {
  clickStudentNavigation,
  navigateDiagnosisExperiment,
  navigateMaterialExperiment,
  navigateWorkspaceExperiment,
  navigateWrongRecordsExperiment,
} from '../../visual-entry-sources/hostNavigationSteps.mjs'
// 仅配合 tools.visual_entries_probe 使用，真实组件与本机 API，禁止替换网络响应。
import { observeActivation, clickStable } from './observeActivation.mjs'
import assert from 'node:assert/strict'
import { appendFileSync, mkdtempSync, readFileSync, realpathSync, rmSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { createServer as createNetServer } from 'node:net'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'

const [port, dir, ...kinds] = process.argv.slice(2)
const password = readFileSync(0, 'utf8')
const entries = {
  workspace: ['turn-1','互动实验','按工作台原始要求。'],
  wrong: ['1','对照纠错','保留原题，对照本人错误答案与正确演示，推测标明推测。'],
  diagnosis: ['diag-1','补救挑战','针对诊断中的主要错误给出补救，并提供可跳过的探索挑战。'],
  material: ['1','资料实验','引用笔记例题。'],
}
// 宿主模式只做真实登录、可见导航、目标会话/任务/资料和实验来源定位，不提交生成。
const HOST_META = {
  'workspace-host': {
    kind: 'workspace', label: '互动实验', sourceId: 'turn-nav-1',
    conversationTitle: '共享栈导航对话', messageText: '这是双向栈实验。',
    marker: '这是双向栈实验。', empty: '这里还没有对话。',
  },
  'diagnosis-host': {
    kind: 'diagnosis', label: '补救挑战', sourceId: 'diag-host-1',
    runGoal: '共享栈导航任务', summary: '入栈边界错误',
    marker: '入栈边界错误', empty: '这里还没有任务。',
  },
  'wrong-host': {
    kind: 'wrong', label: '对照纠错', sourceId: '1',
    recordStem: '空队列依次入队7、8', marker: '空队列依次入队7、8', empty: '暂无错题记录',
  },
  'material-host': {
    kind: 'material', label: '资料实验', sourceId: '1',
    filename: '队列笔记', marker: '队列先进先出', empty: '还没有资料',
  },
}
const HOST_EMAIL = 'lab@example.org'
const HOST_SECONDARY = 'lab2@example.org'
assert.match(port, /^\d+$/)
assert.ok(kinds.length && kinds.every(k=>Object.hasOwn(HOST_META,k) || Object.hasOwn(entries,k)))
const cache = mkdtempSync(join(tmpdir(),'lab-live-'))
async function freePort(){
  return await new Promise((done,fail)=>{
    const probe=createNetServer()
    probe.once('error',fail)
    probe.listen(0,'127.0.0.1',()=>{
      const address=probe.address()
      const value=typeof address==='object'&&address?address.port:0
      probe.close(error=>error?fail(error):done(value))
    })
  })
}
const vitePort = await freePort()
assert.ok(vitePort>0,'获取随机回环端口')
const server = await createServer({
  configFile:false, envFile:false, cacheDir:cache, resolve:{alias:{'@':resolve('src')}},
  server:{fs:{allow:[resolve('.'),realpathSync('node_modules/@fontsource/inconsolata')]},host:'127.0.0.1',port:vitePort,strictPort:true,hmr:false,proxy:{'/api':'http://127.0.0.1:'+port}},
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

async function loginAs(page, origin, email) {
  // 同一来源写入真实登录令牌；不伪造用户资料，后续页面调用真实 /api/auth/me。
  await page.goto(origin + '/src/assets/brand-mark.svg')
  await page.evaluate(async ({ email, password }) => {
    localStorage.clear()
    const response = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!response.ok) throw Error('登录失败 ' + response.status)
    localStorage.setItem('token', (await response.json()).access_token)
  }, { email, password })
  await page.goto(origin + '/student/home')
  await page.locator('.course-shell').waitFor()
}

async function expandAndAssertSource(page, lab, meta) {
  const collapse = lab.getByRole('button', { name: '收起', exact: true })
  if (!(await collapse.isVisible().catch(() => false))) {
    await lab.getByRole('button', { name: meta.label, exact: true }).click()
  }
  const listing = page.waitForResponse(response => {
    if (response.request().method() !== 'GET') return false
    const url = new URL(response.url())
    return url.pathname === '/api/visual-apps'
      && url.searchParams.get('kind') === meta.kind
      && url.searchParams.get('source_id') === meta.sourceId
  }, { timeout: 15000 })
  await lab.getByRole('button', { name: '本条历史', exact: true }).click()
  const response = await listing
  assert.ok(response.ok(), '本条历史读取失败')
  const body = await response.json()
  for (const item of body.items || []) {
    assert.equal(item.source?.kind, meta.kind, '实验来源类型不一致')
    assert.equal(item.source?.id, meta.sourceId, '实验来源标识不一致')
  }
  return body
}

async function openFirstVersion(page, lab) {
  const open = lab.locator('.vc-open').first()
  await open.waitFor()
  const detail = page.waitForResponse(response => {
    if (response.request().method() !== 'GET') return false
    return /^\/api\/visual-apps\/[^/]+\/versions\/\d+$/.test(new URL(response.url()).pathname)
  }, { timeout: 15000 })
  await open.click()
  assert.ok((await detail).ok(), '打开实验版本失败')
  const frame = lab.frameLocator('iframe').last()
  await frame.locator('#label').waitFor()
  assert.equal(await frame.locator('#label').textContent(), '0')
}

async function assertSecondaryIsolation(page, origin, kind, meta) {
  await loginAs(page, origin, HOST_SECONDARY)
  if (kind === 'workspace-host') {
    await clickStudentNavigation(page, '学习工作台')
    await page.getByRole('button', { name: '对话历史', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: '对话历史' })
    await dialog.waitFor()
    await dialog.getByText(meta.empty).waitFor()
    assert.equal(await page.getByText(meta.marker, { exact: false }).count(), 0)
    assert.equal(await page.locator('.lab').count(), 0)
    return
  }
  if (kind === 'diagnosis-host') {
    await clickStudentNavigation(page, '学习工作台')
    await page.getByRole('button', { name: /任务历史/ }).click()
    const history = page.getByRole('dialog', { name: '历史学习任务' })
    await history.waitFor()
    await history.getByText(meta.empty).waitFor()
    assert.equal(await page.getByText(meta.runGoal, { exact: false }).count(), 0)
    assert.equal(await page.locator('.lab').count(), 0)
    return
  }
  if (kind === 'wrong-host') {
    await clickStudentNavigation(page, '题目练习')
    await page.getByRole('button', { name: '做题记录', exact: true }).click()
    await page.getByText(meta.empty).first().waitFor()
    assert.equal(await page.getByText(meta.recordStem, { exact: false }).count(), 0)
    assert.equal(await page.locator('.lab').count(), 0)
    return
  }
  await clickStudentNavigation(page, '学习资料')
  await page.getByRole('button', { name: '我的资料', exact: true }).click()
  await page.getByText(meta.empty).first().waitFor()
  assert.equal(await page.getByText(meta.marker, { exact: false }).count(), 0)
  assert.equal(await page.locator('.lab').count(), 0)
}

async function runHost(kind, origin, width) {
  const meta = HOST_META[kind]
  const record = { kind, width, status: 'pass', error: null }
  const context = await browser.newContext({
    viewport: { width, height: 900 }, serviceWorkers: 'block',
  })
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  const jobPosts = []
  const external = []
  const injected = []
  const pageErrors = []
  const consoleErrors = []
  const originUrl = new URL(origin)
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    // 只阻断真实外网；沙箱 iframe 的 blob/data/about 文档和同源端口放行。
    if (['data:', 'blob:', 'about:'].includes(url.protocol)) return route.continue()
    if (url.hostname === originUrl.hostname && url.port === originUrl.port) return route.continue()
    // 本机安全软件会向页面注入脚本；记录为注入并阻断，不计产品外联。
    if (url.hostname === 'kaspersky-labs.com' || url.hostname.endsWith('.kaspersky-labs.com')) {
      injected.push(url.href)
    } else {
      external.push(url.href)
    }
    return route.abort()
  })
  page.on('request', request => {
    if (request.method() !== 'POST') return
    if (new URL(request.url()).pathname !== '/api/visual-apps/jobs') return
    try { jobPosts.push(request.postDataJSON()) } catch { jobPosts.push(null) }
  })
  page.on('pageerror', error => pageErrors.push(error.message))
  page.on('console', message => {
    if (message.type() !== 'error') return
    const text = message.text()
    if (/Failed to load resource/.test(text)) return
    consoleErrors.push(text.slice(0, 240))
  })
  const log = (stage, extra = {}) => {
    appendFileSync(join(dir, 'steps.jsonl'), JSON.stringify({
      kind, width, stage, at: new Date().toISOString(), ...extra,
    }) + '\n')
  }
  try {
    await loginAs(page, origin, HOST_EMAIL)
    if (kind === 'workspace-host') {
      const lab = await navigateWorkspaceExperiment(page, {
        conversationTitle: meta.conversationTitle, messageText: meta.messageText,
      })
      await page.waitForTimeout(150)
      assert.equal(jobPosts.length, 0, '进入工作台不得提交实验')
      const body = await expandAndAssertSource(page, lab, meta)
      assert.ok((body.items || []).length >= 1, '工作台来源应有可定位实验')
      await openFirstVersion(page, lab)
      log('工作台宿主定位', { items: (body.items || []).length })
    } else if (kind === 'diagnosis-host') {
      const lab = await navigateDiagnosisExperiment(page, {
        runGoal: meta.runGoal, diagnosisSummary: meta.summary,
      })
      await page.waitForTimeout(400)
      const auto = jobPosts.find(item => item && item.source?.kind === 'diagnosis')
      if (auto) {
        // 产品在打开含证据诊断时会主动发起一次实验；无消费者时只记录，不伪造成功。
        assert.equal(auto.mode, 'auto')
        assert.equal(auto.source.id, meta.sourceId)
        assert.equal(auto.request_id, 'auto:diagnosis:' + meta.sourceId)
        log('诊断主动触发已观察', { mode: auto.mode })
        const status = await page.waitForResponse(response => {
          if (response.request().method() !== 'GET') return false
          const parts = new URL(response.url()).pathname.split('/')
          return parts.length === 5 && parts[3] === 'jobs' && parts[1] === 'api'
        }, { timeout: 10000 }).catch(() => null)
        if (status && status.ok()) {
          const data = await status.json()
          assert.equal(data.status, 'accepted')
          assert.deepEqual(data.slots, [])
        }
      } else {
        log('诊断未主动触发')
      }
      const body = await expandAndAssertSource(page, lab, meta)
      assert.deepEqual(body.items || [], [], '无模型预检不得出现诊断版本')
      log('诊断宿主定位', { auto: Boolean(auto) })
    } else if (kind === 'wrong-host') {
      const lab = await navigateWrongRecordsExperiment(page, { recordStem: meta.recordStem })
      await page.waitForTimeout(150)
      assert.equal(jobPosts.length, 0, '进入错题记录不得提交实验')
      const body = await expandAndAssertSource(page, lab, meta)
      assert.ok((body.items || []).length >= 1, '错题来源应有可定位实验')
      await openFirstVersion(page, lab)
      log('错题宿主定位', { items: (body.items || []).length })
    } else {
      const lab = await navigateMaterialExperiment(page, { filename: meta.filename })
      await page.waitForTimeout(150)
      assert.equal(jobPosts.length, 0, '打开资料不得提交实验')
      const body = await expandAndAssertSource(page, lab, meta)
      assert.ok((body.items || []).length >= 1, '资料来源应有可定位实验')
      await openFirstVersion(page, lab)
      log('资料宿主定位', { items: (body.items || []).length })
    }
    assert.deepEqual(pageErrors, [], '页面运行时异常')
    assert.deepEqual(consoleErrors, [], '控制台错误')
    record.injected = injected.length
    assert.equal(external.length, 0, '存在外部网络请求')
    await assertSecondaryIsolation(page, origin, kind, meta)
    log('第二账号隔离通过')
  } catch (error) {
    record.status = 'fail'
    record.error = error?.stack || String(error)
    record.external = external.slice(0, 5)
    log('中断', { error: error.message.slice(0, 250), external: external.slice(0, 5) })
    await page.screenshot({ path: join(dir, `${kind}-${width}-fail.png`), fullPage: true }).catch(() => {})
    process.exitCode = 1
  } finally {
    appendFileSync(join(dir, 'results.jsonl'), JSON.stringify(record) + '\n')
    await context.close().catch(() => {})
  }
}

// 与后端临时库合成数据保持一致；正式模式全部经真实学生页面导航进入。
const WORKSPACE_TITLE='队列对话'
const WORKSPACE_REPLY='队列先进先出互动实验。'
const DIAGNOSIS_GOAL='理解先进先出'
const DIAGNOSIS_SUMMARY='混淆出队方向'
// 临时探针库没有真实 AGE 图谱或未挂载图谱路由时，只读依赖接口的固定降级不视为产品错误。
const ENVIRONMENT_OPTIONAL_STATUS = new Map([
  ['/api/learning/courses/status', new Set([503])],
  ['/api/learning/learning-spine', new Set([503])],
  ['/api/learning/evidence/snapshot', new Set([503])],
  ['/api/kg/graph/data', new Set([404])],
])

async function run(kind,origin){
  const context=await browser.newContext({viewport:{width:1366,height:950},serviceWorkers:'block'})
  const page=await context.newPage()
  page.setDefaultTimeout(20000)
  await context.route('**/*',route=>route.request().url().startsWith(origin+'/')?route.continue():route.abort())
  const log=(stage,extra={})=>{
    const row=JSON.stringify({kind,stage,at:new Date().toISOString(),...extra})
    appendFileSync(join(dir,'steps.jsonl'),row+'\n')
    console.log(row)
  }
  const shot=name=>page.screenshot({path:join(dir,kind+'-'+name+'.png'),fullPage:true})
  const button=name=>page.getByRole('button',{name,exact:true})
  let root=null
  const lab=()=>root.locator('article').first()
  const frame=()=>lab().frameLocator('iframe')
  const req=()=>root.getByLabel('实验要求')
  let last=''
  page.on('pageerror',e=>log('页面异常',{error:e.name}))
  page.on('response',async r=>{
    const path=new URL(r.url()).pathname
    if(!path.startsWith('/api/'))return
    if(path.endsWith('/state')&&r.request().method()==='PUT'){
      const state=r.request().postDataJSON()
      log('快照响应',{status:r.status(),version:path.split('/').at(-2),length:state.snapshot?.queue?.length})
    }
    if(!r.ok()){
      const environment=ENVIRONMENT_OPTIONAL_STATUS.get(path)?.has(r.status())===true
      log('接口错误',{path,status:r.status(),...(environment?{environment:true}:{})})
    }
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
    await lab().locator('strong').filter({hasText:'· v'+v}).first().waitFor()
    await frame().locator('#value').waitFor()
    await button('取消生成').waitFor({state:'hidden'})
    await frame().locator('#enqueue').click({trial:true})
    await shot('v'+v)
    log('版本已挂载',{version:v})
  }
  const operate=async (v,number)=>{
    await frame().locator('#value').fill(String(number))
    const target=frame().locator('#enqueue')
    const finish=await observeActivation(page,target,lab().locator('iframe'),'/versions/'+v+'/state')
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
      await page.locator('.course-shell').waitFor()
      if(kind==='workspace'){
        root=await navigateWorkspaceExperiment(page,{conversationTitle:WORKSPACE_TITLE,messageText:WORKSPACE_REPLY})
        assert.ok(['/student/home','/student/plan'].includes(new URL(page.url()).pathname))
        log('工作台实验已定位')
      } else if(kind==='diagnosis'){
        root=await navigateDiagnosisExperiment(page,{runGoal:DIAGNOSIS_GOAL,diagnosisSummary:DIAGNOSIS_SUMMARY})
        assert.ok(['/student/home','/student/plan'].includes(new URL(page.url()).pathname))
        log('诊断实验已定位')
      } else if(kind==='wrong'){
        root=await navigateWrongRecordsExperiment(page,{recordStem:'空队列依次入队7、8'})
        assert.equal(new URL(page.url()).pathname,'/student/practice')
        log('错题记录已打开')
      } else {
        root=await navigateMaterialExperiment(page,{filename:'队列笔记'})
        assert.equal(new URL(page.url()).pathname,'/student/library')
        await page.locator('.md-card').filter({hasText:'队列先进先出'}).waitFor()
        log('资料原文已打开')
      }
    }
    const homeRouted=['workspace','diagnosis'].includes(kind)
    const libraryRouted=['wrong','material'].includes(kind)
    await page.goto(homeRouted ? origin+'/student/home' : libraryRouted ? origin+'/student/library' : origin+'/lab#'+kind)
    await reopen()
    await root.getByRole('button',{name:entries[kind][1],exact:true}).click()
    await req().fill(entries[kind][2]+'只做一个可操作的先进先出队列，从空队列开始，可复位。输入框id=value，入队按钮id=enqueue，出队按钮id=dequeue，快照queue为从队首到队尾的整数数组。队列内容显示在id=items，支持恢复。')
    await version(1,()=>button('新建实验').click())
    await operate(1,17)
    if(await button('选中此实验').isVisible())await button('选中此实验').click()
    await req().fill('保留全部原功能、初始为空、快照字段和元素id，增加一个实时显示队列长度的数字标签，id为size。')
    await version(2,()=>button('结合当前状态修改').click())
    await operate(2,28)
    assert.match(await frame().locator('#size').innerText(),/\b1\b/)
    await button('收藏').click()
    await button('取消收藏').waitFor()
    log('收藏')
    await reopen()
    await button('取消收藏').waitFor()
    await frame().locator('#items').filter({hasText:'28'}).waitFor()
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
  const resolved = new URL(origin)
  assert.equal(resolved.hostname,'127.0.0.1','只使用回环地址')
  assert.equal(resolved.port,String(vitePort),'使用随机回环端口')
  console.log('联调前端',origin)
  browser=await chromium.launch({channel:'chrome',chromiumSandbox:true,args:['--disable-extensions']})
  for(const kind of kinds){
    if(Object.hasOwn(HOST_META,kind)){
      // 宿主模式在桌面和手机两个宽度验证可见导航；不提交生成。
      for(const width of [1366,390])await runHost(kind,origin,width)
    }else{
      await run(kind,origin)
    }
  }
}finally{
  await browser?.close()
  await server.close()
  rmSync(cache,{recursive:true,force:true})
}
