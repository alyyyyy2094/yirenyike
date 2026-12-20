import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer as createNetServer } from 'node:net'
import assert from 'node:assert/strict'

// 只使用手写静态夹具、模拟接口和独立 Chromium 上下文，不访问真实账号或外部服务。
const TOKEN_1 = 'x.eyJzdWIiOiIxIn0.x'
const TOKEN_2 = 'x.eyJzdWIiOiIyIn0.x'
const COUNTER_HTML = `<button id="counter">0</button><output id="ack"></output>
<script>
const counter=document.getElementById('counter'),ack=document.getElementById('ack')
counter.onclick=()=>{const n=Number(counter.textContent)+1;counter.textContent=String(n);LearningUI.stateChanged({n})}
LearningUI.on('restore',state=>{counter.textContent=String(state.n)})
LearningUI.on('saveAck',payload=>{ack.textContent='已保存:r'+payload.revision})
</script>`

function fixturePage(body) {
  return `<div id="app"></div>
<script>localStorage.token='${TOKEN_1}'</script>
<script type="module">
import { createApp, defineComponent, h } from 'vue'
import Lab from '/src/features/visual-apps/VisualLab.vue'
const Root=defineComponent({
  setup(){
    return ()=>h('div',{class:'fixture-root'},${body})
  },
})
createApp(Root).mount('#app')
</script>`
}

const LAB_BODY = `[
  h('div',{class:'md-card',id:'source'},'这是一段用于选区引用的资料原文。'),
  h(Lab,{kind:'material',id:'1'}),
]`

const MULTI_BODY = `[
  h('section',{class:'multi-item'},[
    h('div',{class:'md-card'},'资料一原文'),
    h(Lab,{kind:'material',id:'1'}),
  ]),
  h('section',{class:'multi-item'},[
    h('div',{class:'md-card'},'资料二原文'),
    h(Lab,{kind:'material',id:'2'}),
  ]),
]`

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

function deferred() {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function escapeRe(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function reply(route, options) {
  return route.fulfill(Object.assign({}, options, {
    headers: { 'cache-control': 'no-store', ...(options.headers || {}) },
  }))
}

function createMockApi(page) {
  let updated = 0
  let jobSeq = 0
  const apps = new Map()
  const requests = []
  const holds = new Map()
  const aborts = new Map()
  const fails = new Map()
  const lost = new Map()
  const jobSnapshots = new Map()
  const restores = new Map()
  let prefs = { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' }

  function addApp(id, options = {}) {
    const {
      title = `实验${id}`,
      source = { kind: 'material', id: '1' },
      versions = 1,
      html = COUNTER_HTML,
      stateFor = version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version } }),
      favorite = null,
      instruction = '',
    } = options
    const map = new Map()
    for (let version = 1; version <= versions; version += 1) {
      map.set(version, {
        version,
        parent: version > 1 ? version - 1 : null,
        title,
        instruction,
        artifact: { html, runtime_version: '2', state_schema: 's' },
        verification: { tested: ['计数'], checks: [], data_policy: 'illustrative' },
        created: updated * 100 + version,
        state: clone(stateFor(version)),
      })
    }
    const app = { id, source: { ...source }, title, head: versions, favorite, versions: map, updated: ++updated }
    apps.set(id, app)
    return app
  }

  function addVersion(id, { title, state, instruction } = {}) {
    const app = apps.get(id)
    assert.ok(app, `应用 ${id} 存在`)
    const base = app.versions.get(app.head)
    const version = app.head + 1
    app.head = version
    app.versions.set(version, {
      version,
      parent: base.version,
      title: title ?? base.title,
      instruction: instruction ?? base.instruction,
      artifact: clone(base.artifact),
      verification: clone(base.verification),
      created: updated * 100 + version,
      state: state ? clone(state) : clone(base.state),
    })
    app.updated = ++updated
    return app.versions.get(version)
  }

  function setVersionState(id, version, state) {
    const app = apps.get(id)
    assert.ok(app && app.versions.has(version), `状态目标 ${id}:${version} 存在`)
    app.versions.get(version).state = clone(state)
  }

  function summaryOf(app, version) {
    const v = app.versions.get(version)
    return {
      app_id: app.id,
      version: v.version,
      head_version: app.head,
      parent: v.parent,
      source: { ...app.source },
      title: v.title,
      instruction: v.instruction,
      favorite: app.favorite === v.version,
      verification: clone(v.verification),
      created: v.created,
    }
  }

  function detailOf(app, version) {
    const v = app.versions.get(version)
    return {
      ...summaryOf(app, version),
      artifact: clone(v.artifact),
      state: v.state ? clone(v.state) : null,
    }
  }

  function record(route, kind, extra = {}) {
    const req = route.request()
    const url = new URL(req.url())
    let body
    try { body = req.postData() ? JSON.parse(req.postData()) : undefined } catch { body = undefined }
    const entry = { kind, method: req.method(), path: url.pathname, query: Object.fromEntries(url.searchParams), body, ...extra }
    requests.push(entry)
    return entry
  }

  async function controlled(key, route) {
    const fail = fails.get(key)
    if (fail) {
      fails.delete(key)
      await reply(route, { status: fail.status, json: fail.body ?? { detail: '模拟失败' } })
      return true
    }
    const abortsLeft = aborts.get(key) || 0
    if (abortsLeft > 0) {
      if (abortsLeft <= 1) aborts.delete(key)
      else aborts.set(key, abortsLeft - 1)
      await route.abort('failed')
      return true
    }
    const hold = holds.get(key)
    if (hold) {
      holds.delete(key)
      await hold.promise
    }
    return false
  }

  page.route('**/api/**', async route => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname
    const method = req.method()

    if (path === '/api/visual-apps/preferences' && method === 'GET') {
      record(route, 'preferences')
      return reply(route, { json: prefs })
    }
    if (path === '/api/visual-apps/preferences' && method === 'PUT') {
      const entry = record(route, 'save-preferences')
      prefs = { ...prefs, ...(entry.body || {}) }
      return reply(route, { json: prefs })
    }
    if (path === '/api/visual-apps' && method === 'GET') {
      const favorite = url.searchParams.get('favorite') === 'true'
      const kind = favorite ? 'list-favorites' : 'list-source'
      const entry = record(route, kind)
      if (await controlled(favorite ? 'list:favorites' : 'list:source', route)) return
      const cursor = Number(url.searchParams.get('cursor') || 0)
      let list = [...apps.values()]
      if (favorite) {
        list = list.filter(app => app.favorite !== null)
      } else {
        const sourceKind = url.searchParams.get('kind') || ''
        const sourceId = url.searchParams.get('source_id') || ''
        if (sourceKind) list = list.filter(app => app.source.kind === sourceKind)
        if (sourceId) list = list.filter(app => app.source.id === sourceId)
      }
      list.sort((a, b) => b.updated - a.updated)
      const items = list.slice(cursor, cursor + 20).map(app => summaryOf(app, favorite ? app.favorite : app.head))
      return reply(route, { json: { items, cursor: list.length > cursor + 20 ? cursor + 20 : null } })
    }
    let match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
    if (match && method === 'GET') {
      const appId = decodeURIComponent(match[1])
      record(route, 'versions', { appId })
      if (await controlled(`versions:${appId}`, route)) return
      const app = apps.get(appId)
      if (!app) return reply(route, { status: 404, json: { detail: '应用不可用' } })
      const cursor = Number(url.searchParams.get('cursor') || 0)
      const all = [...app.versions.values()].sort((a, b) => b.version - a.version)
      const items = all.slice(cursor, cursor + 20).map(v => summaryOf(app, v.version))
      return reply(route, { json: { items, cursor: all.length > cursor + 20 ? cursor + 20 : null } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
    if (match && method === 'GET') {
      const appId = decodeURIComponent(match[1])
      const version = Number(match[2])
      record(route, 'detail', { appId, version })
      if (await controlled(`detail:${appId}:${version}`, route)) return
      const app = apps.get(appId)
      if (!app || !app.versions.has(version)) return reply(route, { status: 404, json: { detail: '版本不可用' } })
      return reply(route, { json: detailOf(app, version) })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
    if (match && method === 'PUT') {
      const appId = decodeURIComponent(match[1])
      const version = Number(match[2])
      const entry = record(route, 'state', { appId, version })
      if (await controlled(`state:${appId}:${version}`, route)) return
      const app = apps.get(appId)
      const current = app?.versions.get(version)
      if (!app || !current) return reply(route, { status: 404, json: { detail: '版本不可用' } })
      const body = entry.body
      const saved = current.state || {}
      if (body?.schema !== current.artifact.state_schema
        || body?.revision !== (saved.revision ?? 0)
        || body?.last_seq <= (saved.last_seq ?? -1)) {
        return reply(route, { status: 409, json: { detail: '请重新加载最新状态' } })
      }
      current.state = { schema: body.schema, revision: body.revision + 1, last_seq: body.last_seq, snapshot: clone(body.snapshot) }
      app.updated = ++updated
      return reply(route, { json: clone(current.state) })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/explain$/)
    if (match && method === 'POST') {
      const entry = record(route, 'explain', { appId: decodeURIComponent(match[1]), version: Number(match[2]) })
      return reply(route, { json: { answer: '示例解释', revision: entry.body?.revision ?? 0 } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/favorite$/)
    if (match && method === 'PUT') {
      const appId = decodeURIComponent(match[1])
      const entry = record(route, 'favorite', { appId })
      if (await controlled(`favorite:${appId}`, route)) return
      const app = apps.get(appId)
      const body = entry.body
      if (!app || !body || !app.versions.has(body.version)) {
        return reply(route, { status: 404, json: { detail: '版本不可用' } })
      }
      if (body.favorite) app.favorite = body.version
      else if (app.favorite === body.version) app.favorite = null
      app.updated = ++updated
      return reply(route, { json: { version: body.version, favorite: body.favorite } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/restore$/)
    if (match && method === 'POST') {
      const appId = decodeURIComponent(match[1])
      const entry = record(route, 'restore', { appId })
      if (await controlled(`restore:${appId}`, route)) return
      const lose = lost.get(`restore:${appId}`) === true
      if (lose) lost.delete(`restore:${appId}`)
      const app = apps.get(appId)
      const body = entry.body || {}
      if (!app) return reply(route, { status: 404, json: { detail: '应用不可用' } })
      const target = app.versions.get(body.target_version)
      if (!target) return reply(route, { status: 404, json: { detail: '版本不可用' } })
      const prior = restores.get(body.request_id)
      let resultVersion
      if (prior) {
        if (prior.parent !== target.version || prior.version !== body.expected_head + 1) {
          return reply(route, { status: 409, json: { detail: '请求冲突' } })
        }
        resultVersion = prior.version
      } else {
        if (app.head !== body.expected_head) {
          return reply(route, { status: 409, json: { detail: '版本已变化' } })
        }
        app.head += 1
        resultVersion = app.head
        app.versions.set(resultVersion, {
          version: resultVersion,
          parent: target.version,
          title: target.title,
          instruction: target.instruction,
          artifact: clone(target.artifact),
          verification: clone(target.verification),
          created: updated * 100 + resultVersion,
          state: clone(target.state),
        })
        restores.set(body.request_id, { parent: target.version, version: resultVersion })
        app.updated = ++updated
      }
      if (lose) return route.abort('failed')
      return reply(route, { json: detailOf(app, resultVersion) })
    }
    if (path === '/api/visual-apps/jobs' && method === 'POST') {
      const entry = record(route, 'jobs')
      const job_id = 'j' + (++jobSeq)
      const snapshot = { job_id, slots: [], status: 'ready', cursor: 0, sequence: 0, code: null, clarification: null, request: entry.body }
      jobSnapshots.set(job_id, snapshot)
      return reply(route, { status: 202, json: snapshot })
    }
    match = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)$/)
    if (match && method === 'GET') {
      const job_id = decodeURIComponent(match[1])
      record(route, 'job-status', { jobId: job_id })
      const snapshot = jobSnapshots.get(job_id) || { job_id, slots: [], status: 'ready', cursor: 0, sequence: 0, code: null, clarification: null }
      return reply(route, { json: snapshot })
    }
    return reply(route, { status: 404, json: { detail: '未模拟的接口' } })
  })

  return {
    apps,
    requests,
    addApp,
    addVersion,
    setVersionState,
    holdNext(key) {
      const gate = deferred()
      holds.set(key, gate)
      return () => gate.resolve()
    },
    abortNext(key) { aborts.set(key, (aborts.get(key) || 0) + 1) },
    failNext(key, status, body) { fails.set(key, { status, body }) },
    lostResponseNext(key) { lost.set(key, true) },
    get prefs() { return prefs },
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

function panelOf(page) {
  return page.getByRole('region', { name: '实验版本管理' })
}

function itemByVersion(page, panel, title, version) {
  return panel.locator('li').filter({
    has: page.locator('button.vc-open', { hasText: new RegExp(escapeRe(title) + ' · v' + version + '$') }),
  })
}

function articleByVersion(page, title, version) {
  return page.locator('article').filter({
    has: page.locator('strong', { hasText: new RegExp(escapeRe(title) + ' · v' + version + '$') }),
  })
}

function requestList(api, predicate) {
  return api.requests.filter(predicate)
}

async function openLab(page) {
  await page.goto(origin + '/lab')
  await page.getByRole('button', { name: '资料实验', exact: true }).click()
  const panel = panelOf(page)
  await panel.waitFor()
  return panel
}

function nextDialog(page, accept = true, check) {
  return new Promise(done => {
    page.once('dialog', async dialog => {
      try {
        if (check) check(dialog.message())
        if (accept) await dialog.accept()
        else await dialog.dismiss()
        done(dialog.message())
      } catch (error) {
        done(Promise.reject(error))
      }
    })
  })
}

async function assertNoOverflow(page, label) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)
  assert.equal(overflow, false, `${label}: 页面不应横向溢出`)
}

async function assertClickable(locator, label) {
  await locator.scrollIntoViewIfNeeded()
  const box = await locator.boundingBox()
  assert.ok(box && box.width > 0 && box.height > 0, `${label} 应有可见尺寸`)
  const ok = await locator.evaluate(el => {
    const r = el.getBoundingClientRect()
    const x = Math.min(innerWidth - 1, Math.max(0, r.left + r.width / 2))
    const y = Math.min(innerHeight - 1, Math.max(0, r.top + r.height / 2))
    const hit = document.elementFromPoint(x, y)
    return r.left >= -1 && r.right <= innerWidth + 1
      && !!hit && (hit === el || el.contains(hit) || hit.contains(el))
  })
  assert.ok(ok, `${label} 不应被遮挡或越界`)
}

async function assertNoPersistedHtml(page) {
  const dump = await page.evaluate(() => ({
    local: { ...localStorage },
    session: { ...sessionStorage },
  }))
  const text = JSON.stringify(dump)
  assert.ok(!/<script|snapshot|<div/i.test(text), '浏览器存储不应包含 HTML 或快照')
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

const cacheDir = mkdtempSync(join(tmpdir(), 'gui-w07b-vite-'))
const port = await freePort()
const server = await createServer({
  configFile: false,
  cacheDir,
  resolve: { alias: { '@': resolve('src') } },
  server: { host: '127.0.0.1', port, strictPort: true },
  plugins: [vue(), {
    name: 'fixture',
    configureServer(s) {
      s.middlewares.use(async (req, res, next) => {
        const path = (req.url || '').split('?')[0]
        if (path !== '/lab' && path !== '/multi') return next()
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml(path, fixturePage(path === '/multi' ? MULTI_BODY : LAB_BODY)))
      })
    },
  }],
})
await server.listen()
const origin = server.resolvedUrls.local[0].replace(/\/$/, '')
assert.ok(origin === `http://127.0.0.1:${port}`, '只使用本机随机端口')

const screenshots = []
async function shot(page, name, width) {
  const path = join(tmpdir(), `gui-w07b-${name}-${width}.png`)
  await page.screenshot({ path })
  screenshots.push(path)
}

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
      const page = await context.newPage()
      page.setDefaultTimeout(8000)
      page.on('pageerror', error => pageErrors.push(error.message))
      return page
    }

    // 1. 两个应用同版本号、列表与详情切换竞态、键盘操作。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('src-b', { title: '来源实验B', versions: 1 })
        api.addApp('src-a', { title: '来源实验A', versions: 1 })
        api.addApp('fav-c', { title: '收藏实验C', versions: 1, source: { kind: 'material', id: '999' }, favorite: 1 })
        const panel = await openLab(page)
        await panel.getByText('来源实验A', { exact: false }).waitFor()
        await panel.getByText('来源实验B', { exact: false }).waitFor()
        assert.equal(await panel.locator('li').count(), 2, '两个应用同版本号应分别显示')
        assert.equal(await itemByVersion(page, panel, '来源实验A', 1).count(), 1)
        assert.equal(await itemByVersion(page, panel, '来源实验B', 1).count(), 1)
        await assertNoOverflow(page, `${width} 来源列表`)

        const releaseA = api.holdNext('detail:src-a:1')
        await itemByVersion(page, panel, '来源实验A', 1).locator('button.vc-open').click()
        await waitFor(() => requestList(api, r => r.kind === 'detail' && r.appId === 'src-a').length === 1)
        await itemByVersion(page, panel, '来源实验B', 1).locator('button.vc-open').click()
        const articleB = articleByVersion(page, '来源实验B', 1)
        await articleB.waitFor()
        await waitFrameText(articleB.frameLocator('iframe'), '#counter', '1')
        releaseA()
        await page.waitForTimeout(250)
        assert.equal(await articleByVersion(page, '来源实验A', 1).count(), 0, '迟到的详情不应覆盖当前选择')
        assert.equal(await articleB.count(), 1)
        assert.equal(await page.locator('article').count(), 1)

        const releaseFav = api.holdNext('list:favorites')
        await page.getByRole('button', { name: '全部收藏' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'list-favorites').length === 1)
        await page.getByRole('button', { name: '本条历史' }).click()
        await panel.getByText('来源实验A', { exact: false }).waitFor()
        assert.match(await panel.locator('.vc-title').textContent(), /本条历史/)
        releaseFav()
        await page.waitForTimeout(250)
        assert.equal(await panel.getByText('收藏实验C', { exact: false }).count(), 0, '迟到的收藏列表不应覆盖当前来源列表')
        assert.equal(await panel.getByText('来源实验A', { exact: false }).count() > 0, true)
        const sourceReq = requestList(api, r => r.kind === 'list-source').at(-1)
        assert.deepEqual(sourceReq.query, { kind: 'material', source_id: '1', cursor: '0' })
        const favReq = requestList(api, r => r.kind === 'list-favorites').at(-1)
        assert.deepEqual(favReq.query, { favorite: 'true', cursor: '0' })

        // 键盘打开当前列表第一项，并核对当前查看标记。
        const firstOpen = itemByVersion(page, panel, '来源实验A', 1).locator('button.vc-open')
        await firstOpen.focus()
        await page.keyboard.press('Enter')
        const articleA = articleByVersion(page, '来源实验A', 1)
        await articleA.waitFor()
        await waitFrameText(articleA.frameLocator('iframe'), '#counter', '1')
        assert.equal(await itemByVersion(page, panel, '来源实验A', 1).locator('button.vc-open').getAttribute('aria-current'), 'true')
        assert.equal(await itemByVersion(page, panel, '来源实验A', 1).getByText('当前查看').count(), 1)
        await assertNoOverflow(page, `${width} 详情与列表`)
        await assertNoPersistedHtml(page)
        await shot(page, 'race', width)
      } finally { await page.close() }
    }

    // 2. 同应用多版本、分页去重、收藏转移/回滚、列表与详情失败重试。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('multi', { title: '多版本实验', versions: 22 })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '多版本实验', 22).waitFor()
        await itemByVersion(page, panel, '多版本实验', 22).locator('button.vc-open').click()
        const article22 = articleByVersion(page, '多版本实验', 22)
        await article22.waitFor()
        await waitFrameText(article22.frameLocator('iframe'), '#counter', '22')
        assert.equal(await article22.getByText('最新 v22').count() > 0, true)

        await article22.getByRole('button', { name: '各版记录' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'versions' && r.appId === 'multi').length === 1)
        await waitFor(async () => (await panel.locator('li').count()) === 20)
        assert.match(await panel.locator('.vc-title').textContent(), /各版记录 · 多版本实验/)
        assert.equal(await panel.getByRole('button', { name: '更多' }).count(), 1)
        assert.equal(await itemByVersion(page, panel, '多版本实验', 1).count(), 0)
        await panel.getByRole('button', { name: '更多' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'versions' && r.appId === 'multi').length === 2)
        await waitFor(async () => (await panel.locator('li').count()) === 22)
        const versionsShown = await panel.locator('li button.vc-open').allTextContents()
        assert.equal(new Set(versionsShown).size, 22, '版本历史分页不应重复')
        assert.equal(requestList(api, r => r.kind === 'versions' && r.appId === 'multi').at(-1).query.cursor, '20')
        assert.equal(await itemByVersion(page, panel, '多版本实验', 22).getByText('最新', { exact: true }).count(), 1)
        assert.equal(await itemByVersion(page, panel, '多版本实验', 21).getByText('历史', { exact: true }).count(), 1)
        assert.equal(await itemByVersion(page, panel, '多版本实验', 22).getByText('当前查看').count(), 1)

        await itemByVersion(page, panel, '多版本实验', 1).locator('button.vc-open').click()
        const article1 = articleByVersion(page, '多版本实验', 1)
        await article1.waitFor()
        await waitFrameText(article1.frameLocator('iframe'), '#counter', '1')
        assert.equal(await page.locator('article').count(), 1, '同应用切换版本应替换旧实例')
        assert.equal(await page.locator('iframe').count(), 1)
        assert.equal(await article1.getByText('当前查看 v1').count() > 0, true)
        assert.equal(await article1.getByRole('button', { name: '恢复为新版' }).count(), 1)
        const frame1 = article1.frameLocator('iframe')
        const stateResponse = page.waitForResponse(r => r.url().includes('/visual-apps/multi/versions/1/state') && r.request().method() === 'PUT')
        await frame1.locator('#counter').click()
        assert.equal((await stateResponse).status(), 200)
        await waitFrameText(frame1, '#ack', '已保存:r2')

        const stateIndex = api.requests.length
        await itemByVersion(page, panel, '多版本实验', 22).locator('button.vc-open').click()
        const articleHead = articleByVersion(page, '多版本实验', 22)
        await articleHead.waitFor()
        await waitFor(() => api.requests.slice(stateIndex).some(r => r.kind === 'detail' && r.appId === 'multi' && r.version === 22))
        await waitFrameText(articleHead.frameLocator('iframe'), '#counter', '22')

        // 收藏转移：一个应用只保留一个收藏版本。
        const v5 = itemByVersion(page, panel, '多版本实验', 5)
        await v5.getByRole('button', { name: '收藏', exact: true }).click()
        await waitFor(() => requestList(api, r => r.kind === 'favorite' && r.appId === 'multi').length === 1)
        assert.deepEqual(requestList(api, r => r.kind === 'favorite' && r.appId === 'multi')[0].body, { version: 5, favorite: true })
        await waitFor(async () => (await v5.getByText('已收藏').count()) === 1)
        const v7 = itemByVersion(page, panel, '多版本实验', 7)
        await v7.getByRole('button', { name: '收藏', exact: true }).click()
        await waitFor(() => requestList(api, r => r.kind === 'favorite' && r.appId === 'multi').length === 2)
        await waitFor(async () => (await v7.getByText('已收藏').count()) === 1)
        assert.equal(await v5.getByText('已收藏').count(), 0, '收藏转移后旧版本不应仍标记已收藏')
        assert.deepEqual(requestList(api, r => r.kind === 'favorite' && r.appId === 'multi')[1].body, { version: 7, favorite: true })

        await page.getByRole('button', { name: '全部收藏' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'list-favorites').length === 1)
        await waitFor(async () => (await panel.locator('li').count()) === 1)
        assert.equal(await itemByVersion(page, panel, '多版本实验', 7).getByText('已收藏').count(), 1)
        const favItem = itemByVersion(page, panel, '多版本实验', 7)
        api.abortNext('favorite:multi')
        await favItem.getByRole('button', { name: '取消收藏' }).click()
        await page.getByRole('alert').filter({ hasText: '已恢复原状态' }).waitFor()
        await waitFor(async () => (await itemByVersion(page, panel, '多版本实验', 7).getByText('已收藏').count()) === 1)
        assert.equal(api.apps.get('multi').favorite, 7, '失败收藏应回滚且服务端未变')
        await itemByVersion(page, panel, '多版本实验', 7).getByRole('button', { name: '取消收藏' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'favorite' && r.appId === 'multi').length === 4)
        await panel.getByText('还没有收藏的实验版本。').waitFor()

        // 列表失败重试。
        api.abortNext('list:favorites')
        await page.getByRole('button', { name: '全部收藏' }).click()
        await panel.getByRole('button', { name: '重试加载' }).waitFor()
        assert.match(await panel.locator('.vc-error').textContent(), /加载实验列表失败/)
        await panel.getByRole('button', { name: '重试加载' }).click()
        await panel.getByText('还没有收藏的实验版本。').waitFor()

        // 详情加载失败重试。
        await page.getByRole('button', { name: '本条历史' }).click()
        await itemByVersion(page, panel, '多版本实验', 22).waitFor()
        await page.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 20)
        api.abortNext('detail:multi:3')
        await itemByVersion(page, panel, '多版本实验', 3).locator('button.vc-open').click()
        await page.getByRole('button', { name: '重试打开' }).waitFor()
        await page.getByRole('alert').filter({ hasText: '已保留当前画面' }).waitFor()
        await page.getByRole('button', { name: '重试打开' }).click()
        const article3 = articleByVersion(page, '多版本实验', 3)
        await article3.waitFor()
        await waitFrameText(article3.frameLocator('iframe'), '#counter', '3')

        // 收藏 403 清理失效结果。
        api.failNext('favorite:multi', 403, { detail: '无权访问' })
        await article3.getByRole('button', { name: '收藏', exact: true }).click()
        await page.getByRole('alert').filter({ hasText: '无权访问' }).waitFor()
        await waitFor(async () => (await page.locator('article').count()) === 0)
        await waitFor(async () => (await panel.locator('li').count()) === 0)
        assert.equal(await panel.getByRole('button', { name: '更多' }).count(), 0, '失效清理后不应残留分页按钮')
        assert.equal(await page.locator('iframe').count(), 0)
        await assertNoOverflow(page, `${width} 多版本`)
        await shot(page, 'versions', width)
      } finally { await page.close() }
    }

    // 3. 资料选区、历史另存、跨来源收藏、同页多实例与布局。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('hist', {
          title: '历史实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version * 10 } }),
        })
        api.addApp('peer', {
          title: '并行实验', versions: 1,
          stateFor: () => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: 5 } }),
        })
        api.addApp('foreign', {
          title: '跨来源收藏', versions: 1, favorite: 1,
          source: { kind: 'material', id: '999' },
        })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '历史实验', 2).waitFor()

        // 资料选区引用与相邻 .md-card 校验。
        await page.evaluate(() => {
          const source = document.querySelector('.md-card')
          const range = document.createRange()
          range.selectNodeContents(source)
          const selection = window.getSelection()
          selection.removeAllRanges()
          selection.addRange(range)
        })
        await page.getByRole('button', { name: '引用所选原文' }).click()
        const chip = page.getByRole('button', { name: /×/ })
        await chip.waitFor()
        assert.match(await chip.textContent(), /这是一段用于选区引用的资料原文/)
        await chip.click()
        await waitFor(async () => (await page.getByRole('button', { name: /×/ }).count()) === 0)
        await page.evaluate(() => {
          const target = document.querySelector('.lab > button')
          const range = document.createRange()
          range.selectNodeContents(target)
          const selection = window.getSelection()
          selection.removeAllRanges()
          selection.addRange(range)
        })
        await page.getByRole('button', { name: '引用所选原文' }).click()
        await page.getByRole('alert').filter({ hasText: '请仅在当前资料原文中选择文字' }).waitFor()

        // 查看旧版本并基于旧版另存新分支。
        await itemByVersion(page, panel, '历史实验', 2).locator('button.vc-open').click()
        const headArticle = articleByVersion(page, '历史实验', 2)
        await headArticle.waitFor()
        await waitFrameText(headArticle.frameLocator('iframe'), '#counter', '20')
        await headArticle.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '历史实验', 1).locator('button.vc-open').click()
        const oldArticle = articleByVersion(page, '历史实验', 1)
        await oldArticle.waitFor()
        const oldFrame = oldArticle.frameLocator('iframe')
        await waitFrameText(oldFrame, '#counter', '10')
        const saveOld = page.waitForResponse(r => r.url().includes('/visual-apps/hist/versions/1/state') && r.request().method() === 'PUT')
        await oldFrame.locator('#counter').click()
        assert.equal((await saveOld).status(), 200)
        await waitFrameText(oldFrame, '#ack', '已保存:r2')
        await page.getByLabel('实验要求').fill('基于旧版添加计数按钮')
        const branchButton = page.getByRole('button', { name: '基于旧版新建分支' })
        assert.equal(await branchButton.isDisabled(), false)
        const beforeJobs = api.requests.length
        await branchButton.click()
        await waitFor(() => requestList(api, r => r.kind === 'jobs').length === 1)
        const job = requestList(api, r => r.kind === 'jobs')[0]
        assert.equal(job.body.mode, 'edit')
        assert.equal(job.body.app_id, 'hist')
        assert.equal(job.body.base_version, 1)
        assert.equal(job.body.force_new, true)
        assert.equal(job.body.instruction, '基于旧版添加计数按钮')
        assert.deepEqual(job.body.source, { kind: 'material', id: '1' })
        assert.equal(typeof job.body.request_id, 'string')
        const stateIdx = api.requests.findIndex(r => r.kind === 'state' && r.appId === 'hist' && r.version === 1)
        const jobIdx = api.requests.indexOf(job)
        assert.ok(stateIdx >= 0 && stateIdx < jobIdx, '另存前应先保存旧版本状态')
        assert.ok(api.requests.length > beforeJobs)
        const savedOld = api.requests.filter(r => r.kind === 'state' && r.appId === 'hist' && r.version === 1).at(-1)
        assert.equal(job.body.state_revision, savedOld.body.revision + 1)
        await page.getByRole('status').filter({ hasText: '已完成' }).waitFor()

        // 跨来源收藏仅查看，不提供当前来源编辑入口。
        await page.getByRole('button', { name: '全部收藏' }).click()
        await itemByVersion(page, panel, '跨来源收藏', 1).waitFor()
        assert.equal(await itemByVersion(page, panel, '跨来源收藏', 1).getByRole('button', { name: '恢复为新版' }).count(), 0)
        await itemByVersion(page, panel, '跨来源收藏', 1).locator('button.vc-open').click()
        const foreignArticle = articleByVersion(page, '跨来源收藏', 1)
        await foreignArticle.waitFor()
        await foreignArticle.getByText('其他来源的收藏，仅在此查看').waitFor()
        assert.equal(await foreignArticle.getByRole('button', { name: '选中此实验' }).count(), 0)
        assert.equal(await foreignArticle.getByRole('button', { name: '恢复为新版' }).count(), 0)
        assert.equal(await foreignArticle.getByRole('button', { name: '基于旧版新建分支' }).count(), 0)

        // 同页多实例：历史实验 v1 与并行实验 v1 各自独立保存。
        await page.getByRole('button', { name: '本条历史' }).click()
        await itemByVersion(page, panel, '并行实验', 1).waitFor()
        await itemByVersion(page, panel, '并行实验', 1).locator('button.vc-open').click()
        const peerArticle = articleByVersion(page, '并行实验', 1)
        await peerArticle.waitFor()
        await waitFrameText(peerArticle.frameLocator('iframe'), '#counter', '5')
        assert.equal(await page.locator('article').count(), 3)
        assert.equal(await page.locator('iframe').count(), 3)
        const peerFrame = peerArticle.frameLocator('iframe')
        const histFrame = oldArticle.frameLocator('iframe')
        const peerSave = page.waitForResponse(r => r.url().includes('/visual-apps/peer/versions/1/state') && r.request().method() === 'PUT')
        await peerFrame.locator('#counter').click()
        assert.equal((await peerSave).status(), 200)
        await waitFrameText(peerFrame, '#ack', '已保存:r2')
        assert.equal(await peerFrame.locator('#counter').textContent(), '6')
        assert.equal(await histFrame.locator('#counter').textContent(), '11')
        const histSave = page.waitForResponse(r => r.url().includes('/visual-apps/hist/versions/1/state') && r.request().method() === 'PUT')
        await histFrame.locator('#counter').click()
        assert.equal((await histSave).status(), 200)
        await waitFrameText(histFrame, '#ack', '已保存:r3')
        assert.equal(await histFrame.locator('#counter').textContent(), '12')
        assert.equal(await peerFrame.locator('#counter').textContent(), '6')

        // 布局：分栏、全屏与关键控件可达。
        await page.getByRole('button', { name: '分栏' }).click()
        await waitFor(async () => (await page.locator('.lab.split').count()) === 1)
        await assertNoOverflow(page, `${width} 分栏`)
        await assertClickable(page.getByRole('button', { name: '内嵌' }), `${width} 内嵌按钮`)
        await assertClickable(itemByVersion(page, panel, '历史实验', 2).locator('button.vc-open'), `${width} 分栏列表项`)
        await assertClickable(oldArticle.getByRole('button', { name: '恢复为新版' }), `${width} 分栏内滚动可达`)
        await shot(page, 'split', width)
        await page.getByRole('button', { name: '内嵌' }).click()
        await page.getByRole('button', { name: '切换全屏' }).click()
        await page.waitForTimeout(200)
        await assertNoOverflow(page, `${width} 全屏`)
        await page.evaluate(async () => { if (document.fullscreenElement) await document.exitFullscreen() })
        await page.waitForTimeout(100)
        await assertNoOverflow(page, `${width} 历史另存`)
        await assertNoPersistedHtml(page)
        await shot(page, 'history', width)
      } finally { await page.close() }
    }

    // 4. 恢复成功与 409 刷新后重新确认。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('restok', {
          title: '恢复成功实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version * 10 } }),
        })
        api.addApp('revconf', {
          title: '版本冲突实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version } }),
        })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '恢复成功实验', 2).waitFor()
        await itemByVersion(page, panel, '恢复成功实验', 2).locator('button.vc-open').click()
        const headArticle = articleByVersion(page, '恢复成功实验', 2)
        await headArticle.waitFor()
        await waitFrameText(headArticle.frameLocator('iframe'), '#counter', '20')
        await headArticle.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '恢复成功实验', 1).locator('button.vc-open').click()
        const oldArticle = articleByVersion(page, '恢复成功实验', 1)
        await oldArticle.waitFor()
        await waitFrameText(oldArticle.frameLocator('iframe'), '#counter', '10')

        const cancelDialog = nextDialog(page, false, message => assert.match(message, /保留/))
        await oldArticle.getByRole('button', { name: '恢复为新版' }).click()
        await cancelDialog
        assert.equal(requestList(api, r => r.kind === 'restore' && r.appId === 'restok').length, 0, '取消确认不应发送恢复')
        const dialog1 = nextDialog(page, true, message => assert.match(message, /保留/))
        await oldArticle.getByRole('button', { name: '恢复为新版' }).click()
        await dialog1
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'restok').length === 1)
        const restoreReq = requestList(api, r => r.kind === 'restore' && r.appId === 'restok')[0]
        assert.equal(restoreReq.body.target_version, 1)
        assert.equal(restoreReq.body.expected_head, 2)
        assert.equal(typeof restoreReq.body.request_id, 'string')
        const restoredArticle = articleByVersion(page, '恢复成功实验', 3)
        await restoredArticle.waitFor()
        await waitFrameText(restoredArticle.frameLocator('iframe'), '#counter', '10')
        await page.getByRole('status').filter({ hasText: '已将 v1 恢复为新版 v3，历史版本已保留' }).waitFor()
        await itemByVersion(page, panel, '恢复成功实验', 3).waitFor()
        await itemByVersion(page, panel, '恢复成功实验', 1).waitFor()
        assert.equal(await restoredArticle.getByRole('button', { name: '恢复为新版' }).count(), 0)

        // 409：刷新版本后重新确认，第二次使用新头与新请求号。
        await page.getByRole('button', { name: '本条历史' }).click()
        await itemByVersion(page, panel, '版本冲突实验', 2).waitFor()
        await itemByVersion(page, panel, '版本冲突实验', 2).locator('button.vc-open').click()
        const conflictHead = articleByVersion(page, '版本冲突实验', 2)
        await conflictHead.waitFor()
        await conflictHead.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '版本冲突实验', 1).locator('button.vc-open').click()
        const conflictOld = articleByVersion(page, '版本冲突实验', 1)
        await conflictOld.waitFor()
        await waitFrameText(conflictOld.frameLocator('iframe'), '#counter', '1')
        api.addVersion('revconf', { state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 3 } } })
        const dialog2 = nextDialog(page, true, message => assert.match(message, /保留/))
        await conflictOld.getByRole('button', { name: '恢复为新版' }).click()
        await dialog2
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'revconf').length === 1)
        const first409 = requestList(api, r => r.kind === 'restore' && r.appId === 'revconf')[0]
        assert.equal(first409.body.expected_head, 2)
        await page.getByRole('alert').filter({ hasText: '重新确认恢复' }).waitFor()
        assert.equal(await page.getByRole('button', { name: '重试恢复' }).count(), 0)
        await itemByVersion(page, panel, '版本冲突实验', 3).waitFor()
        await conflictOld.getByText('最新 v3').waitFor()
        const dialog3 = nextDialog(page, true, message => assert.match(message, /保留/))
        await conflictOld.getByRole('button', { name: '恢复为新版' }).click()
        await dialog3
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'revconf').length === 2)
        const second = requestList(api, r => r.kind === 'restore' && r.appId === 'revconf')[1]
        assert.equal(second.body.expected_head, 3)
        assert.equal(second.body.target_version, 1)
        assert.notEqual(second.body.request_id, first409.body.request_id)
        const restoredConflict = articleByVersion(page, '版本冲突实验', 4)
        await restoredConflict.waitFor()
        assert.equal(api.apps.get('revconf').head, 4)
        await assertNoOverflow(page, `${width} 恢复`)
        await shot(page, 'restore', width)
      } finally { await page.close() }
    }

    // 5. 冲突阻断、未保存重试、恢复结果丢失后的幂等重试、404 清理。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('block', {
          title: '冲突阻断实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version === 1 ? 5 : 20 } }),
        })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '冲突阻断实验', 2).locator('button.vc-open').click()
        const head = articleByVersion(page, '冲突阻断实验', 2)
        await head.waitFor()
        await head.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '冲突阻断实验', 1).locator('button.vc-open').click()
        const old = articleByVersion(page, '冲突阻断实验', 1)
        await old.waitFor()
        const frame = old.frameLocator('iframe')
        await waitFrameText(frame, '#counter', '5')
        api.setVersionState('block', 1, { schema: 's', revision: 2, last_seq: 5, snapshot: { n: 50 } })
        const conflictPut = page.waitForResponse(r => r.url().includes('/visual-apps/block/versions/1/state') && r.request().method() === 'PUT')
        await frame.locator('#counter').click()
        assert.equal((await conflictPut).status(), 409)
        await old.getByText('状态已在其他操作中更新').waitFor()
        assert.equal(await frame.locator('#counter').textContent(), '6')
        const beforeRestore = requestList(api, r => r.kind === 'restore').length
        let conflictDialog = false
        const unexpectedDialog = async dialog => { conflictDialog = true; await dialog.dismiss() }
        page.on('dialog', unexpectedDialog)
        await old.getByRole('button', { name: '恢复为新版' }).click()
        await page.getByRole('alert').filter({ hasText: '已保留当前画面' }).waitFor()
        page.off('dialog', unexpectedDialog)
        assert.equal(conflictDialog, false, '状态冲突应在确认恢复前阻断')
        assert.equal(requestList(api, r => r.kind === 'restore').length, beforeRestore, '状态冲突时不应发送恢复请求')
        assert.equal(await frame.locator('#counter').textContent(), '6')
        await old.getByText('状态已在其他操作中更新').waitFor()
        const detailBefore = requestList(api, r => r.kind === 'detail' && r.appId === 'block' && r.version === 2).length
        await itemByVersion(page, panel, '冲突阻断实验', 2).locator('button.vc-open').click()
        await page.waitForTimeout(200)
        assert.equal(requestList(api, r => r.kind === 'detail' && r.appId === 'block' && r.version === 2).length, detailBefore)
        assert.equal(await articleByVersion(page, '冲突阻断实验', 1).count(), 1)
        assert.equal(await frame.locator('#counter').textContent(), '6')
        // 冲突解决后再恢复。
        const recoverDialog = nextDialog(page, true, message => assert.match(message, /放弃本地修改/))
        await old.getByRole('button', { name: '放弃本地修改并读取最新状态' }).click()
        await recoverDialog
        await waitFrameText(frame, '#counter', '50')
        const restoreDialog = nextDialog(page, true, message => assert.match(message, /保留/))
        await old.getByRole('button', { name: '恢复为新版' }).click()
        await restoreDialog
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'block').length === 1)
        const restored = articleByVersion(page, '冲突阻断实验', 3)
        await restored.waitFor()
        await waitFrameText(restored.frameLocator('iframe'), '#counter', '50')
        await assertNoOverflow(page, `${width} 冲突恢复`)
      } finally { await page.close() }
    }
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('off', {
          title: '离线实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version === 1 ? 3 : 30 } }),
        })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '离线实验', 2).locator('button.vc-open').click()
        const head = articleByVersion(page, '离线实验', 2)
        await head.waitFor()
        await head.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '离线实验', 1).locator('button.vc-open').click()
        const old = articleByVersion(page, '离线实验', 1)
        await old.waitFor()
        const frame = old.frameLocator('iframe')
        await waitFrameText(frame, '#counter', '3')
        api.abortNext('state:off:1')
        api.abortNext('state:off:1')
        await frame.locator('#counter').click()
        await old.getByText('状态未同步').waitFor()
        assert.equal(await frame.locator('#counter').textContent(), '4')
        const detailBefore = requestList(api, r => r.kind === 'detail' && r.appId === 'off' && r.version === 2).length
        await itemByVersion(page, panel, '离线实验', 2).locator('button.vc-open').click()
        await page.getByRole('alert').filter({ hasText: '已保留当前画面' }).waitFor()
        assert.equal(requestList(api, r => r.kind === 'detail' && r.appId === 'off' && r.version === 2).length, detailBefore)
        assert.equal(await frame.locator('#counter').textContent(), '4')
        const retrySave = page.waitForResponse(r => r.url().includes('/visual-apps/off/versions/1/state') && r.request().method() === 'PUT')
        await old.getByRole('button', { name: '重试同步' }).click()
        assert.equal((await retrySave).status(), 200)
        await waitFrameText(frame, '#ack', '已保存:r2')
        await itemByVersion(page, panel, '离线实验', 2).locator('button.vc-open').click()
        const switched = articleByVersion(page, '离线实验', 2)
        await switched.waitFor()
        await waitFrameText(switched.frameLocator('iframe'), '#counter', '30')
      } finally { await page.close() }
    }
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('retryapp', {
          title: '恢复重试实验', versions: 2,
          stateFor: version => ({ schema: 's', revision: 1, last_seq: 0, snapshot: { n: version * 10 } }),
        })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '恢复重试实验', 2).locator('button.vc-open').click()
        const head = articleByVersion(page, '恢复重试实验', 2)
        await head.waitFor()
        await head.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '恢复重试实验', 1).locator('button.vc-open').click()
        const old = articleByVersion(page, '恢复重试实验', 1)
        await old.waitFor()
        await waitFrameText(old.frameLocator('iframe'), '#counter', '10')
        api.lostResponseNext('restore:retryapp')
        const dialog = nextDialog(page, true, message => assert.match(message, /保留/))
        await old.getByRole('button', { name: '恢复为新版' }).click()
        await dialog
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'retryapp').length === 1)
        const first = requestList(api, r => r.kind === 'restore' && r.appId === 'retryapp')[0]
        await page.getByRole('button', { name: '重试恢复' }).waitFor()
        assert.equal(api.apps.get('retryapp').head, 3, '首次恢复已在服务端成功创建版本')
        assert.equal(await old.count(), 1)
        assert.equal(await old.frameLocator('iframe').locator('#counter').textContent(), '10')
        const retryCount = api.requests.length
        await page.getByRole('button', { name: '重试恢复' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'restore' && r.appId === 'retryapp').length === 2)
        const second = requestList(api, r => r.kind === 'restore' && r.appId === 'retryapp')[1]
        assert.deepEqual(second.body, first.body, '网络重试应沿用同一 request_id 与参数')
        assert.equal(api.apps.get('retryapp').head, 3, '幂等重试不应重复创建版本')
        assert.equal(api.apps.get('retryapp').versions.size, 3)
        const restored = articleByVersion(page, '恢复重试实验', 3)
        await restored.waitFor()
        await waitFrameText(restored.frameLocator('iframe'), '#counter', '10')
        assert.equal(await page.getByRole('button', { name: '重试恢复' }).count(), 0)
        assert.ok(api.requests.length > retryCount)
        await shot(page, 'restore-retry', width)
      } finally { await page.close() }
    }
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('gone', { title: '失效恢复实验', versions: 2 })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '失效恢复实验', 2).locator('button.vc-open').click()
        const head = articleByVersion(page, '失效恢复实验', 2)
        await head.waitFor()
        await head.getByRole('button', { name: '各版记录' }).click()
        await waitFor(async () => (await panel.locator('li').count()) === 2)
        await itemByVersion(page, panel, '失效恢复实验', 1).locator('button.vc-open').click()
        const old = articleByVersion(page, '失效恢复实验', 1)
        await old.waitFor()
        api.failNext('restore:gone', 404, { detail: '应用不可用' })
        const dialog = nextDialog(page, true, message => assert.match(message, /保留/))
        await old.getByRole('button', { name: '恢复为新版' }).click()
        await dialog
        await page.getByRole('alert').filter({ hasText: '相关结果已清理' }).waitFor()
        await waitFor(async () => (await page.locator('article').count()) === 0)
        await waitFor(async () => (await panel.locator('li').count()) === 0)
        assert.equal(await page.locator('iframe').count(), 0)
        await panel.getByText('该应用暂无版本记录。').waitFor()
        await assertNoOverflow(page, `${width} 失效清理`)
      } finally { await page.close() }
    }

    // 5b. 列表 403/404 清理已打开的失效结果，且不再显示多余分页按钮。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('listgone', { title: '列表失效实验', versions: 1 })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '列表失效实验', 1).locator('button.vc-open').click()
        const article = articleByVersion(page, '列表失效实验', 1)
        await article.waitFor()
        await waitFrameText(article.frameLocator('iframe'), '#counter', '1')
        api.failNext('list:favorites', 404, { detail: '来源不可用' })
        await page.getByRole('button', { name: '全部收藏' }).click()
        await panel.locator('.vc-error').filter({ hasText: '相关结果已清理' }).waitFor()
        await waitFor(async () => (await page.locator('article').count()) === 0)
        assert.equal(await page.locator('iframe').count(), 0)
        await assertNoOverflow(page, `${width} 列表失效清理`)
      } finally { await page.close() }
    }

    // 6. 切账号清理并拒绝迟到写回。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('acct', { title: '账号隔离实验', versions: 1 })
        const panel = await openLab(page)
        await itemByVersion(page, panel, '账号隔离实验', 1).locator('button.vc-open').click()
        const article = articleByVersion(page, '账号隔离实验', 1)
        await article.waitFor()
        await waitFrameText(article.frameLocator('iframe'), '#counter', '1')
        const releaseState = api.holdNext('state:acct:1')
        const releaseList = api.holdNext('list:favorites')
        await article.frameLocator('iframe').locator('#counter').click()
        await waitFor(() => requestList(api, r => r.kind === 'state' && r.appId === 'acct').length === 1)
        await page.getByRole('button', { name: '全部收藏' }).click()
        await waitFor(() => requestList(api, r => r.kind === 'list-favorites').length === 1)
        await page.evaluate((nextToken) => {
          localStorage.setItem('token', nextToken)
          window.dispatchEvent(new StorageEvent('storage', { key: 'token', newValue: nextToken }))
        }, TOKEN_2)
        await waitFor(async () => (await page.locator('article').count()) === 0)
        assert.equal(await page.locator('iframe').count(), 0)
        assert.equal(await panelOf(page).count(), 0)
        assert.equal(await page.getByRole('button', { name: '资料实验', exact: true }).count(), 1)
        releaseState()
        releaseList()
        await page.waitForTimeout(300)
        assert.equal(await page.locator('article').count(), 0)
        assert.equal(await page.locator('iframe').count(), 0)
        await page.getByRole('button', { name: '资料实验', exact: true }).click()
        await page.waitForTimeout(150)
        assert.equal(await panelOf(page).count(), 0, '切账号后不可重新展开旧账号列表')
        await assertNoPersistedHtml(page)
        await shot(page, 'account', width)
      } finally { await page.close() }
    }

    // 7. 两个 VisualLab 组件实例隔离与相邻选区。
    {
      const page = await freshPage()
      try {
        const api = createMockApi(page)
        api.addApp('m1', { title: '实例一实验', versions: 1, source: { kind: 'material', id: '1' } })
        api.addApp('m2', { title: '实例二实验', versions: 1, source: { kind: 'material', id: '2' } })
        await page.goto(origin + '/multi')
        const lab1 = page.locator('.multi-item').nth(0)
        const lab2 = page.locator('.multi-item').nth(1)
        await lab1.getByRole('button', { name: '资料实验', exact: true }).click()
        await lab2.getByRole('button', { name: '资料实验', exact: true }).click()
        const panel1 = lab1.getByRole('region', { name: '实验版本管理' })
        const panel2 = lab2.getByRole('region', { name: '实验版本管理' })
        await panel1.getByText('实例一实验').waitFor()
        await panel2.getByText('实例二实验').waitFor()
        assert.equal(await panel1.getByText('实例二实验').count(), 0)
        assert.equal(await panel2.getByText('实例一实验').count(), 0)
        assert.deepEqual(requestList(api, r => r.kind === 'list-source').map(r => r.query.source_id).sort(), ['1', '2'])
        await lab1.evaluate(el => {
          const source = el.querySelector('.md-card')
          const range = document.createRange()
          range.selectNodeContents(source)
          const selection = window.getSelection()
          selection.removeAllRanges()
          selection.addRange(range)
        })
        await lab1.getByRole('button', { name: '引用所选原文' }).click()
        await lab1.getByRole('button', { name: /×/ }).waitFor()
        assert.equal(await lab2.getByRole('button', { name: /×/ }).count(), 0)
        await assertNoOverflow(page, `${width} 多组件`)
        await shot(page, 'multi-lab', width)
      } finally { await page.close() }
    }

    assert.deepEqual(pageErrors, [], `${width} 页面异常`)
    console.log(width, '通过', '已阻断外部请求', blockedExternal.length)
    await context.close()
  }
  console.log('截图目录', tmpdir())
  console.log('截图文件', screenshots.join(' | '))
} finally {
  await browser?.close()
  await server.close()
  rmSync(cacheDir, { recursive: true, force: true })
}
