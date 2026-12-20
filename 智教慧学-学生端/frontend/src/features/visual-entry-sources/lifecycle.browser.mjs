import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import assert from 'node:assert/strict'

// 三入口独立生命周期回归：只挂载真实入口组件与真实宿主运行时。
// 所有业务接口由本脚本内存模拟，不读取真实账号、业务库或模型制品。
const cacheDir = mkdtempSync(resolve(tmpdir(), 'visual-entry-lifecycle-'))
const screenshots = []
let server
let browser

function styles() {
  return `import '/src/styles/aly.scss'
    import '/src/assets/index.css'
    import 'element-plus/dist/index.css'`
}

function fixtureHtml(kind) {
  const mount = {
    records: `${styles()}
      import {createApp,h} from 'vue'
      import {createRouter,createMemoryHistory} from 'vue-router'
      import Panel from '/src/components/practice/RecordsPanel.vue'
      const router=createRouter({history:createMemoryHistory(),routes:[{path:'/:pathMatch(.*)*',component:{render:()=>null}}]})
      const app=createApp({render:()=>h(Panel)})
      app.use(router)
      app.mount('#app')`,
    diagnosis: `${styles()}
      import {createApp,h,provide,ref} from 'vue'
      import Drawer from '/src/features/learning-runs/DiagnosisDrawer.vue'
      import {learningWorkspaceKey} from '/src/features/learning-runs/workspaceContext.ts'
      const rows=[
        {id:'diag-evidence',attempt_id:'attempt',status:'completed',result:{summary:'入栈边界错误',
          observations:[{evidence_id:'e1',answer:'B',reference_answer:'A',correct:false,assisted:false}],
          hypotheses:[],verification_needs:[],suggestion:'先核对入栈边界',model:'fixture'}},
        {id:'diag-empty',attempt_id:'attempt',status:'completed',result:{summary:'  ',observations:[{}],
          hypotheses:{},teaching:{},verification_needs:[],suggestion:''}},
        {id:'diag-failed',attempt_id:'attempt',status:'failed',result:null},
      ]
      const ws={
        currentRun:ref({status:'completed',agent_budget:{roles:{diagnosis:2}}}),
        diagnosisAttemptId:ref('attempt'),
        diagnosesFor:()=>rows,
        diagnosisLabels:{completed:'已完成',failed:'失败'},
        disabled:ref(false),
        tasks:{diagnose(){},checkSkills(){}},
        closeDiagnosisDrawer(){},
        error:ref(''),
      }
      const app=createApp({setup(){provide(learningWorkspaceKey,ws);return()=>h(Drawer)}})
      app.mount('#app')`,
    materials: `${styles()}
      import {createApp} from 'vue'
      import Panel from '/src/components/knowledge/MaterialsPanel.vue'
      createApp(Panel).mount('#app')`,
    blank: `import {createApp} from 'vue'
      createApp({render:()=>null}).mount('#app')`,
  }[kind]
  return `<!doctype html><html><head><meta charset="utf-8"><title>lifecycle-${kind}</title></head>
    <body><div id="app"></div>
    <script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
    <script type="module">${mount}</script></body></html>`
}

function fixturePlugin() {
  return {
    name: 'visual-entry-lifecycle-fixtures',
    configureServer(instance) {
      instance.middlewares.use('/favicon.ico', (_req, res) => {
        res.statusCode = 204
        res.end()
      })
      for (const kind of ['records', 'diagnosis', 'materials', 'blank']) {
        instance.middlewares.use(`/fixture/${kind}`, async (_req, res) => {
          res.setHeader('Content-Type', 'text/html; charset=utf-8')
          res.end(await instance.transformIndexHtml(`/fixture/${kind}`, fixtureHtml(kind)))
        })
      }
    },
  }
}

function artifactHtml() {
  return `<div>
    <p>实验计数：<span id="label">0</span></p>
    <button id="inc" type="button">加一</button>
    <button id="help" type="button">提示</button>
  </div>
  <script>
    let count = 0
    const label = document.getElementById('label')
    const render = () => { label.textContent = String(count) }
    document.getElementById('inc').onclick = () => {
      count += 1
      render()
      LearningUI.stateChanged({ count })
    }
    document.getElementById('help').onclick = () => {
      LearningUI.requestHelp({ question: '为什么计数是 ' + count })
    }
    LearningUI.on('restore', snapshot => { count = Number(snapshot.count) || 0; render() })
    render()
  </script>`
}

const ARTIFACT = {
  runtime_version: '2',
  state_schema: 'entry.life.v1',
  html: artifactHtml(),
}

function makeState(entry, source, extra = {}) {
  return {
    entry,
    source,
    preferences: { trigger: 'smart', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    materials: [],
    details: {},
    records: [],
    courses: [{ course_id: 1, course_name: '数据结构', created_at: '2026-01-01', updated_at: '2026-01-01' }],
    jobs: [],
    blockedJobs: [],
    explains: [],
    states: [],
    favoriteCalls: [],
    restoreCalls: [],
    deletedMaterials: new Set(),
    revoked: false,
    locked: false,
    apps: {},
    appSeq: 0,
    gates: new Map(),
    ...extra,
  }
}

function delay(state, key) {
  let release
  const promise = new Promise(done => { release = done })
  state.gates.set(key, { promise, release })
  return release
}

function release(state, key) {
  const gate = state.gates.get(key)
  if (!gate) return
  state.gates.delete(key)
  gate.release()
}

function appOf(state, appId) {
  const app = state.apps[appId]
  if (!app) throw new Error(`未知应用 ${appId}`)
  return app
}

function versionDetail(state, appId, version) {
  const app = appOf(state, appId)
  const v = app.versions[version]
  if (!v) return null
  return {
    app_id: appId,
    version,
    head_version: app.head,
    parent: v.parent,
    source: app.source,
    title: v.title,
    instruction: v.instruction,
    favorite: app.favorite === version,
    verification: v.verification,
    created: v.created,
    artifact: v.artifact,
    state: v.state ?? null,
  }
}

function versionSummary(state, appId, version) {
  const detail = versionDetail(state, appId, version)
  if (!detail) return null
  const { artifact: _artifact, state: _state, ...summary } = detail
  return summary
}

function submitJob(state, body) {
  if (state.revoked) return null
  if (state.locked) {
    state.blockedJobs.push(body)
    return null
  }
  state.jobs.push(body)
  let appId = body.app_id
  if (!appId) {
    appId = `app-${++state.appSeq}`
    state.apps[appId] = {
      id: appId,
      source: body.source,
      head: 0,
      favorite: null,
      versions: {},
    }
  }
  const app = appOf(state, appId)
  const version = app.head + 1
  app.head = version
  app.versions[version] = {
    parent: version > 1 ? version - 1 : null,
    title: `${body.source.kind === 'wrong' ? '错题' : body.source.kind === 'diagnosis' ? '诊断' : '资料'}实验`,
    instruction: body.instruction,
    artifact: ARTIFACT,
    verification: { tested: ['操作计数'], checks: [] },
    state: null,
    created: Date.now() / 1000,
  }
  state.lastJob = { job_id: `job-${state.jobs.length}`, appId, version }
  return state.lastJob
}

function pageOfApps(state, predicate) {
  const items = []
  for (const app of Object.values(state.apps)) {
    if (state.revoked) continue
    if (!predicate(app)) continue
    const summary = versionSummary(state, app.id, app.head)
    if (summary) items.push(summary)
  }
  return { items, cursor: null }
}

async function mockApi(context, state) {
  await context.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.hostname !== '127.0.0.1') return route.abort()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const api = url.pathname.slice(5)
    const method = request.method()

    if (api === 'practice/courses') return route.fulfill({ json: state.courses })
    if (api === 'practice/wrong-records/grouped') {
      return route.fulfill({ json: { 1: { course_name: '数据结构', records: state.records } } })
    }
    if (api === 'materials') {
      const gate = state.gates.get('refresh')
      if (gate) await gate.promise
      return route.fulfill({ json: { total: state.materials.length, items: state.materials } })
    }
    if (api.startsWith('materials/') && method === 'GET') {
      const id = Number(api.split('/')[1])
      const detail = state.details[id]
      const gate = state.gates.get(id)
      // 受控延迟代表 200 响应已经在途；删除只影响之后的新请求。
      if (gate) await gate.promise
      if (!detail || (!gate && state.deletedMaterials.has(id))) {
        return route.fulfill({ status: 404, json: { detail: '资料不存在或无权访问' } })
      }
      return route.fulfill({ json: detail })
    }
    if (api.startsWith('materials/') && method === 'DELETE') {
      const id = Number(api.split('/')[1])
      state.deletedMaterials.add(id)
      state.materials = state.materials.filter(item => item.id !== id)
      return route.fulfill({ json: { deleted_chunks: 1 } })
    }
    if (api === 'visual-apps/preferences') return route.fulfill({ json: state.preferences })
    if (api === 'visual-apps/jobs' && method === 'POST') {
      const body = request.postDataJSON()
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      if (state.locked) {
        state.blockedJobs.push(body)
        return route.fulfill({ status: 409, json: { detail: '当前是未受助的独立验证，请先完成作答。' } })
      }
      const product = submitJob(state, body)
      return route.fulfill({
        status: 202,
        json: {
          job_id: product.job_id,
          slots: [],
          status: 'accepted',
          cursor: 1,
          sequence: 1,
          code: null,
          clarification: null,
        },
      })
    }
    if (api.startsWith('visual-apps/jobs/')) {
      const { appId, version } = state.lastJob
      return route.fulfill({
        json: {
          job_id: api.split('/')[2],
          status: 'ready',
          cursor: 2,
          sequence: 2,
          code: null,
          clarification: null,
          slots: [{ slot_id: 's1', status: 'ready', app_id: appId, version }],
        },
      })
    }
    if (api === 'visual-apps' && method === 'GET') {
      const params = url.searchParams
      if (params.get('favorite') === 'true') {
        return route.fulfill({ json: pageOfApps(state, app => app.favorite !== null) })
      }
      const kind = params.get('kind')
      const sourceId = params.get('source_id')
      return route.fulfill({ json: pageOfApps(state, app =>
        (!kind || app.source.kind === kind) && (!sourceId || app.source.id === sourceId)) })
    }
    const versionState = api.match(/^visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
    if (versionState && method === 'PUT') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const appId = versionState[1]
      const version = Number(versionState[2])
      const body = request.postDataJSON()
      state.states.push({ appId, version, body })
      const detail = versionDetail(state, appId, version)
      if (!detail) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      const current = detail.state?.revision ?? 0
      if (body.revision !== current) {
        return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
      }
      const saved = { schema: body.schema, revision: current + 1, last_seq: body.last_seq, snapshot: body.snapshot }
      appOf(state, appId).versions[version].state = saved
      return route.fulfill({ json: saved })
    }
    const explain = api.match(/^visual-apps\/([^/]+)\/versions\/(\d+)\/explain$/)
    if (explain && method === 'POST') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const appId = explain[1]
      const version = Number(explain[2])
      const body = request.postDataJSON()
      const detail = versionDetail(state, appId, version)
      if (!detail) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      if ((detail.state?.revision ?? 0) !== body.revision) {
        return route.fulfill({ status: 409, json: { detail: '实验状态已更新，请重新提问' } })
      }
      state.explains.push({ appId, version, body })
      const count = detail.state?.snapshot?.count ?? 0
      return route.fulfill({ json: { answer: `当前计数为 ${count}。`, revision: body.revision } })
    }
    const favorite = api.match(/^visual-apps\/([^/]+)\/favorite$/)
    if (favorite && method === 'PUT') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const appId = favorite[1]
      const body = request.postDataJSON()
      state.favoriteCalls.push({ appId, body })
      const app = appOf(state, appId)
      app.favorite = body.favorite ? body.version : (app.favorite === body.version ? null : app.favorite)
      return route.fulfill({ json: { version: body.version, favorite: body.favorite } })
    }
    const restore = api.match(/^visual-apps\/([^/]+)\/restore$/)
    if (restore && method === 'POST') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const appId = restore[1]
      const body = request.postDataJSON()
      state.restoreCalls.push({ appId, body })
      const app = appOf(state, appId)
      const target = app.versions[body.target_version]
      if (!target || app.head !== body.expected_head) {
        return route.fulfill({ status: 409, json: { detail: '版本已变化' } })
      }
      const version = app.head + 1
      app.head = version
      app.versions[version] = {
        parent: body.target_version,
        title: target.title,
        instruction: target.instruction,
        artifact: target.artifact,
        verification: target.verification,
        state: target.state ? JSON.parse(JSON.stringify(target.state)) : null,
        created: Date.now() / 1000,
      }
      return route.fulfill({ json: versionDetail(state, appId, version) })
    }
    const versionsPage = api.match(/^visual-apps\/([^/]+)\/versions$/)
    if (versionsPage && method === 'GET') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const app = appOf(state, versionsPage[1])
      const items = Object.keys(app.versions).map(Number).sort((a, b) => b - a)
        .map(version => versionSummary(state, app.id, version))
        .filter(Boolean)
      return route.fulfill({ json: { items, cursor: null } })
    }
    const versionOne = api.match(/^visual-apps\/([^/]+)\/versions\/(\d+)$/)
    if (versionOne && method === 'GET') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const detail = versionDetail(state, versionOne[1], Number(versionOne[2]))
      return detail
        ? route.fulfill({ json: detail })
        : route.fulfill({ status: 404, json: { detail: '版本不可用' } })
    }
    const appDetail = api.match(/^visual-apps\/([^/]+)$/)
    if (appDetail && method === 'GET') {
      if (state.revoked) return route.fulfill({ status: 404, json: { detail: '来源不可用' } })
      const app = state.apps[appDetail[1]]
      if (!app) return route.fulfill({ status: 404, json: { detail: '应用不可用' } })
      return route.fulfill({ json: versionDetail(state, app.id, app.head) })
    }
    return route.fulfill({ status: 404, json: { detail: '未模拟' } })
  })
}

async function openPage(context, origin, kind, beforeGoto) {
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  page.on('dialog', dialog => dialog.accept())
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => {
    // 外部请求统一 abort；本脚本会主动制造 404/409 的失权响应，浏览器资源日志不算产品错误。
    const text = message.text()
    if (message.type() === 'error' && !text.includes('net::ERR_FAILED')
      && !/Failed to load resource: the server responded with a status of 40[49]/.test(text)) {
      errors.push(text.slice(0, 200))
    }
  })
  const pending = beforeGoto?.(page)
  await page.goto(`${origin}/fixture/${kind}`)
  return { page, errors, pending }
}

function noOverflow(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
}

async function assertReachable(page, locator) {
  await locator.scrollIntoViewIfNeeded()
  const box = await locator.boundingBox()
  assert(box)
  const hit = await page.evaluate(({ x, y }) => {
    const element = document.elementFromPoint(x, y)
    return !!element?.closest('button, .lab, .md-card')
  }, { x: box.x + box.width / 2, y: box.y + box.height / 2 })
  assert(hit, '控件被其他元素遮挡')
  return box
}

async function pressOrClick(page, locator, keyboard) {
  if (keyboard) {
    await locator.focus()
    await page.keyboard.press('Enter')
  } else {
    await locator.click()
  }
}

function waitJob(page) {
  return page.waitForResponse(response => response.request().method() === 'POST'
    && response.url().endsWith('/api/visual-apps/jobs'))
}

function waitState(page) {
  return page.waitForResponse(response => response.request().method() === 'PUT'
    && /\/api\/visual-apps\/[^/]+\/versions\/\d+\/state$/.test(response.url()))
}

function waitExplain(page) {
  return page.waitForResponse(response => response.request().method() === 'POST'
    && /\/api\/visual-apps\/[^/]+\/versions\/\d+\/explain$/.test(response.url()))
}

function waitFavorite(page) {
  return page.waitForResponse(response => response.request().method() === 'PUT'
    && response.url().endsWith('/favorite'))
}

function waitRestore(page) {
  return page.waitForResponse(response => response.request().method() === 'POST'
    && response.url().endsWith('/restore'))
}

function waitVersions(page) {
  return page.waitForResponse(response => response.request().method() === 'GET'
    && /\/api\/visual-apps\/[^/]+\/versions\?/.test(response.url()))
}

async function readJsonBody(response) {
  return response.request().postDataJSON()
}

async function exerciseLab(page, state, entry) {
  const iframe = page.locator('iframe').last()
  await iframe.waitFor()
  const frame = page.frameLocator('iframe').last()
  await frame.locator('#inc').waitFor()

  const stateResponse = await Promise.all([
    waitState(page),
    frame.getByRole('button', { name: '加一' }).click(),
  ]).then(([response]) => response)
  const stateBody = await readJsonBody(stateResponse)
  assert.equal(stateBody.schema, 'entry.life.v1')
  assert.equal(stateBody.revision, 0)
  assert.deepEqual(stateBody.snapshot, { count: 1 })
  const saved = await stateResponse.json()
  assert.equal(saved.revision, 1)
  assert.equal(saved.last_seq, 1)

  await page.locator('[aria-label="当前实验问题"]').fill('现在计数是多少？')
  const explainResponse = await Promise.all([
    waitExplain(page),
    page.getByRole('button', { name: '询问当前状态' }).click(),
  ]).then(([response]) => response)
  const explainBody = await readJsonBody(explainResponse)
  assert.equal(explainBody.revision, 1)
  assert.equal(explainBody.question, '现在计数是多少？')
  await page.getByText('当前计数为 1。').waitFor()

  // 同来源的应用展示后会自动成为当前修改对象。
  assert.equal(await page.locator('.lab article').last()
    .getByRole('button', { name: '✓ 当前修改对象' }).count(), 1)
  await page.locator('[aria-label="实验要求"]').fill('增加一次复位按钮')
  const editResponse = await Promise.all([
    waitJob(page),
    page.getByRole('button', { name: '结合当前状态修改' }).click(),
  ]).then(([response]) => response)
  const editBody = await readJsonBody(editResponse)
  assert.deepEqual(editBody.source, state.source)
  assert.equal(editBody.mode, 'edit')
  assert.equal(editBody.app_id, Object.keys(state.apps)[0])
  assert.equal(editBody.base_version, 1)
  assert.equal(editBody.state_revision, 1)
  assert.equal(editBody.instruction, '增加一次复位按钮')

  await page.frameLocator('iframe').last().locator('#inc').waitFor()
  await page.locator('.lab article').last().getByText('· v2', { exact: false }).waitFor()

  const favoriteResponse = await Promise.all([
    waitFavorite(page),
    page.locator('.lab article').last().getByRole('button', { name: '收藏', exact: true }).click(),
  ]).then(([response]) => response)
  const favoriteBody = await readJsonBody(favoriteResponse)
  assert.deepEqual(favoriteBody, { version: 2, favorite: true })
  assert.equal(await page.locator('.lab article').last().getByRole('button', { name: '取消收藏' }).count(), 1)

  const versionsResponse = Promise.all([
    waitVersions(page),
    page.locator('.lab article').last().getByRole('button', { name: '各版记录' }).click(),
  ])
  await versionsResponse
  const versionItem = page.locator('.vc-item').filter({ hasText: '· v1' }).first()
  await versionItem.waitFor()
  const restoreResponse = await Promise.all([
    waitRestore(page),
    versionItem.getByRole('button', { name: '恢复为新版' }).click(),
  ]).then(([response]) => response)
  const restoreBody = await readJsonBody(restoreResponse)
  assert.equal(restoreBody.target_version, 1)
  assert.equal(restoreBody.expected_head, 2)
  assert.match(restoreBody.request_id, /^[A-Za-z0-9:_-]{8,100}$/)

  await page.getByText(/已将 v1 恢复为新版 v3/).waitFor()
  const label = page.frameLocator('iframe').last().locator('#label')
  await label.waitFor()
  assert.equal(await label.textContent(), '1')
  assert.equal(await page.locator('iframe').count(), 1)
  return { stateReady: saved, explain: explainBody, edit: editBody, favorite: favoriteBody, restore: restoreBody }
}

async function recordsCase(context, origin, width) {
  const state = makeState('records', { kind: 'wrong', id: '101' })
  state.records = [
    { do_id: 101, question_id: 1, question_description: '栈的次序', do_stu_answer: 'B', do_isTrue: false, do_score: 2, created_at: '2026-01-01T00:00:00' },
    { do_id: 102, question_id: 1, question_description: '跳过题', do_stu_answer: '__skipped__', do_isTrue: null, do_score: null, created_at: '2026-01-01T00:00:00' },
  ]
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, 'records')
  try {
    await page.waitForSelector('.record-item')
    assert.equal(await page.locator('.record-item').count(), 2)
    assert.equal(await page.locator('.lab').count(), 1)
    assert.equal(await page.locator('.record-item').filter({ hasText: '跳过题' })
      .locator('.record-blocked').textContent(), '这条记录不是可用的错题')

    const item = page.locator('.record-item').filter({ hasText: '栈的次序' })
    const toggle = item.locator('.lab').getByRole('button', { name: '对照纠错' })
    await assertReachable(page, toggle)
    await pressOrClick(page, toggle, width === 390)
    await item.locator('.lab').getByText('新建实验').waitFor()
    const create = item.locator('.lab').getByText('新建实验')
    await Promise.all([waitJob(page), pressOrClick(page, create, width === 390)])
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'wrong', id: '101' })
    assert.equal(state.jobs[0].mode, 'explicit')
    const evidence = await exerciseLab(page, state, 'records')
    await page.waitForTimeout(150)

    // 来源被撤销后收藏和版本读取都必须被拒绝，旧实验随之清理。
    state.revoked = true
    await page.locator('.lab article').last().getByRole('button', { name: '收藏', exact: true }).click()
    await page.getByText('收藏失败：实验或来源已失效，相关结果已清理。').waitFor()
    assert.equal(await page.locator('iframe').count(), 0)
    state.revoked = false

    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-lifecycle-records-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('records', width, 'evidence', evidence.edit.state_revision, 'jobs', state.jobs.length)
  } finally {
    await page.close()
  }
}

async function diagnosisCase(context, origin, width) {
  const state = makeState('diagnosis', { kind: 'diagnosis', id: 'diag-evidence' })
  await mockApi(context, state)
  let jobPromise
  const { page, errors } = await openPage(context, origin, 'diagnosis', target => {
    jobPromise = target.waitForResponse(response => response.request().method() === 'POST'
      && response.url().endsWith('/api/visual-apps/jobs'))
    return jobPromise
  })
  try {
    await page.waitForSelector('.lab')
    const jobResponse = await jobPromise
    const body = await readJsonBody(jobResponse)
    assert.deepEqual(body.source, { kind: 'diagnosis', id: 'diag-evidence' })
    assert.equal(body.mode, 'auto')
    assert.equal(body.request_id, 'auto:diagnosis:diag-evidence')
    assert.equal(state.jobs.length, 1)
    assert(await page.getByText('这次诊断没有可用于生成实验的有效证据，不会自动发起实验。').isVisible())

    const evidence = await exerciseLab(page, state, 'diagnosis')
    assert.equal(evidence.favorite.version, 2)
    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-lifecycle-diagnosis-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('diagnosis', width, 'revision', evidence.stateReady.revision, 'restore', evidence.restore.expected_head)
  } finally {
    await page.close()
  }
}

function materialItems() {
  return [
    { id: 60, kg_graph_id: 1, filename: '同名讲义.md', has_content: true, created_at: '2026-01-01T00:00:00' },
    { id: 61, kg_graph_id: 1, filename: '栈讲义.md', has_content: true, created_at: '2026-01-01T00:00:00' },
    { id: 62, kg_graph_id: 1, filename: '待删除.md', has_content: true, created_at: '2026-01-01T00:00:00' },
    { id: 63, kg_graph_id: 1, filename: '同名讲义.md', has_content: true, created_at: '2026-01-01T00:00:00' },
  ]
}

function materialDetails() {
  return {
    60: { id: 60, filename: '同名讲义.md', has_content: true, content: '# 同名一\n先进后出。' },
    61: { id: 61, filename: '栈讲义.md', has_content: true, content: '# 栈\n先进后出，后进先出。' },
    62: { id: 62, filename: '待删除.md', has_content: true, content: '# 待删除\n删除测试。' },
    63: { id: 63, filename: '同名讲义.md', has_content: true, content: '# 同名二\n先进先出。' },
  }
}

async function selectText(page, text) {
  await page.evaluate(value => {
    const card = document.querySelector('.md-card')
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT)
    let node = walker.nextNode()
    while (node && !node.textContent.includes(value)) node = walker.nextNode()
    const start = node.textContent.indexOf(value)
    const range = document.createRange()
    range.setStart(node, start)
    range.setEnd(node, start + value.length)
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
  }, text)
}

async function materialsCase(context, origin, width) {
  const state = makeState('materials', { kind: 'material', id: '61' })
  state.materials = materialItems()
  state.details = materialDetails()
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, 'materials')
  try {
    await page.waitForSelector('.preview-row')
    assert.equal(await page.locator('.preview-row').count(), 4)
    // 同名资料按 id 独立打开，不能串用另一份原文。
    await page.locator('.preview-row').filter({ hasText: '同名讲义.md' }).first()
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').getByText('先进后出。', { exact: false }).waitFor()
    await page.getByRole('button', { name: '收起预览' }).click()
    await page.locator('.preview-row').filter({ hasText: '同名讲义.md' }).nth(1)
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').getByText('先进先出。', { exact: false }).waitFor()

    await page.getByRole('button', { name: '收起预览' }).click()
    await page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').getByText('先进后出，后进先出。', { exact: false }).waitFor()
    await selectText(page, '先进后出')
    const lab = page.locator('.lab')
    const toggle = lab.getByRole('button', { name: '资料实验' })
    await assertReachable(page, toggle)
    await pressOrClick(page, toggle, width === 390)
    const capture = lab.getByRole('button', { name: '引用所选原文' })
    await assertReachable(page, capture)
    await capture.click()
    await lab.getByRole('button', { name: /先进后出/ }).waitFor()
    const create = lab.getByText('新建实验')
    await assertReachable(page, create)
    await Promise.all([waitJob(page), pressOrClick(page, create, width === 390)])
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'material', id: '61' })
    assert.equal(state.jobs[0].mode, 'manual')
    assert.equal(state.jobs[0].selection, '先进后出')

    const evidence = await exerciseLab(page, state, 'materials')
    assert.equal(evidence.restore.target_version, 1)
    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-lifecycle-materials-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('materials', width, 'selection', state.jobs[0].selection, 'states', state.states.length)
  } finally {
    await page.close()
  }
}

async function materialsLateResponseCase(context, origin, width) {
  const state = makeState('materials', { kind: 'material', id: '61' })
  state.materials = materialItems()
  state.details = materialDetails()
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, 'materials')
  try {
    await page.waitForSelector('.preview-row')
    // 打开 60 期间不允许再开 61：按钮禁用，避免两个入口同时写同一预览与实验。
    const slow = delay(state, 60)
    await page.locator('.preview-row').filter({ hasText: '同名讲义.md' }).first()
      .getByRole('button', { name: '查看原文' }).click()
    assert(await page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
      .getByRole('button', { name: '查看原文' }).isDisabled())
    slow()
    await page.locator('.md-card').getByText('同名一', { exact: false }).waitFor()
    await page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').getByText('先进后出，后进先出。', { exact: false }).waitFor()
    assert.equal(await page.locator('.md-card').getByText('同名一', { exact: false }).count(), 0)

    // 打开一份资料后删除它：迟到的原文响应不能复活预览和实验。
    await page.getByRole('button', { name: '收起预览' }).click()
    const deleting = delay(state, 62)
    const refresh = delay(state, 'refresh')
    await page.locator('.preview-row').filter({ hasText: '待删除.md' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.preview-row').filter({ hasText: '待删除.md' })
      .getByRole('button', { name: '删除' }).click()
    await page.locator('.el-message-box').getByRole('button', { name: '删除' }).click()
    await page.getByText('已删除资料', { exact: false }).waitFor()
    assert.equal(await page.locator('.preview-row').filter({ hasText: '待删除.md' }).count(), 0)
    deleting()
    await page.waitForTimeout(500)
    assert.equal(await page.locator('.md-card').count(), 0)
    assert.equal(await page.locator('.lab').count(), 0)

    refresh()

    // 独立作答锁定时，宿主权限拒绝生成，入口不得绕过或强行触发。
    const target = page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
    await target.getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').waitFor()
    const lab = page.locator('.lab')
    await lab.getByRole('button', { name: '资料实验' }).click()
    state.locked = true
    await lab.getByText('新建实验').click()
    await page.getByText('无法同步实验，请检查权限、网络或刷新最新版本。').waitFor()
    assert.equal(state.jobs.length, 0)
    assert.equal(state.blockedJobs.length, 1)
    assert.equal(await page.locator('iframe').count(), 0)
    state.locked = false
    await Promise.all([waitJob(page), lab.getByText('新建实验').click()])
    await page.locator('iframe').waitFor()
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'material', id: '61' })

    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-lifecycle-materials-late-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('materials late/delete/lock', width, 'blocked', state.blockedJobs.length)
  } finally {
    await page.close()
  }
}

async function accountSwitchCase(context, origin, kind) {
  const source = kind === 'records'
    ? { kind: 'wrong', id: '101' }
    : kind === 'diagnosis' ? { kind: 'diagnosis', id: 'diag-evidence' } : { kind: 'material', id: '61' }
  const state = makeState(kind, source)
  state.records = [
    { do_id: 101, question_id: 1, question_description: '栈的次序', do_stu_answer: 'B', do_isTrue: false, do_score: 2, created_at: '2026-01-01T00:00:00' },
  ]
  state.materials = materialItems()
  state.details = materialDetails()
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, kind)
  try {
    if (kind === 'records') {
      await page.waitForSelector('.record-item')
      await page.locator('.record-item .lab').getByRole('button', { name: '对照纠错' }).click()
      await Promise.all([waitJob(page), page.locator('.record-item .lab').getByText('新建实验').click()])
    } else if (kind === 'diagnosis') {
      await page.waitForSelector('.lab')
    } else {
      await page.waitForSelector('.preview-row')
      await page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
        .getByRole('button', { name: '查看原文' }).click()
      await page.locator('.md-card').waitFor()
      await page.locator('.lab').getByRole('button', { name: '资料实验' }).click()
      await Promise.all([waitJob(page), page.locator('.lab').getByText('新建实验').click()])
    }
    await page.locator('iframe').waitFor()

    // 同一浏览器上下文另开标签页切换 token，storage 事件必须让旧页面失效。
    const other = await context.newPage()
    await other.goto(`${origin}/fixture/blank`)
    await other.evaluate(() => localStorage.setItem('token', 'y.eyJzdWIiOiIyIn0.y'))
    if (kind === 'diagnosis') {
      // 抽屉本身由父级关闭；宿主实验必须立即卸载，不能保留旧画面。
      await page.waitForTimeout(300)
      assert.equal(await page.locator('iframe').count(), 0)
    } else {
      await page.getByText('账号已在其他标签页切换，请刷新页面。').waitFor()
      if (kind === 'records') {
        assert.equal(await page.locator('.record-item').count(), 0)
      } else {
        assert.equal(await page.locator('.preview-row').filter({ hasText: '栈讲义.md' }).count(), 0)
        assert.equal(await page.locator('.lab').count(), 0)
      }
      assert.equal(await page.locator('iframe').count(), 0)
    }
    await other.close()
    const path = resolve(tmpdir(), `visual-lifecycle-switch-${kind}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    // 切号后 request 拦截器会拒绝旧响应，允许出现“账号已切换”的取消错误。
    assert.deepEqual(errors.filter(text => !text.includes('账号')), [])
    console.log('account switch', kind, 'cleared')
  } finally {
    await page.close()
  }
}

try {
  server = await createServer({
    configFile: false,
    cacheDir,
    resolve: { alias: { '@': resolve('src') } },
    server: { host: '127.0.0.1', port: 0 },
    plugins: [vue(), fixturePlugin()],
  })
  await server.listen()
  const origin = server.resolvedUrls.local[0].replace(/\/$/, '')
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })
  const only = process.env.LIFECYCLE_ONLY || ''
  for (const width of [1366, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 900 } })
    try {
      if (!only || only === 'records') await recordsCase(context, origin, width)
      if (!only || only === 'diagnosis') await diagnosisCase(context, origin, width)
      if (!only || only === 'materials') await materialsCase(context, origin, width)
      if (!only || only === 'late') await materialsLateResponseCase(context, origin, width)
    } finally {
      await context.close()
    }
  }
  {
    const context = await browser.newContext({ viewport: { width: 768, height: 900 } })
    try {
      if (!only || only === 'records') await recordsCase(context, origin, 768)
      if (!only || only === 'diagnosis') await diagnosisCase(context, origin, 768)
      if (!only || only === 'materials') await materialsCase(context, origin, 768)
      if (!only || only === 'switch') await accountSwitchCase(context, origin, 'records')
      if (!only || only === 'switch') await accountSwitchCase(context, origin, 'diagnosis')
      if (!only || only === 'switch') await accountSwitchCase(context, origin, 'materials')
    } finally {
      await context.close()
    }
  }
  console.log('screenshots', screenshots)
} finally {
  await browser?.close()
  await server?.close()
  rmSync(cacheDir, { recursive: true, force: true })
}
