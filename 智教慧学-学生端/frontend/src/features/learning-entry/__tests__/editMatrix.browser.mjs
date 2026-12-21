import { observeActivation, clickStable } from '../../visual-apps/__tests__/observeActivation.mjs'
import assert from 'node:assert/strict'
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'

// 真实 RuntimeChatPanel / VisualLab / AppFrame 与手写静态夹具、模拟接口。
// 全部为合成数据与模拟执行，不访问真实账号、模型、数据库或正式评测题。
const TOKEN_1 = 'x.eyJzdWIiOiIxIn0.x'
const FRONTEND_ROOT = resolve(fileURLToPath(new URL('../../../..', import.meta.url)))

const STYLE = `<style>
:root{--bg-primary:#14161f;--bg-secondary:#1d2030;--bg-content:#161927;--bg-card:#1d2030;--bg-container:#1d2030;
--bg-divider:#3b4058;--border-strong:#4a5069;--border-subtle:#343950;--text-primary:#e8eaf3;--text-secondary:#aab0c8;
--text-tertiary:#858ca8;--color-primary:#f5c2e7;--color-on-primary:#14161f;--accent-soft:#3a2545;--accent-border:#6c4d7b;
--orange:#f9b57a;--red:#f38ba8;--radius-lg:14px;--radius-sm:8px;--font-sans:system-ui,sans-serif}
html,body{margin:0;min-height:100%;background:var(--bg-primary);color:var(--text-primary);font-family:var(--font-sans)}
body{padding:8px}
.fixture{max-width:980px;margin:0 auto;min-width:0}
</style>`

const PANEL_FIXTURE = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${STYLE}</head>
<body><div id="root" class="fixture"></div>
<script>localStorage.token='${TOKEN_1}';sessionStorage.clear()</script>
<script type="module">
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import RuntimeChatPanel from '/src/features/learning-entry/RuntimeChatPanel.vue'
const router=createRouter({history:createMemoryHistory(),routes:[{path:'/:any(.*)*',component:{render:()=>null}}]})
await router.push({path:'/',query:{conversation_id:'chat-1'}})
await router.isReady()
const app=createApp({render:()=>h(RuntimeChatPanel,{courseId:1,canStartGoal:false})})
app.use(createPinia())
app.use(router)
app.mount('#root')
window.__panelReady=true
</script></body></html>`

const TOPICS = [
  {
    key: '共享栈', appId: 'app-shared-stack', turnId: 't1', title: '共享栈',
    message: '这是共享栈实验。',
    instructions: [
      '把容量改成 12',
      '增加左右两个栈独立入栈和出栈的功能',
      '增加栈满判断',
      '增加 C 语言代码联动',
      '增加入栈和出栈的操作计数显示',
      '增加共享栈与独立双栈的对比视图',
      '把容量缩小到 6',
      '增加动画播放速度调节控件',
      '把样式调整为深色并突出栈顶指针',
      '增加按步骤回放入栈出栈的功能',
    ],
  },
  {
    key: '循环队列', appId: 'app-cycle-queue', turnId: 't2', title: '循环队列',
    message: '这是循环队列实验。',
    instructions: [
      '把容量改成 8',
      '增加队满与队空判断',
      '增加入队和出队操作按钮',
      '增加头指针与尾指针的高亮显示',
      '增加循环队列与普通队列的对比视图',
      '把容量缩小到 4',
      '增加 C 语言代码联动',
      '增加操作计数显示',
      '把样式调整为浅色并突出队头元素',
      '增加重置为空队列的功能',
    ],
  },
  {
    key: '二叉树', appId: 'app-binary-tree', turnId: 't3', title: '二叉树',
    message: '这是二叉树实验。',
    instructions: [
      '把树高增加到 5',
      '增加先序、中序、后序遍历切换',
      '增加插入和删除节点的控件',
      '增加层序遍历队列展示',
      '增加二叉树与二叉搜索树的对比视图',
      '增加 C 语言代码联动',
      '把样式调整为偏暖色并突出当前节点',
      '增加节点访问次数显示',
      '增加按步骤回放遍历的功能',
      '把节点字体大小调整为 20',
    ],
  },
  {
    key: '图遍历', appId: 'app-graph-walk', turnId: 't4', title: '图遍历',
    message: '这是图遍历实验。',
    instructions: [
      '把节点数改成 8',
      '增加 BFS 与 DFS 的对比视图',
      '增加起点和终点选择控件',
      '增加访问序列与队列状态显示',
      '增加邻接表视图',
      '增加 C 语言代码联动',
      '把样式调整为深色并突出已访问节点',
      '增加逐步回放遍历过程的功能',
      '增加边权显示开关',
      '把动画速度调整为慢速',
    ],
  },
  {
    key: '排序', appId: 'app-sorting', turnId: 't5', title: '排序',
    message: '这是排序实验。',
    instructions: [
      '把数组长度改成 10',
      '增加冒泡排序与快速排序的对比视图',
      '增加比较次数和交换次数显示',
      '增加单步执行与自动播放控件',
      '增加已排区间高亮',
      '增加 C 语言代码联动',
      '把播放速度调整为快速',
      '把样式调整为深色并突出枢轴元素',
      '增加数组随机打乱的功能',
      '增加归并排序的切换视图',
    ],
  },
]

function artifactHtml(topicKey) {
  return `<output id="topic"></output>
<output id="ops">0</output>
<output id="ack"></output>
<button id="act" type="button">执行一步</button>
<script>
const topic=${JSON.stringify(topicKey)},ops=document.getElementById('ops'),ack=document.getElementById('ack')
document.getElementById('topic').textContent=topic
let count=0
document.getElementById('act').onclick=()=>{count+=1;ops.textContent=String(count);LearningUI.stateChanged({topic,ops:count})}
LearningUI.on('restore',state=>{count=Number(state.ops)||0;ops.textContent=String(count)})
LearningUI.on('saveAck',payload=>{ack.textContent='saved:r'+payload.revision})
</script>`
}

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

const SENSITIVE_KEY = /token|authorization|password|secret|cookie|api[_-]?key/i

function redactValue(value) {
  if (typeof value === 'string') {
    return value
      .replaceAll(TOKEN_1, '[已脱敏令牌]')
      .replace(/Bearer\s+[A-Za-z0-9._-]+/g, 'Bearer [已脱敏]')
  }
  if (Array.isArray(value)) return value.map(item => redactValue(item))
  if (value && typeof value === 'object') {
    const out = {}
    for (const [key, item] of Object.entries(value)) {
      out[key] = SENSITIVE_KEY.test(key) ? '[已脱敏]' : redactValue(item)
    }
    return out
  }
  return value
}

function detailResponse(app, record) {
  return {
    app_id: app.id,
    version: record.version,
    head_version: app.head,
    parent: record.parent ?? null,
    source: { ...app.source },
    title: record.title,
    instruction: record.instruction || '',
    favorite: app.favorite === record.version,
    verification: clone(record.verification),
    created: record.created,
    artifact: clone(record.artifact),
    state: record.state == null ? null : clone(record.state),
  }
}

function summaryResponse(app, record) {
  const detail = detailResponse(app, record)
  delete detail.artifact
  delete detail.state
  return detail
}

function createVisualStore() {
  const apps = new Map()
  const jobs = new Map()
  const jobsByRequest = new Map()
  const jobPosts = []
  const publishedEdits = []
  const statePuts = []
  const statePutResults = []
  const restoreBodies = []
  let nextApp = 0
  let jobSeq = 0

  function addApp(id, { sourceTurn, title, versions, html = '' }) {
    const map = new Map()
    for (const entry of versions) {
      map.set(entry.version, {
        version: entry.version,
        parent: entry.parent ?? (entry.version > 1 ? entry.version - 1 : null),
        title: entry.title ?? title,
        instruction: entry.instruction ?? '',
        favorite: false,
        created: entry.version,
        artifact: { runtime_version: '2', state_schema: 's', html: entry.html ?? html },
        verification: {
          tested: entry.tested ?? ['基础展示'],
          checks: [],
          data_policy: 'illustrative',
        },
        state: entry.state == null ? null : clone(entry.state),
      })
    }
    const app = {
      id,
      source: { kind: 'workspace', id: sourceTurn },
      title,
      head: versions.reduce((max, entry) => Math.max(max, entry.version), 0),
      versions: map,
      favorite: null,
      updated: ++nextApp,
    }
    apps.set(id, app)
    return app
  }

  function publishEdit(body) {
    const app = apps.get(body.app_id)
    if (!app) return { error: 404, detail: '应用不可用' }
    if (app.source.kind !== 'workspace' || app.source.id !== body.source.id) {
      return { error: 409, detail: '来源或版本冲突' }
    }
    if (body.base_version !== app.head) return { error: 409, detail: '来源或版本冲突' }
    const base = app.versions.get(body.base_version)
    if (!base) return { error: 409, detail: '版本不可用' }
    if (body.state_revision !== (base.state?.revision ?? 0)) {
      return { error: 409, detail: '状态冲突' }
    }
    const version = app.head + 1
    const next = {
      version,
      parent: base.version,
      title: base.title,
      instruction: body.instruction,
      favorite: false,
      created: version,
      artifact: clone(base.artifact),
      verification: {
        ...clone(base.verification),
        tested: [...(base.verification.tested || []), body.instruction],
      },
      // 模拟无损状态继承：新版本保留基版快照，旧版本记录不被改写。
      state: base.state == null ? null : clone(base.state),
    }
    app.versions.set(version, next)
    app.head = version
    app.updated = ++nextApp
    return {
      version,
      slot: { slot_id: `slot-${app.id}-${version}`, status: 'ready', app_id: app.id, version },
    }
  }

  function publishNew(body) {
    const id = `app-new-${++nextApp}`
    const app = addApp(id, {
      sourceTurn: body.source.id,
      title: body.instruction ? body.instruction.slice(0, 12) : '新实验',
      html: artifactHtml('新实验'),
      versions: [{ version: 1, instruction: body.instruction || '', state: null }],
    })
    return { version: 1, app, slot: { slot_id: `slot-${app.id}-1`, status: 'ready', app_id: app.id, version: 1 } }
  }

  function publishRestore(input) {
    const app = apps.get(input.appId)
    if (!app) return { error: 404, detail: '应用不可用' }
    if (input.expected_head !== app.head) return { error: 409, detail: '版本已有更新' }
    const target = app.versions.get(Number(input.target_version))
    if (!target) return { error: 404, detail: '版本不可用' }
    const version = app.head + 1
    const record = {
      version,
      parent: app.head,
      title: target.title,
      instruction: `恢复自 v${target.version}`,
      favorite: false,
      created: version,
      artifact: clone(target.artifact),
      verification: clone(target.verification),
      state: target.state == null ? null : clone(target.state),
    }
    app.versions.set(version, record)
    app.head = version
    app.updated = ++nextApp
    return { app, record }
  }

  function nextJobId() {
    return `job-${++jobSeq}`
  }

  function rememberJob(jobId, body, snapshot) {
    const job = { id: jobId, body: clone(body), snapshot }
    jobs.set(jobId, job)
    if (typeof body?.request_id === 'string') jobsByRequest.set(body.request_id, job)
    return job
  }

  return {
    apps, jobs, jobsByRequest, jobPosts, publishedEdits, statePuts, statePutResults, restoreBodies,
    addApp, publishEdit, publishNew, publishRestore, nextJobId, rememberJob,
  }
}

function createTopicStore() {
  const store = createVisualStore()
  for (const topic of TOPICS) {
    store.addApp(topic.appId, {
      sourceTurn: topic.turnId,
      title: topic.title,
      html: artifactHtml(topic.key),
      versions: [{
        version: 1,
        instruction: `创建${topic.key}实验`,
        tested: [`初版：${topic.key}`],
        state: { schema: 's', revision: 1, last_seq: 0, snapshot: { topic: topic.key, ops: 0 } },
      }],
    })
  }
  return store
}

function createStoreApi(store, origin, page, external) {
  const state = {
    jobGetGate: null,
    failPuts: new Set(),
    failNextJobPost: 0,
    unexpected: [],
    prefs: { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' },
    conversation: null,
    turns: null,
  }

  function holdNextJobGet(jobId) {
    let release
    let arrivedResolve
    const gate = new Promise(done => { release = done })
    const arrived = new Promise(done => { arrivedResolve = done })
    const hold = { jobId, gate, arrived: arrivedResolve, released: false, releaseGate: release }
    state.jobGetGate = hold
    let done = false
    return {
      arrived,
      release: () => {
        if (done) return
        done = true
        hold.released = true
        if (state.jobGetGate === hold) state.jobGetGate = null
        release()
      },
    }
  }

  function releaseJobGets() {
    const hold = state.jobGetGate
    if (!hold) return
    hold.released = true
    state.jobGetGate = null
    hold.releaseGate()
    hold.arrived()
  }

  async function routeHandler(route) {
    const requestUrl = new URL(route.request().url())
    const req = route.request()
    if (requestUrl.origin !== origin) {
      external.push(requestUrl.href)
      return route.abort()
    }
    if (!requestUrl.pathname.startsWith('/api/')) return route.continue()
    const path = requestUrl.pathname
    const method = req.method()
    const raw = req.postData()
    let body
    if (raw) {
      try { body = JSON.parse(raw) } catch { body = raw }
    }
    const token = req.headers()['authorization'] || ''
    const main = token === `Bearer ${TOKEN_1}`

    if (state.turns && path.startsWith('/api/learning/workspace/runtime')) {
      const { conversation, turns } = state
      if (!main) return route.fulfill({ status: 404, json: { detail: '未登录' } })
      if (path.endsWith('/rollout') && method === 'GET') {
        return route.fulfill({ json: { formal_command_version: 'p3', drain_enabled: false } })
      }
      if (path.endsWith('/conversations') && method === 'GET') {
        return route.fulfill({ json: [conversation] })
      }
      if (path.endsWith('/conversations/chat-1') && method === 'GET') {
        return route.fulfill({ json: conversation })
      }
      if (path.endsWith('/turns') && method === 'POST') {
        turns.accepts.push(clone(body))
        const row = turns.createUserTurn(body?.message || '修改实验')
        return route.fulfill({
          json: {
            conversation_id: 'chat-1', turn_id: row.turn_id, status: 'finished',
            capability: 'tutor', revision: row.revision, last_event_seq: 0, idempotent: false,
          },
        })
      }
      if (path.endsWith('/turns') && method === 'GET') {
        return route.fulfill({ json: turns.order.map(id => turns.map.get(id)) })
      }
      const turnMatch = path.match(/\/turns\/([^/]+)$/)
      if (turnMatch && method === 'GET') {
        const row = turns.map.get(decodeURIComponent(turnMatch[1]))
        if (!row) return route.fulfill({ status: 404, json: { detail: '回合不可用' } })
        return route.fulfill({ json: row.snapshot })
      }
      state.unexpected.push({ method, path })
      return route.fulfill({ status: 404, json: { detail: '未模拟的运行时接口' } })
    }

    if (path === '/api/learning/reflections' && method === 'GET') {
      return route.fulfill({ json: { items: [] } })
    }
    if (path === '/api/ocr/limits' && method === 'GET') {
      return route.fulfill({ json: { max_file_mb: 10, max_files: 5, max_total_mb: 50, pdf_batch_pages: 20 } })
    }

    if (path.startsWith('/api/visual-apps')) {
      if (state.turns && !main) return route.fulfill({ status: 404, json: { detail: '应用不可用' } })
      if (path === '/api/visual-apps/preferences' && method === 'GET') {
        return route.fulfill({ json: state.prefs })
      }
      if (path === '/api/visual-apps/preferences' && method === 'PUT') {
        state.prefs = { ...state.prefs, ...(body || {}) }
        return route.fulfill({ json: state.prefs })
      }
      if (path === '/api/visual-apps' && method === 'GET') {
        const sourceId = requestUrl.searchParams.get('source_id')
        const sourceKind = requestUrl.searchParams.get('kind')
        let apps = [...store.apps.values()]
        if (sourceKind || sourceId) {
          apps = apps.filter(app => (!sourceKind || app.source.kind === sourceKind)
            && (!sourceId || app.source.id === sourceId))
        }
        const items = apps.map(app => summaryResponse(app, app.versions.get(app.head)))
        return route.fulfill({ json: { items, cursor: null } })
      }
      if (path === '/api/visual-apps/jobs' && method === 'POST') {
        const payload = clone(body)
        if (state.failNextJobPost > 0) {
          state.failNextJobPost -= 1
          store.jobPosts.push({ payload, outcome: 'failed' })
          return route.fulfill({ status: 500, json: { detail: '模拟修改任务提交失败' } })
        }
        if (typeof payload.request_id === 'string' && store.jobsByRequest.has(payload.request_id)) {
          const old = store.jobsByRequest.get(payload.request_id)
          if (JSON.stringify(old.body) !== JSON.stringify(payload)) {
            store.jobPosts.push({ payload, outcome: 'conflict' })
            return route.fulfill({ status: 409, json: { detail: '请求编号已被使用' } })
          }
          store.jobPosts.push({ payload, outcome: 'duplicate' })
          return route.fulfill({ status: 202, json: clone(old.snapshot) })
        }
        let created
        if (payload.mode === 'edit') {
          const result = store.publishEdit(payload)
          if (result.error) {
            store.jobPosts.push({ payload, outcome: result.error === 409 ? 'conflict' : 'not_found' })
            return route.fulfill({ status: result.error, json: { detail: result.detail } })
          }
          created = result
          store.jobPosts.push({ payload, outcome: 'ready' })
          store.publishedEdits.push(payload)
        } else {
          created = store.publishNew(payload)
          store.jobPosts.push({ payload, outcome: 'ready', mode: 'new' })
          store.publishedEdits.push(payload)
        }
        const jobId = store.nextJobId()
        const snapshot = {
          job_id: jobId, status: 'ready', slots: [created.slot], cursor: 1, sequence: 1,
          code: null, clarification: null,
        }
        store.rememberJob(jobId, payload, snapshot)
        return route.fulfill({ status: 202, json: clone(snapshot) })
      }
      const jobMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)$/)
      if (jobMatch && method === 'GET') {
        const jobId = decodeURIComponent(jobMatch[1])
        const job = store.jobs.get(jobId)
        if (!job) return route.fulfill({ status: 404, json: { detail: '任务不可用' } })
        const hold = state.jobGetGate
        if (hold && !hold.released && (!hold.jobId || hold.jobId === jobId)) {
          if (!hold.jobId) hold.jobId = jobId
          hold.arrived()
          await hold.gate
        }
        return route.fulfill({ json: clone(job.snapshot) })
      }
      const cancelMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)\/cancel$/)
      if (cancelMatch && method === 'POST') {
        const job = store.jobs.get(decodeURIComponent(cancelMatch[1]))
        if (job) job.snapshot.status = 'cancelled'
        return route.fulfill({ json: clone(job?.snapshot || {}) })
      }
      const versionMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
      if (versionMatch && method === 'GET') {
        const app = store.apps.get(decodeURIComponent(versionMatch[1]))
        const record = app?.versions.get(Number(versionMatch[2]))
        if (!app || !record) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        return route.fulfill({ json: detailResponse(app, record) })
      }
      const versionsMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
      if (versionsMatch && method === 'GET') {
        const app = store.apps.get(decodeURIComponent(versionsMatch[1]))
        if (!app) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        const items = [...app.versions.keys()].sort((a, b) => b - a)
          .map(version => summaryResponse(app, app.versions.get(version)))
        return route.fulfill({ json: { items, cursor: null } })
      }
      const restoreMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/restore$/)
      if (restoreMatch && method === 'POST') {
        const appId = decodeURIComponent(restoreMatch[1])
        store.restoreBodies.push({ appId, body: clone(body) })
        const result = store.publishRestore({ appId, ...(body || {}) })
        if (result.error) return route.fulfill({ status: result.error, json: { detail: result.detail } })
        return route.fulfill({ json: detailResponse(result.app, result.record) })
      }
      const stateMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
      if (stateMatch && method === 'PUT') {
        const appId = decodeURIComponent(stateMatch[1])
        const version = Number(stateMatch[2])
        store.statePuts.push({ appId, version, body: clone(body) })
        if (state.failPuts.has(appId)) {
          state.failPuts.delete(appId)
          return route.abort('failed')
        }
        const app = store.apps.get(appId)
        const record = app?.versions.get(version)
        if (!app || !record) {
          store.statePutResults.push({ appId, version, ok: false, status: 404 })
          return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        }
        const current = record.state || {}
        if (body?.schema !== record.artifact.state_schema
          || body?.revision !== (current.revision ?? 0)
          || body?.last_seq <= (current.last_seq ?? -1)) {
          store.statePutResults.push({ appId, version, ok: false, status: 409 })
          return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
        }
        record.state = {
          schema: body.schema,
          revision: body.revision + 1,
          last_seq: body.last_seq,
          snapshot: clone(body.snapshot),
        }
        store.statePutResults.push({
          appId, version, ok: true, status: 200,
          revision: record.state.revision, state: clone(record.state),
        })
        return route.fulfill({ json: clone(record.state) })
      }
      const favoriteMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/favorite$/)
      if (favoriteMatch && method === 'PUT') {
        const app = store.apps.get(decodeURIComponent(favoriteMatch[1]))
        if (!app) return route.fulfill({ status: 404, json: { detail: '应用不可用' } })
        app.favorite = body?.favorite ? body.version : null
        return route.fulfill({ json: { version: body?.version, favorite: !!body?.favorite } })
      }
      state.unexpected.push({ method, path })
      return route.fulfill({ status: 404, json: { detail: '未模拟的实验接口' } })
    }

    state.unexpected.push({ method, path })
    return route.fulfill({ status: 404, json: { detail: '未模拟的接口' } })
  }

  page.route('**/*', routeHandler)

  return {
    store,
    state,
    holdNextJobGet,
    releaseJobGets,
    failNextPut(appId) { state.failPuts.add(appId) },
    failNextJobPost(times = 1) { state.failNextJobPost += times },
    jobPosts() { return store.jobPosts },
    publishedEdits() { return store.publishedEdits },
    statePuts() { return store.statePuts },
    restoreBodies() { return store.restoreBodies },
    unexpected() { return state.unexpected },
    setConversation(payload) {
      state.turns = payload.turns
      state.conversation = payload.conversation
    },
  }
}

function createPanelApi(page, origin, external) {
  const store = createTopicStore()
  const api = createStoreApi(store, origin, page, external)

  const turnsMap = new Map()
  const turnOrder = []
  let runtimeRevision = 10
  let nextTurn = 6

  function makeSnapshot(turnId, text) {
    return {
      conversation_id: 'chat-1', turn_id: turnId, course_id: 1, status: 'finished',
      revision: 1, generation: 0, execution_id: null, wait: null, artifacts: [],
      last_event_seq: 0, event_floor: 0, error: null,
      result: { response_text: text },
      cancel_requested: false,
      created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z',
      teaching_state_version: 0, strategy: null, hypotheses: [], budget: {}, expert_calls: [],
    }
  }

  function addTurn(turnId, message, text) {
    const snapshot = makeSnapshot(turnId, text)
    turnsMap.set(turnId, {
      conversation_id: 'chat-1', turn_id: turnId, status: 'finished', kind: 'auto',
      message, capability: 'tutor', revision: runtimeRevision, created_at: '2026-12-20T00:00:00Z',
      updated_at: '2026-12-20T00:00:00Z', last_event_seq: 0, wait_id: null, snapshot,
    })
    turnOrder.unshift(turnId)
  }

  for (const topic of TOPICS) {
    addTurn(topic.turnId, `给我演示一下${topic.key}。`, topic.message)
  }

  const turns = {
    accepts: [],
    map: turnsMap,
    order: turnOrder,
    createUserTurn(message) {
      const turnId = `t${nextTurn}`
      nextTurn += 1
      runtimeRevision += 1
      addTurn(turnId, message, `收到：${message}`)
      return { turn_id: turnId, revision: runtimeRevision }
    },
  }
  const conversation = {
    id: 'chat-1', course_id: 1, title: '五主题连续修改对话', revision: 10,
    archived_at: null, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z',
  }
  api.setConversation({ conversation, turns })
  return api
}

async function waitFor(check, timeout = 12000, interval = 25) {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (await check()) return
    await new Promise(done => setTimeout(done, interval))
  }
  throw new Error('等待条件超时')
}

async function waitFrameText(frame, selector, expected, timeout = 12000) {
  const started = Date.now()
  let last = null
  while (Date.now() - started < timeout) {
    last = await frame.locator(selector).textContent().catch(() => null)
    if (last === expected) return
    await new Promise(done => setTimeout(done, 25))
  }
  throw new Error(`iframe ${selector} 期望 ${expected}，实际 ${last}`)
}

function assertNoHorizontalOverflow(width, metrics) {
  assert.ok(metrics.scrollWidth <= metrics.clientWidth + 1,
    `${width}px 出现横向溢出: ${metrics.scrollWidth} > ${metrics.clientWidth}`)
}

function assertExternalBlocked(width, external) {
  const injected = external.filter(url => url.includes('kaspersky-labs.com'))
  const unexpected = external.filter(url => !url.includes('kaspersky-labs.com'))
  assert.deepEqual(unexpected, [], '页面不得加载任何外部请求')
  if (injected.length) console.log('[模拟]', width, '已拦截浏览器扩展注入请求', injected.length, '条')
}

function snapshotVersion(record) {
  return clone({
    version: record.version,
    parent: record.parent,
    title: record.title,
    instruction: record.instruction,
    favorite: record.favorite,
    created: record.created,
    artifact: record.artifact,
    verification: record.verification,
    state: record.state,
  })
}

function snapshotApp(app) {
  return {
    id: app.id,
    source: clone(app.source),
    title: app.title,
    head: app.head,
    favorite: app.favorite,
    versions: [...app.versions.keys()].sort((a, b) => a - b)
      .map(version => snapshotVersion(app.versions.get(version))),
  }
}

async function workspaceTargetEntries(page) {
  return await page.evaluate(() => {
    const out = {}
    for (let index = 0; index < sessionStorage.length; index += 1) {
      const key = sessionStorage.key(index)
      if (key && key.includes('workspace-target')) out[key] = sessionStorage.getItem(key)
    }
    return out
  })
}

async function runPanelScenario(browser, origin, width) {
  const context = await browser.newContext({ viewport: { width, height: 900 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = []
  const external = []
  page.on('pageerror', error => { errors.push(error.message); console.error('pageerror:', error.message) })
  page.on('dialog', dialog => dialog.accept())
  const api = createPanelApi(page, origin, external)
  const store = api.store
  let failureStage = '初始化'
  const seenRequestIds = new Set()
  const roundStartedAt = Date.now()

  function snapshotOtherApps(excludedIds) {
    const excluded = new Set(Array.isArray(excludedIds) ? excludedIds : [excludedIds])
    const out = {}
    for (const [id, app] of store.apps) {
      if (excluded.has(id)) continue
      out[id] = snapshotApp(app)
    }
    return out
  }

  await page.goto(origin + '/panel')
  await page.waitForFunction(() => window.__panelReady === true)
  for (const topic of TOPICS) {
    await page.getByText(topic.message, { exact: true }).waitFor()
  }

  const targetBar = page.locator('[data-testid="workspace-target-bar"]')
  const composer = page.getByLabel('学习助手输入')
  const sendButton = page.getByRole('button', { name: '发送', exact: true })
  const messageOf = topic => page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: topic.message }).first()

  async function waitTargetLabel(text) {
    await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-current')
      .textContent().catch(() => '')) || '').includes(text))
  }

  async function waitComposerReady() {
    await waitFor(() => composer.isEnabled())
  }

  async function selectTarget(topic, version) {
    const message = messageOf(topic)
    const toggle = message.getByRole('button', { name: '选择修改目标', exact: true })
    await toggle.waitFor()
    await toggle.click()
    const candidate = message.locator('.runtime-workspace-target-list')
      .getByRole('button', { name: `${topic.title} · v${version}（回合 ${topic.turnId}）`, exact: true })
    await candidate.waitFor()
    await candidate.click()
    await waitTargetLabel(`${topic.title} · v${version}（回合 ${topic.turnId}）`)
  }

  async function openInitialVersion(topic) {
    const message = messageOf(topic)
    const lab = message.locator('.lab')
    const expand = lab.getByRole('button', { name: '互动实验', exact: true })
    if (await expand.isVisible().catch(() => false)) await expand.click()
    await lab.getByRole('region', { name: '实验版本管理' }).waitFor()
    const openButton = lab.getByRole('button', { name: `${topic.title} · v1`, exact: true }).first()
    await openButton.waitFor()
    await openButton.click()
    await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
      === `${topic.title} · v1`)
    await waitFrameText(message.frameLocator(`iframe[title="${topic.title}"]`), '#ops', '0')
  }

  async function runRound(topic, round) {
    const instruction = topic.instructions[round - 1]
    const message = messageOf(topic)
    const lab = message.locator('.lab')
    const frame = message.frameLocator(`iframe[title="${topic.title}"]`)
    const app = store.apps.get(topic.appId)
    const base = app.versions.get(round)
    assert.ok(base, `主题 ${topic.key} 第 ${round} 轮基版 v${round} 存在`)
    let finishActivation
    const injected = topic.key === '共享栈' && round === 3
    // 共享栈第 3 轮保存失败后重试会多消耗一次 last_seq，并由新版本继续继承。
    const savedLastSeq = round + (topic.key === '共享栈' && round >= 3 ? 1 : 0)
    const before = {
      oldVersions: [...app.versions.values()].map(snapshotVersion),
      otherApps: snapshotOtherApps(topic.appId),
      baseTested: clone(base.verification.tested),
      statePuts: api.statePuts().length,
      statePutResults: store.statePutResults.length,
      jobPosts: api.jobPosts().length,
      published: api.publishedEdits().length,
    }
    let stage = '打开当前版本界面'
    let jobHold = null
    try {
      await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
        === `${topic.title} · v${round}`)
      await waitFrameText(frame, '#ops', String(round - 1))
      stage = '在真实 iframe 中触发状态变更'
      const targetButton = frame.locator('#act')
      finishActivation = await observeActivation(page, targetButton, frame.owner(), '/versions/' + round + '/state')
      await clickStable(page,targetButton)
      await waitFrameText(frame, '#ops', String(round))
      stage = '提交连续修改'
      await waitComposerReady()
      await composer.fill(instruction)
      if (injected) api.failNextPut(topic.appId)
      // 暂缓任务结果读取，稳定观测保存回执、目标更新和自动打开的新版本。
      jobHold = api.holdNextJobGet()
      await sendButton.click()
      if (injected) {
        stage = '保存失败阻断修改任务'
        await waitFor(() => api.statePuts().length === before.statePuts + 1)
        await targetBar.locator('.runtime-workspace-target-error')
          .filter({ hasText: '状态未同步' }).waitFor()
        assert.equal(api.jobPosts().length, before.jobPosts, '保存失败不得提交修改任务')
        assert.equal(store.statePutResults.length, before.statePutResults, '失败保存不得写入服务端状态')
        assert.equal(app.head, round, '保存失败时原版本保持不变')
        stage = '点击重试同步'
        const retrySync = message.locator('.lab article')
          .getByRole('button', { name: '重试同步', exact: true })
        await retrySync.waitFor()
        await retrySync.click()
        await waitFor(() => store.statePutResults.length === before.statePutResults + 1)
        await waitFrameText(frame, '#ack', `saved:r${round + 1}`)
        stage = '点击重试修改'
        const retryEdit = targetBar.getByRole('button', { name: '重试修改', exact: true })
        await retryEdit.waitFor()
        await retryEdit.click()
      }
      stage = '校验状态保存结果'
      await waitFor(() => api.statePuts().length === before.statePuts + (injected ? 2 : 1))
      const put = api.statePuts().at(-1)
      assert.equal(put.appId, topic.appId, '状态只保存到当前主题应用')
      assert.equal(put.version, round, '状态保存到当前修改目标版本')
      assert.deepEqual(put.body, {
        schema: 's', revision: round, last_seq: savedLastSeq,
        snapshot: { topic: topic.key, ops: round },
      })
      await waitFor(() => store.statePutResults.length === before.statePutResults + 1)
      const activation = await finishActivation()
      finishActivation = null
      console.log('[模拟][鼠标链路]', JSON.stringify({width, round, topic:topic.key, ...activation}))
      assert.deepEqual(activation.buttons, {down:1, up:1, click:1})
      assert.ok(activation.messages >= 1 && activation.puts >= 1)
      const putResult = store.statePutResults.at(-1)
      assert.equal(putResult.ok, true, '状态保存成功')
      assert.equal(putResult.revision, round + 1, '状态修订递增')
      await waitFrameText(frame, '#ack', `saved:r${round + 1}`)
      stage = '校验修改请求与发布结果'
      await waitFor(() => api.jobPosts().length === before.jobPosts + 1)
      const attempt = api.jobPosts().at(-1)
      assert.equal(attempt.outcome, 'ready', '修改任务应发布成功')
      const edit = attempt.payload
      assert.equal(edit.mode, 'edit')
      assert.equal(edit.source.kind, 'workspace')
      assert.equal(edit.source.id, topic.turnId)
      assert.equal(edit.app_id, topic.appId)
      assert.equal(edit.base_version, round)
      assert.equal(edit.state_revision, round + 1)
      assert.equal(edit.instruction, instruction)
      assert.equal(edit.force_new, false)
      assert.ok(typeof edit.request_id === 'string' && edit.request_id.length > 0)
      assert.ok(!seenRequestIds.has(edit.request_id), '连续修改请求编号不得重复')
      seenRequestIds.add(edit.request_id)
      assert.equal(api.publishedEdits().length, before.published + 1)
      await jobHold.arrived
      jobHold.release()
      jobHold = null
      stage = '校验目标与发布通知'
      await waitTargetLabel(`${topic.title} · v${round + 1}（回合 ${topic.turnId}）`)
      await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-notice')
        .textContent().catch(() => '')) || '').includes(`修改已发布：${topic.title} · v${round + 1}`))
      assert.equal(app.head, round + 1)
      assert.equal(app.versions.size, round + 1)
      const record = app.versions.get(round + 1)
      assert.equal(record.parent, round)
      assert.equal(record.instruction, instruction)
      assert.deepEqual(record.state, {
        schema: 's', revision: round + 1, last_seq: savedLastSeq,
        snapshot: { topic: topic.key, ops: round },
      })
      assert.deepEqual(record.verification.tested, [...before.baseTested, instruction])
      assert.ok(record.verification.tested.includes(before.baseTested[0]), '历史验证记录保留，功能正确性另验')
      stage = '校验旧版本和其他主题不被串写'
      const expectedSavedState = {
        schema: 's', revision: round + 1, last_seq: savedLastSeq,
        snapshot: { topic: topic.key, ops: round },
      }
      for (const prev of before.oldVersions) {
        const now = app.versions.get(prev.version)
        assert.ok(now, `旧版本 v${prev.version} 保留`)
        if (prev.version === round) {
          // 本轮基版先保存真实操作状态，只允许状态修订与快照更新，其余内容不变。
          assert.deepEqual(now.state, expectedSavedState)
          assert.deepEqual(snapshotVersion({ ...now, state: prev.state }), prev,
            `基版 v${round} 除本轮状态保存外不得被改写`)
        } else {
          assert.deepEqual(snapshotVersion(now), prev, `旧版本 v${prev.version} 不被本轮覆盖`)
        }
      }
      assert.deepEqual(snapshotOtherApps(topic.appId), before.otherApps, '其他主题版本不被串写')
      stage = '校验自动打开新版本并恢复状态'
      await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
        === `${topic.title} · v${round + 1}`)
      await waitFrameText(frame, '#ops', String(round))
      console.log('[模拟][逐轮]', JSON.stringify(redactValue({
        mode: '模拟', width, topic: topic.key, round, instruction,
        target: `${topic.title} · v${round + 1}（回合 ${topic.turnId}）`,
        revision: {
          baseVersion: round, version: round + 1,
          baseStateRevision: round, savedRevision: round + 1,
          snapshot: clone(record.state.snapshot),
        },
        oldFeatures: {
          retainedVersions: round,
          retainedTested: record.verification.tested.length - 1,
          oldVersionsUnchanged: true,
          otherTopicsUnchanged: true,
        },
        saveResult: {
          putStatus: putResult.status, ack: `saved:r${round + 1}`,
          job: attempt.outcome, published: true,
        },
        injected: injected ? '状态保存失败→重试同步→重试修改' : undefined,
      })))
    } catch (error) {
      if (jobHold) {
        jobHold.release()
        jobHold = null
      }
      const diagnostics = {}
      if (finishActivation) diagnostics.activation = await finishActivation()
      try {
        diagnostics.articleStatus = await message.locator('.lab article strong').allTextContents()
        diagnostics.labAlerts = await message.locator('.lab [role="alert"]').allTextContents()
        diagnostics.iframeCount = await message.locator('.lab iframe').count()
        diagnostics.ack = await frame.locator('#ack').textContent({ timeout: 200 }).catch(() => null)
        diagnostics.ops = await frame.locator('#ops').textContent({ timeout: 200 }).catch(() => null)
        diagnostics.lastPuts = api.statePuts().slice(-3).map(item => ({
          appId: item.appId, version: item.version, body: item.body,
        }))
        diagnostics.lastPutResults = store.statePutResults.slice(-3)
        diagnostics.lastJobs = api.jobPosts().slice(-3).map(item => ({
          appId: item.payload?.app_id, outcome: item.outcome,
          baseVersion: item.payload?.base_version, stateRevision: item.payload?.state_revision,
        }))
        diagnostics.appHead = app.head
        diagnostics.targetLabel = await targetBar.locator('.runtime-workspace-target-current')
          .textContent({ timeout: 200 }).catch(() => null)
        diagnostics.targetError = await targetBar.locator('.runtime-workspace-target-error')
          .textContent({ timeout: 200 }).catch(() => null)
        diagnostics.targetNotice = await targetBar.locator('.runtime-workspace-target-notice')
          .textContent({ timeout: 200 }).catch(() => null)
      } catch {}
      console.error('[模拟][失败定位]', JSON.stringify(redactValue({
        mode: '模拟', width, topic: topic.key, round, instruction, stage,
        appId: topic.appId, sourceTurn: topic.turnId,
        message: error?.message || String(error),
        diagnostics,
      })))
      await page.screenshot({ path: join(tmpdir(), `gui-v1-w10d-fail-${width}-${topic.key}-r${round}.png`) })
        .catch(() => {})
      throw error
    }
  }

  console.log(`[模拟][开始] width=${width} 五主题连续修改，全部使用模拟接口与合成数据`)
  failureStage = '五主题连续十轮修改'
  try {
    for (const topic of TOPICS) {
      await selectTarget(topic, 1)
      await openInitialVersion(topic)
      for (let round = 1; round <= 10; round += 1) {
        await runRound(topic, round)
      }
      const app = store.apps.get(topic.appId)
      assert.equal(app.head, 11)
      assert.equal(app.versions.size, 11)
      assert.equal(app.versions.get(11).verification.tested.length, 11)
      console.log('[模拟][主题完成]', JSON.stringify(redactValue({
        mode: '模拟', width, topic: topic.key, rounds: 10,
        head: app.head, versions: app.versions.size,
        retainedTested: app.versions.get(11).verification.tested.length,
        successfulRounds: app.head - 1, oldFeatureRetentionRate: null,
      })))
    }

    // 迟到响应 + 切换目标：旧任务晚到不得覆盖新目标，也不得向新目标串写。
    failureStage = '迟到响应与跨目标串写'
    {
      const tree = TOPICS[2]
      const queue = TOPICS[1]
      const messageQueue = messageOf(queue)
      const treeApp = store.apps.get(tree.appId)
      const queueApp = store.apps.get(queue.appId)
      const before = {
        tree: snapshotApp(treeApp),
        queue: snapshotApp(queueApp),
        others: snapshotOtherApps([tree.appId, queue.appId]),
        jobPosts: api.jobPosts().length,
        published: api.publishedEdits().length,
        statePuts: api.statePuts().length,
      }
      await selectTarget(tree, 11)
      await waitComposerReady()
      const hold = api.holdNextJobGet()
      const lateInstruction = '把节点字体大小调整为 20'
      await composer.fill(lateInstruction)
      await sendButton.click()
      await waitFor(() => api.jobPosts().length === before.jobPosts + 1)
      const lateAttempt = api.jobPosts().at(-1)
      assert.equal(lateAttempt.outcome, 'ready')
      assert.equal(lateAttempt.payload.app_id, tree.appId)
      assert.equal(lateAttempt.payload.base_version, 11)
      assert.equal(lateAttempt.payload.state_revision, 11)
      await hold.arrived
      await selectTarget(queue, 11)
      assert.equal(treeApp.head, 12)
      assert.equal(queueApp.head, 11)
      hold.release()
      await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-notice')
        .textContent().catch(() => '')) || '').includes(`修改已发布：${tree.title} · v12`))
      await waitFor(async () => (await targetBar.locator('.runtime-workspace-target-actions [role="status"]').count()) === 0)
      await waitTargetLabel(`${queue.title} · v11（回合 ${queue.turnId}）`)
      const entries = await workspaceTargetEntries(page)
      assert.equal(Object.keys(entries).length, 1)
      const stored = Object.values(entries)[0]
      assert.ok(!stored.includes(lateInstruction), '本地目标缓存不得包含修改原文')
      assert.deepEqual(JSON.parse(stored), {
        sourceTurn: queue.turnId, appId: queue.appId, version: 11,
      })
      assert.equal(await messageQueue.locator('[data-testid="workspace-target-turn-t2"]').count(), 1)
      const crossWrites = api.jobPosts().slice(before.jobPosts + 1)
        .filter(item => item.payload.app_id === queue.appId)
      assert.equal(crossWrites.length, 0, '迟到响应后不得向新目标串写修改任务')
      assert.equal(api.publishedEdits().length, before.published + 1)
      assert.equal(treeApp.head, 12)
      assert.equal(treeApp.versions.size, 12)
      assert.equal(treeApp.versions.get(12).instruction, lateInstruction)
      assert.deepEqual(snapshotVersion(treeApp.versions.get(11)), before.tree.versions[10])
      assert.deepEqual(snapshotApp(queueApp), before.queue)
      assert.deepEqual(snapshotOtherApps([tree.appId, queue.appId]), before.others)
      assert.equal(api.statePuts().length, before.statePuts, '迟到路径不得向新目标写入状态')
      assert.equal(api.jobPosts().length, before.jobPosts + 1, '迟到路径只提交一次修改任务')
      console.log('[模拟][异常路径]', JSON.stringify(redactValue({
        mode: '模拟', width, path: '迟到响应与切换目标',
        lateTopic: tree.key, lateHead: treeApp.head,
        targetAfter: `${queue.title} · v11（回合 ${queue.turnId}）`,
        targetPersisted: JSON.parse(stored), crossWrites: 0,
      })))
    }

    // 修改任务提交失败（不确定）重试：沿用同一请求编号，不重复发布、不改写其他主题。
    failureStage = '修改任务失败重试'
    {
      const queue = TOPICS[1]
      const queueApp = store.apps.get(queue.appId)
      const before = {
        app: snapshotApp(queueApp),
        others: snapshotOtherApps(queue.appId),
        jobPosts: api.jobPosts().length,
        published: api.publishedEdits().length,
        statePuts: api.statePuts().length,
      }
      api.failNextJobPost(1)
      await waitComposerReady()
      const instruction = '增加队列清空按钮'
      await composer.fill(instruction)
      await sendButton.click()
      await waitFor(() => api.jobPosts().length === before.jobPosts + 1)
      const failedAttempt = api.jobPosts().at(-1)
      assert.equal(failedAttempt.outcome, 'failed')
      assert.equal(failedAttempt.payload.instruction, instruction)
      assert.equal(failedAttempt.payload.app_id, queue.appId)
      assert.equal(failedAttempt.payload.base_version, 11)
      assert.equal(failedAttempt.payload.state_revision, 11)
      await targetBar.locator('.runtime-workspace-target-error')
        .filter({ hasText: '无法确认修改是否已提交，请重试同一请求。' }).waitFor()
      const retryButton = targetBar.getByRole('button', { name: '重试修改', exact: true })
      await retryButton.waitFor()
      assert.equal(api.publishedEdits().length, before.published, '提交失败不得发布新版本')
      assert.deepEqual(snapshotApp(queueApp), before.app, '失败后原应用保持不变')
      assert.deepEqual(snapshotOtherApps(queue.appId), before.others)
      assert.equal(api.statePuts().length, before.statePuts)
      await retryButton.click()
      await waitFor(() => api.jobPosts().length === before.jobPosts + 2)
      const retryAttempt = api.jobPosts().at(-1)
      assert.equal(retryAttempt.outcome, 'ready')
      assert.equal(retryAttempt.payload.request_id, failedAttempt.payload.request_id,
        '不确定失败重试沿用同一请求编号')
      assert.deepEqual(retryAttempt.payload, failedAttempt.payload)
      assert.equal(api.publishedEdits().length, before.published + 1)
      await waitTargetLabel(`${queue.title} · v12（回合 ${queue.turnId}）`)
      await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-notice')
        .textContent().catch(() => '')) || '').includes(`修改已发布：${queue.title} · v12`))
      assert.equal(queueApp.head, 12)
      assert.equal(queueApp.versions.size, 12)
      const record = queueApp.versions.get(12)
      assert.equal(record.parent, 11)
      assert.equal(record.instruction, instruction)
      assert.equal(record.state.revision, 11)
      for (const prev of before.app.versions) {
        assert.deepEqual(snapshotVersion(queueApp.versions.get(prev.version)), prev,
          `失败重试不得改写旧版本 v${prev.version}`)
      }
      assert.deepEqual(snapshotOtherApps(queue.appId), before.others)
      console.log('[模拟][异常路径]', JSON.stringify(redactValue({
        mode: '模拟', width, path: '修改任务提交失败后重试',
        instruction, reusedRequestId: retryAttempt.payload.request_id === failedAttempt.payload.request_id,
        publishedHead: queueApp.head, retainedOldVersions: queueApp.versions.size - 1,
        crossWrites: 0,
      })))
    }

    // 恢复旧版本：真实版本中心恢复为新版，保留全部历史版本且不串写其他主题。
    failureStage = '恢复旧版本'
    {
      const topic = TOPICS[0]
      const message = messageOf(topic)
      const lab = message.locator('.lab')
      const app = store.apps.get(topic.appId)
      const before = {
        app: snapshotApp(app),
        others: snapshotOtherApps(topic.appId),
        targetLabel: ((await targetBar.locator('.runtime-workspace-target-current')
          .textContent().catch(() => '')) || '').trim(),
      }
      const oldVersionSnapshot = before.app.versions.find(item => item.version === 2).state
      const oldVersionOps = String(oldVersionSnapshot.snapshot.ops)
      assert.equal(app.head, 11)
      await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
        === `${topic.title} · v11`)
      await lab.locator('article').getByRole('button', { name: '各版记录', exact: true }).click()
      const oldVersionButton = lab.getByRole('button', { name: `${topic.title} · v2`, exact: true }).first()
      await oldVersionButton.waitFor()
      await oldVersionButton.click()
      await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
        === `${topic.title} · v2`)
      const frame = message.frameLocator(`iframe[title="${topic.title}"]`)
      await waitFrameText(frame, '#ops', oldVersionOps)
      const restoreButton = lab.locator('article')
        .getByRole('button', { name: '恢复为新版', exact: true })
      await restoreButton.waitFor()
      await restoreButton.click()
      await waitFor(() => store.restoreBodies.length === 1)
      const restoreBody = store.restoreBodies[0]
      assert.equal(restoreBody.appId, topic.appId)
      assert.equal(restoreBody.body.target_version, 2)
      assert.equal(restoreBody.body.expected_head, 11)
      assert.ok(typeof restoreBody.body.request_id === 'string' && restoreBody.body.request_id.length > 0)
      await lab.locator('[role="status"]')
        .filter({ hasText: '已将 v2 恢复为新版 v12，历史版本已保留。' }).waitFor()
      await waitFor(async () => (await lab.locator('article strong').first().textContent().catch(() => ''))
        === `${topic.title} · v12`)
      await waitFrameText(frame, '#ops', oldVersionOps)
      assert.equal(app.head, 12)
      assert.equal(app.versions.size, 12)
      const restored = app.versions.get(12)
      const oldVersion = app.versions.get(2)
      assert.equal(restored.parent, 11)
      assert.equal(restored.instruction, '恢复自 v2')
      assert.deepEqual(restored.artifact, oldVersion.artifact)
      assert.deepEqual(restored.state, oldVersion.state)
      assert.deepEqual(restored.state.snapshot, oldVersionSnapshot.snapshot)
      for (const prev of before.app.versions) {
        assert.deepEqual(snapshotVersion(app.versions.get(prev.version)), prev,
          `恢复旧版不得改写历史版本 v${prev.version}`)
      }
      assert.deepEqual(snapshotOtherApps(topic.appId), before.others)
      const targetLabelAfter = ((await targetBar.locator('.runtime-workspace-target-current')
        .textContent().catch(() => '')) || '').trim()
      assert.equal(targetLabelAfter, before.targetLabel, '恢复旧版不改变当前修改目标')
      console.log('[模拟][异常路径]', JSON.stringify(redactValue({
        mode: '模拟', width, path: '恢复旧版本',
        appId: topic.appId, targetVersion: 2, restoredVersion: 12,
        retainedHistoricalVersions: 11, restoredSnapshot: clone(restored.state.snapshot),
        oldVersionsUnchanged: true, otherTopicsUnchanged: true,
      })))
    }

    failureStage = '宽度收尾检查'
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }))
    assertNoHorizontalOverflow(width, metrics)
    assert.deepEqual(api.unexpected(), [])
    assert.deepEqual(errors, [])
    assertExternalBlocked(width, external)
    const unexpectedExternal = external.filter(url => !url.includes('kaspersky-labs.com'))
    const elapsed = ((Date.now() - roundStartedAt) / 1000).toFixed(1)
    console.log('[模拟][宽度完成]', JSON.stringify(redactValue({
      mode: '模拟', width, topics: TOPICS.length, rounds: TOPICS.length * 10,
      successfulRounds: TOPICS.length * 10, oldFeatureRetentionRate: null,
      failureRetries: 2, lateResponses: 1, restores: 1,
      elapsedSeconds: Number(elapsed), externalRequests: unexpectedExternal.length,
      injectedBrowserRequests: external.length - unexpectedExternal.length,
    })))
  } catch (error) {
    api.releaseJobGets()
    console.error('[模拟][失败定位]', JSON.stringify(redactValue({
      mode: '模拟', width, stage: failureStage,
      message: error?.message || String(error),
    })))
    throw error
  } finally {
    await context.close()
  }
}

console.log('[模拟] 本脚本全部使用手写静态夹具、模拟接口与合成数据，不访问真实账号、模型、数据库或正式评测题。')
const cache = mkdtempSync(join(tmpdir(), 'gui-v1-w10d-vite-'))
const server = await createServer({
  configFile: false,
  root: FRONTEND_ROOT,
  cacheDir: cache,
  resolve: { alias: { '@': resolve(FRONTEND_ROOT, 'src') } },
  server: { host: '127.0.0.1', port: 0, strictPort: true },
  plugins: [vue(), {
    name: 'gui-v1-w10d-fixture',
    configureServer(s) {
      s.middlewares.use(async (req, res, next) => {
        const path = (req.url || '').split('?')[0]
        if (path !== '/panel') return next()
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml('/panel', PANEL_FIXTURE))
      })
    },
  }],
})

let browser
try {
  await server.listen()
  const origin = server.resolvedUrls.local[0].replace(/\/$/, '')
  assert.ok(origin.startsWith('http://127.0.0.1:'), '只使用本机随机端口')
  console.log('[模拟][服务] origin:', origin)
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })
  for (const width of [390, 768, 1366]) {
    await runPanelScenario(browser, origin, width)
  }
  console.log('[模拟][全部通过] 390/768/1366 五主题 × 十轮与异常路径通过；不代表真实模型或真实账号结论。')
} finally {
  await browser?.close()
  await server.close()
  rmSync(cache, { recursive: true, force: true })
}
