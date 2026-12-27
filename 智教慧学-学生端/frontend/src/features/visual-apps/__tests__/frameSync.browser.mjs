import { playTrace } from '../../../../tools/visual-trace.mjs'
import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { createServer as createNetServer } from 'node:net'
import assert from 'node:assert/strict'

// 只用固定手写可信夹具与模拟响应，不连接真实账号或外部服务。
const APP_HTML = `<button id="counter">0</button><output id="ack"></output>
<script>
const counter=document.getElementById('counter'), ack=document.getElementById('ack')
counter.onclick=()=>{const n=Number(counter.textContent)+1;counter.textContent=String(n);LearningUI.stateChanged({n})}
LearningUI.on('restore',state=>{counter.textContent=String(state.n)})
LearningUI.on('saveAck',payload=>{ack.textContent='已保存:r'+payload.revision})
</script>`

const RECOVERY_HTML = `<div id="returned-html">接口返回的 HTML 不应执行</div>
<script>document.body.dataset.executed='1'</script>`

const DEFAULT_EMIT_HTML = `<button id="counter">0</button><output id="ack"></output>
<script>
const counter=document.getElementById('counter'), ack=document.getElementById('ack')
LearningUI.stateChanged({n:999})
addEventListener('load',()=>{LearningUI.stateChanged({n:998})})
counter.onclick=()=>{const n=Number(counter.textContent)+1;counter.textContent=String(n);LearningUI.stateChanged({n})}
LearningUI.on('restore',state=>{counter.textContent=String(state.n)})
LearningUI.on('saveAck',payload=>{ack.textContent='已保存:r'+payload.revision})
</script>`

const FRAME_PAGE = `<div id="app"></div>
<script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
<script type="module">
import { createApp,defineComponent,h,ref } from 'vue'
import AppFrame from '/src/features/visual-apps/AppFrame.vue'
const items=ref([])
window.__setFrames=list=>{items.value=list}
const Root=defineComponent({
  setup(){
    return ()=>h('div',{class:'frame-list'},items.value.map(item=>h(AppFrame,{key:item.key,detail:item.detail})))
  },
})
createApp(Root).mount('#app')
</script>`

const LAB_PAGE = `<div id="app"></div>
<script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
<script type="module">
import { createApp } from 'vue'
import Lab from '/src/features/visual-apps/VisualLab.vue'
createApp(Lab,{kind:'material',id:'1'}).mount('#app')
</script>`

function detailFor(appId, version, title, html, state) {
  return {
    app_id: appId,
    version,
    head_version: version,
    title,
    favorite: false,
    source: { kind: 'material', id: '1' },
    verification: { tested: ['计数'], checks: [], data_policy: 'illustrative' },
    artifact: { runtime_version: '2', state_schema: 's', html },
    state: state ? { schema: 's', ...state } : null,
  }
}

function createMockApi(page) {
  const apps = new Map()
  const requests = []
  const holds = new Map()
  const abortNext = new Set()
  const jobs = []
  const jobSnapshots = new Map()
  let jobSeq = 0
  let explainCount = 0

  function setApp(appId, { title = '操作计数', version = 1, html = APP_HTML, state = null } = {}) {
    const record = detailFor(appId, version, title, html, state)
    apps.set(appId, record)
    return record
  }

  function updateState(appId, state, html) {
    const record = apps.get(appId)
    assert.ok(record, '应用夹具存在')
    record.state = { schema: 's', ...state }
    if (html !== undefined) record.artifact.html = html
    return record
  }

  function holdNextPut(appId) {
    let release
    const gate = new Promise(done => { release = done })
    holds.set(appId, gate)
    return () => {
      holds.delete(appId)
      release()
    }
  }

  function abortNextPut(appId) {
    abortNext.add(appId)
  }

  function putBodies(appId) {
    return requests.filter(item => item.kind === 'state' && item.appId === appId).map(item => item.body)
  }

  function putCount(appId) {
    return putBodies(appId).length
  }

  page.route('**/api/**', async route => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname
    const method = req.method()
    if (path === '/api/visual-apps/preferences' && method === 'GET') {
      return route.fulfill({ json: { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' } })
    }
    if (path === '/api/visual-apps' && method === 'GET') {
      return route.fulfill({ json: { items: [...apps.values()], cursor: null } })
    }
    if (path === '/api/visual-apps/jobs' && method === 'POST') {
      const body = req.postDataJSON()
      jobs.push(body)
      const job_id = 'j' + (++jobSeq)
      const snapshot = { job_id, slots: [], status: 'ready', cursor: 0, sequence: 0, code: null, clarification: null }
      jobSnapshots.set(job_id, snapshot)
      return route.fulfill({ status: 202, json: snapshot })
    }
    if (path.startsWith('/api/visual-apps/jobs/') && method === 'GET') {
      const job_id = path.split('/').pop()
      const snapshot = jobSnapshots.get(job_id) || { job_id, slots: [], status: 'ready', cursor: 0, sequence: 0, code: null, clarification: null }
      return route.fulfill({ json: snapshot })
    }
    let match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
    if (match && method === 'GET') {
      const record = apps.get(decodeURIComponent(match[1]))
      if (!record || record.version !== Number(match[2])) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      return route.fulfill({ json: record })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
    if (match && method === 'GET') {
      const record = apps.get(decodeURIComponent(match[1]))
      return route.fulfill({ json: { items: record ? [record] : [], cursor: null } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
    if (match && method === 'PUT') {
      const appId = decodeURIComponent(match[1])
      const version = Number(match[2])
      const body = req.postDataJSON()
      requests.push({ kind: 'state', appId, version, body })
      const record = apps.get(appId)
      if (!record || record.version !== version) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      if (abortNext.has(appId)) {
        abortNext.delete(appId)
        return route.abort('failed')
      }
      const gate = holds.get(appId)
      if (gate) {
        holds.delete(appId)
        await gate
      }
      const current = record.state || {}
      if (
        body.schema !== record.artifact.state_schema ||
        body.revision !== (current.revision ?? 0) ||
        body.last_seq <= (current.last_seq ?? -1)
      ) {
        return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
      }
      record.state = { schema: body.schema, revision: body.revision + 1, last_seq: body.last_seq, snapshot: body.snapshot }
      return route.fulfill({ json: record.state })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/explain$/)
    if (match && method === 'POST') {
      explainCount += 1
      const body = req.postDataJSON()
      requests.push({ kind: 'explain', appId: decodeURIComponent(match[1]), body })
      return route.fulfill({ json: { answer: '示例解释', revision: body.revision } })
    }
    return route.fulfill({ status: 404, json: { detail: '未模拟的接口' } })
  })

  return {
    apps,
    requests,
    jobs,
    setApp,
    updateState,
    holdNextPut,
    abortNextPut,
    putBodies,
    putCount,
    get explainCount() { return explainCount },
  }
}

async function waitFor(check, timeout = 6000, interval = 25) {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (await check()) return
    await new Promise(done => setTimeout(done, interval))
  }
  throw new Error('等待条件超时')
}

async function waitFrameText(frame, selector, expected, timeout = 6000) {
  const started = Date.now()
  let last = null
  while (Date.now() - started < timeout) {
    last = await frame.locator(selector).textContent().catch(() => null)
    if (last === expected) return
    await new Promise(done => setTimeout(done, 25))
  }
  throw new Error(`iframe ${selector} 期望 ${expected}，实际 ${last}`)
}

async function mountFrames(page, frames) {
  await page.waitForFunction(() => typeof window.__setFrames === 'function')
  await page.evaluate(list => window.__setFrames(list), frames)
}

async function freePort() {
  return await new Promise((done, fail) => {
    const probe = createNetServer()
    probe.once('error', fail)
    probe.listen(0, '127.0.0.1', () => {
      const address = probe.address()
      const port = typeof address === 'object' && address ? address.port : 0
      probe.close(error => error ? fail(error) : done(port))
    })
  })
}

const port = await freePort()
assert.ok(port > 0, '获取随机本机端口')
const server = await createServer({
  configFile: false, envFile: false, envDir: false,
  resolve: { alias: { '@': resolve('src') } },
  server: { host: '127.0.0.1', port, strictPort: true },
  plugins: [vue(), {
    name: 'fixture',
    configureServer(s) {
      s.middlewares.use(async (req, res, next) => {
        const path = (req.url || '').split('?')[0]
        if (path !== '/frame' && path !== '/lab') return next()
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml(path, path === '/frame' ? FRAME_PAGE : LAB_PAGE))
      })
    },
  }],
})
await server.listen()
const origin = server.resolvedUrls.local[0].replace(/\/$/, '')
assert.ok(origin === `http://127.0.0.1:${port}`, '只使用本机随机端口')

let browser
try {
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })
  for (const width of [390, 768, 1366]) {
    const context = await browser.newContext({ viewport: { width, height: 850 } })
    const pageErrors = []
    const blockedExternal = []
    await context.route(/^https?:\/\/(?!127\.0\.0\.1:)/, route => {
      blockedExternal.push(new URL(route.request().url()).host)
      return route.abort()
    })
    const freshPage = async () => {
      const created = await context.newPage()
      created.setDefaultTimeout(8000)
      created.on('pageerror', error => pageErrors.push(error.message))
      return created
    }

    // 固定序列恢复后立即操作，刷新后模拟另一窗口更新与冲突恢复。
    {
      const page = await freshPage()
      const api = createMockApi(page)
      const html = `<button id="next">插入</button><button id="back">回退</button>
        <button id="reset">复位</button><output id="view"></output>
        <script>(${playTrace})({
          initial:{items:[]},fixedInputs:['5','2','4'],
          applyInput(s,x){return {items:[...s.items,Number(x)].sort((a,b)=>a-b)}}
        },s=>{document.querySelector('#view').textContent=s.items.join(',')})</script>`
      const saved = { items: [2,5], index: 2, inputs: ['5','2'], done: false }
      const detail = api.setApp('fixed', { html, state: {revision: 1, last_seq: 1, snapshot: saved} })
      await page.goto(origin + '/frame')
      await mountFrames(page, [{key:'fixed',detail}])
      const frame = page.frameLocator('iframe')
      await waitFrameText(frame, '#view', '2,5')
      await frame.locator('#next').click()
      await waitFor(() => detail.state.revision === 2)
      assert.deepEqual(api.putBodies('fixed'), [{schema:'s', revision:1, last_seq:2,
        snapshot:{items:[2,4,5],index:3,inputs:['5','2','4'],done:true}}])
      await page.reload()
      await mountFrames(page, [{key:'fixed',detail}])
      await waitFrameText(frame, '#view', '2,4,5')
      await page.waitForTimeout(650)
      assert.equal(api.putCount('fixed'), 1, '刷新不重复保存')
      api.updateState('fixed', {revision:3,last_seq:3,snapshot:saved})
      await frame.locator('#reset').click()
      page.once('dialog', dialog => dialog.accept())
      await page.getByRole('button',{name:'放弃本地修改并读取最新状态'}).click()
      await waitFrameText(frame, '#view', '2,5')
      await page.waitForTimeout(650)
      assert.equal(api.putCount('fixed'), 2, '冲突恢复不应产生第三次写入')
      await frame.locator('#back').click()
      await waitFor(() => detail.state.revision === 4)
      assert.deepEqual(api.putBodies('fixed')[2], {schema:'s',revision:3,last_seq:4,
        snapshot:{items:[5],index:1,inputs:['5'],done:false}})
      await frame.locator('#next').click()
      await waitFrameText(frame, '#view', '2,5')
      await page.evaluate(() => {localStorage.token='other'})
      await page.waitForTimeout(650)
      assert.equal(api.putCount('fixed'), 3, '切换账号后不提交旧断点')
      await page.close()
    }

    // 1. VisualLab：历史状态恢复、连点合并、保存中更新与修改前 flush。
    {
      const page = await freshPage()
      const api = createMockApi(page)
      api.setApp('a', { title: '操作计数', state: { revision: 1, last_seq: 0, snapshot: { n: 2 } } })
      await page.goto(origin + '/lab')
      await page.getByText('资料实验', { exact: true }).click()
      await page.getByRole('button', { name: /操作计数/ }).first().click()
      const frame = page.frameLocator('iframe[title="操作计数"]')
      await frame.locator('#counter').waitFor()
      await waitFrameText(frame, '#counter', '2')

      const rapid = page.waitForResponse(response =>
        response.url().includes('/visual-apps/a/versions/1/state') && response.request().method() === 'PUT')
      for (let i = 0; i < 4; i += 1) await frame.locator('#counter').click()
      await rapid
      await waitFrameText(frame, '#ack', '已保存:r2')
      assert.equal(api.putCount('a'), 1)
      assert.deepEqual(api.putBodies('a')[0], { schema: 's', revision: 1, last_seq: 1, snapshot: { n: 6 } })

      const ask = page.getByRole('button', { name: '询问当前状态' })
      await page.getByLabel('当前实验问题').fill('现在是多少？')
      await ask.click()
      const answer = page.getByText('示例解释', { exact: true })
      await answer.waitFor()
      assert.equal(api.requests.find(item => item.kind === 'explain').body.revision, 2)

      const release = api.holdNextPut('a')
      await frame.locator('#counter').click()
      await waitFor(() => api.putCount('a') === 2)
      assert.equal(await answer.count(), 0)
      await frame.locator('#counter').click()
      release()
      await waitFrameText(frame, '#ack', '已保存:r4')
      await waitFor(() => api.apps.get('a').state.revision === 4)
      assert.deepEqual(api.putBodies('a')[1], { schema: 's', revision: 2, last_seq: 2, snapshot: { n: 7 } })
      assert.deepEqual(api.putBodies('a')[2], { schema: 's', revision: 3, last_seq: 3, snapshot: { n: 8 } })
      assert.deepEqual(api.apps.get('a').state, { schema: 's', revision: 4, last_seq: 3, snapshot: { n: 8 } })

      let releaseAnswer
      const held = new Promise(resolve => { releaseAnswer = resolve })
      await page.route('**/versions/1/explain', async route => {
        await held
        await route.fulfill({ json: { answer: '过期解释', revision: 4 } })
      }, { times: 1 })
      const sent = page.waitForRequest('**/versions/1/explain')
      await ask.click()
      await sent
      await frame.locator('#counter').click()
      await waitFrameText(frame, '#ack', '已保存:r5')
      releaseAnswer()
      await page.getByText('操作状态已改变，请重新提问。').waitFor()
      assert.equal(await page.getByText('过期解释').count(), 0)

      await page.getByLabel('实验要求').fill('增加计数')
      await page.getByRole('button', { name: '结合当前状态修改' }).click()
      await waitFor(() => api.jobs.length === 1)
      const editJob = api.jobs[0]
      assert.equal(editJob.mode, 'edit')
      assert.equal(editJob.app_id, 'a')
      assert.equal(editJob.base_version, 1)
      assert.equal(editJob.state_revision, 5)
      assert.equal(editJob.instruction, '增加计数')
      assert.equal(api.putCount('a'), 4)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `VisualLab ${width} 溢出`)
      await page.screenshot({ path: resolve(tmpdir(), `gui-frame-lab-${width}.png`) })
      await page.close()
    }

    // 2. 冲突恢复：409 不重发、拒绝复问、显式放弃后重读并恢复，恢复后继续编辑。
    {
    const page = await freshPage()
    const api = createMockApi(page)
    api.setApp('b', { title: '冲突实验', state: { revision: 1, last_seq: 0, snapshot: { n: 10 } } })
    await page.goto(origin + '/frame')
    await mountFrames(page, [{
      key: 'b',
      detail: detailFor('b', 1, '冲突实验', APP_HTML, { revision: 1, last_seq: 0, snapshot: { n: 10 } }),
    }])
    const frame = page.frameLocator('iframe[title="冲突实验"]')
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', '10')
    const urlBefore = page.url()

    api.updateState('b', { revision: 2, last_seq: 3, snapshot: { n: 20 } }, RECOVERY_HTML)
    const conflictResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/b/versions/1/state') && response.request().method() === 'PUT')
    await frame.locator('#counter').click()
    assert.equal((await conflictResponse).status(), 409)
    await page.getByRole('alert').filter({ hasText: '状态已在其他操作中更新' }).waitFor()
    const recoveryButton = page.getByRole('button', { name: '放弃本地修改并读取最新状态' })
    await recoveryButton.waitFor()
    assert.equal(await page.getByRole('button', { name: '重试同步' }).count(), 0)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `冲突态 ${width} 溢出`)
    await page.screenshot({ path: resolve(tmpdir(), `gui-frame-conflict-${width}.png`) })

    await frame.locator('#counter').click()
    await page.waitForTimeout(650)
    assert.equal(api.putCount('b'), 1)
    await page.getByLabel('当前实验问题').fill('为什么状态变了？')
    await page.getByRole('button', { name: '询问当前状态' }).click()
    await page.getByRole('status').filter({ hasText: '未能解释当前状态' }).waitFor()
    assert.equal(api.explainCount, 0)

    page.once('dialog', async dialog => {
      assert.match(dialog.message(), /放弃本地修改/)
      await dialog.accept()
    })
    const reloadResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/b/versions/1') && response.request().method() === 'GET')
    await recoveryButton.click()
    assert.equal((await reloadResponse).status(), 200)
    await waitFrameText(frame, '#counter', '20')
    await waitFrameText(frame, '#ack', '')
    await recoveryButton.waitFor({ state: 'detached' })
    assert.equal(await page.getByRole('alert').textContent(), '')
    assert.equal(await frame.locator('#returned-html').count(), 0)
    assert.equal(await page.locator('iframe').count(), 1)
    assert.equal(page.url(), urlBefore)
    await page.screenshot({ path: resolve(tmpdir(), `gui-frame-recovered-${width}.png`) })

    const afterRecovery = page.waitForResponse(response =>
      response.url().includes('/visual-apps/b/versions/1/state') && response.request().method() === 'PUT')
    await frame.locator('#counter').click()
    assert.equal((await afterRecovery).status(), 200)
    await waitFrameText(frame, '#ack', '已保存:r3')
    assert.deepEqual(api.putBodies('b')[1], { schema: 's', revision: 2, last_seq: 4, snapshot: { n: 21 } })
    await page.close()
    }

    // 3. 旧回执隔离：持有旧实例响应，卸载后挂载新实例，旧响应不应发回执或串到并行实例。
    {
    const page = await freshPage()
    const api = createMockApi(page)
    api.setApp('c', { title: '旧实例', state: { revision: 1, last_seq: 0, snapshot: { n: 1 } } })
    api.setApp('d', { title: '并行实例', state: { revision: 1, last_seq: 0, snapshot: { n: 1 } } })
    api.setApp('e', { title: '新实例', state: { revision: 1, last_seq: 0, snapshot: { n: 1 } } })
    await page.goto(origin + '/frame')
    const oldDetail = detailFor('c', 1, '旧实例', APP_HTML, { revision: 1, last_seq: 0, snapshot: { n: 1 } })
    const peerDetail = detailFor('d', 1, '并行实例', APP_HTML, { revision: 1, last_seq: 0, snapshot: { n: 1 } })
    const freshDetail = detailFor('e', 1, '新实例', APP_HTML, { revision: 1, last_seq: 0, snapshot: { n: 1 } })
    await mountFrames(page, [{ key: 'c', detail: oldDetail }, { key: 'd', detail: peerDetail }])
    const oldFrame = page.frameLocator('iframe[title="旧实例"]')
    const peerFrame = page.frameLocator('iframe[title="并行实例"]')
    await oldFrame.locator('#counter').waitFor()
    await peerFrame.locator('#counter').waitFor()
    await waitFrameText(oldFrame, '#counter', '1')
    await waitFrameText(peerFrame, '#counter', '1')

    const releaseOld = api.holdNextPut('c')
    await oldFrame.locator('#counter').click()
    await waitFor(() => api.putCount('c') === 1)
    await mountFrames(page, [{ key: 'd', detail: peerDetail }, { key: 'e', detail: freshDetail }])
    await oldFrame.locator('#counter').waitFor({ state: 'detached' })
    const freshFrame = page.frameLocator('iframe[title="新实例"]')
    await freshFrame.locator('#counter').waitFor()
    await waitFrameText(freshFrame, '#counter', '1')

    releaseOld()
    await waitFor(() => api.apps.get('c').state.revision === 2)
    await page.waitForTimeout(300)
    await waitFrameText(freshFrame, '#counter', '1')
    await waitFrameText(freshFrame, '#ack', '')
    await waitFrameText(peerFrame, '#ack', '')
    assert.equal(api.putCount('e'), 0)
    assert.equal(api.putCount('d'), 0)

    const freshResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/e/versions/1/state') && response.request().method() === 'PUT')
    await freshFrame.locator('#counter').click()
    assert.equal((await freshResponse).status(), 200)
    await waitFrameText(freshFrame, '#ack', '已保存:r2')
    const peerResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/d/versions/1/state') && response.request().method() === 'PUT')
    await peerFrame.locator('#counter').click()
    assert.equal((await peerResponse).status(), 200)
    await waitFrameText(peerFrame, '#ack', '已保存:r2')
    assert.equal(api.putCount('c'), 1)
    assert.equal(api.putCount('d'), 1)
    assert.equal(api.putCount('e'), 1)
    await page.screenshot({ path: resolve(tmpdir(), `gui-frame-ack-${width}.png`) })
    await page.close()
    }

    // 4. 断网重试：保留待保存快照，手动重试成功。
    {
    const page = await freshPage()
    const api = createMockApi(page)
    api.setApp('f', { title: '离线实验', state: { revision: 1, last_seq: 0, snapshot: { n: 5 } } })
    await page.goto(origin + '/frame')
    await mountFrames(page, [{
      key: 'f',
      detail: detailFor('f', 1, '离线实验', APP_HTML, { revision: 1, last_seq: 0, snapshot: { n: 5 } }),
    }])
    const offlineFrame = page.frameLocator('iframe[title="离线实验"]')
    await offlineFrame.locator('#counter').waitFor()
    await waitFrameText(offlineFrame, '#counter', '5')
    api.abortNextPut('f')
    await offlineFrame.locator('#counter').click()
    await page.getByRole('alert').filter({ hasText: '状态未同步' }).waitFor()
    const retryButton = page.getByRole('button', { name: '重试同步' })
    await retryButton.waitFor()
    assert.equal(await page.getByRole('button', { name: '放弃本地修改并读取最新状态' }).count(), 0)
    const retryResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/f/versions/1/state') && response.request().method() === 'PUT')
    await retryButton.click()
    assert.equal((await retryResponse).status(), 200)
    await waitFrameText(offlineFrame, '#ack', '已保存:r2')
    assert.equal(await page.getByRole('alert').textContent(), '')
    assert.deepEqual(api.putBodies('f'), [
      { schema: 's', revision: 1, last_seq: 1, snapshot: { n: 6 } },
      { schema: 's', revision: 1, last_seq: 2, snapshot: { n: 6 } },
    ])
    await page.close()
    }

    // 5. 初始化保护、失焦与可见性保存、异常历史快照拒绝。
    {
    const page = await freshPage()
    const api = createMockApi(page)
    api.setApp('g', { title: '初始化保护', html: DEFAULT_EMIT_HTML, state: { revision: 1, last_seq: 0, snapshot: { n: 10 } } })
    api.setApp('h', { title: '异常历史' })
    await page.goto(origin + '/frame')
    await mountFrames(page, [{
      key: 'g',
      detail: detailFor('g', 1, '初始化保护', DEFAULT_EMIT_HTML, { revision: 1, last_seq: 0, snapshot: { n: 10 } }),
    }])
    const guarded = page.frameLocator('iframe[title="初始化保护"]')
    await guarded.locator('#counter').waitFor()
    await waitFrameText(guarded, '#counter', '10')
    await page.waitForTimeout(600)
    assert.equal(api.putCount('g'), 0)

    await page.evaluate(() => {
      const original = window.setTimeout
      window.setTimeout = function (callback, delay, ...args) {
        if (delay === 450) return 0
        return original.call(window, callback, delay, ...args)
      }
    })
    const blurResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/g/versions/1/state') && response.request().method() === 'PUT')
    await guarded.locator('#counter').click()
    await page.evaluate(() => window.dispatchEvent(new Event('blur')))
    assert.equal((await blurResponse).status(), 200)
    await waitFrameText(guarded, '#ack', '已保存:r2')
    assert.deepEqual(api.putBodies('g')[0], { schema: 's', revision: 1, last_seq: 1, snapshot: { n: 11 } })

    await page.evaluate(() => Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }))
    const visibleResponse = page.waitForResponse(response =>
      response.url().includes('/visual-apps/g/versions/1/state') && response.request().method() === 'PUT')
    await guarded.locator('#counter').click()
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    assert.equal((await visibleResponse).status(), 200)
    await waitFrameText(guarded, '#ack', '已保存:r3')
    assert.deepEqual(api.putBodies('g')[1], { schema: 's', revision: 2, last_seq: 2, snapshot: { n: 12 } })

    await mountFrames(page, [{
      key: 'h',
      detail: detailFor('h', 1, '异常历史', APP_HTML, { revision: 1, last_seq: 0, snapshot: { url: 'https://a.b' } }),
    }])
    await page.getByRole('alert').filter({ hasText: '历史状态格式不兼容' }).waitFor()
    assert.equal(await page.locator('iframe').count(), 0)
    assert.equal(api.putCount('h'), 0)
    await page.close()
    }

    assert.deepEqual(pageErrors, [], `${width} 页面异常`)
    console.log(width, '通过', tmpdir(), '已阻断外部请求', blockedExternal.length)
    await context.close()
  }
} finally {
  await browser?.close()
  await server.close()
}
