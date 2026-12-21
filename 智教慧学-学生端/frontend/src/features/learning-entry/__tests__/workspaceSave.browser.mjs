import assert from 'node:assert/strict'
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'
import { createServer as createNetServer } from 'node:net'

// 真实 RuntimeChatPanel / VisualLab / AppFrame 与手写静态夹具、模拟接口，不访问真实账号或模型制品。
const TOKEN_1 = 'x.eyJzdWIiOiIxIn0.x'
const TOKEN_2 = 'x.eyJzdWIiOiIyIn0.x'
const STACK_HTML = `<button id="counter">0</button><output id="ack"></output>
<script>
const counter=document.getElementById('counter'),ack=document.getElementById('ack')
counter.onclick=()=>{const n=Number(counter.textContent)+1;counter.textContent=String(n);LearningUI.stateChanged({n})}
LearningUI.on('restore',state=>{counter.textContent=String(state.n??0)})
LearningUI.on('saveAck',payload=>{ack.textContent='saved:r'+payload.revision})
</script>`

const STYLE = `<style>
:root{--bg-primary:#14161f;--bg-secondary:#1d2030;--bg-content:#161927;--bg-card:#1d2030;--bg-container:#1d2030;
--bg-divider:#3b4058;--border-strong:#4a5069;--border-subtle:#343950;--text-primary:#e8eaf3;--text-secondary:#aab0c8;
--text-tertiary:#858ca8;--color-primary:#f5c2e7;--color-on-primary:#14161f;--accent-soft:#3a2545;--accent-border:#6c4d7b;
--orange:#f9b57a;--red:#f38ba8;--radius-lg:14px;--radius-sm:8px;--font-sans:system-ui,sans-serif}
html,body{margin:0;min-height:100%;background:var(--bg-primary);color:var(--text-primary);font-family:var(--font-sans)}
body{padding:8px}
.fixture{max-width:980px;margin:0 auto;min-width:0}
.harness{max-width:980px;margin:0 auto;min-width:0}
.ws-debug{margin:4px 0;font-size:12px;color:var(--text-secondary);overflow-wrap:anywhere}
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

const HARNESS_FIXTURE = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${STYLE}</head>
<body><div id="root" class="harness"></div>
<script>localStorage.token='${TOKEN_1}';sessionStorage.clear()</script>
<script type="module">
import { createApp, h, onBeforeUnmount, ref } from 'vue'
import { useWorkspaceLabs } from '/src/features/learning-entry/useWorkspaceLabs.ts'
import { workspaceTargetLabel } from '/src/features/learning-entry/workspaceTarget.ts'
import AppFrame from '/src/features/visual-apps/AppFrame.vue'
const Root={
  setup(){
    const frames=ref([]), disabled=ref(false), scope=ref(0), enabled=ref(true)
    let seq=0
    const legacy={manual(){},auto(){},retry(){},reset(){},clearFallback(){}}
    const labs=useWorkspaceLabs(legacy,()=>scope.value,()=>enabled.value,{
      pollMs:20,targetStorageKey:()=>'workspace-target:ws-harness',
      requestId:()=>'hreq-'+(++seq),
    })
    const target=()=>labs.workspaceTarget.value?JSON.parse(JSON.stringify(labs.workspaceTarget.value)):null
    const storage=()=>{try{return sessionStorage.getItem('workspace-target:ws-harness')}catch{return null}}
    window.__ws={
      setFrames(list){frames.value=(list||[]).map(item=>({key:item.key,detail:item.detail}))},
      setDisabled(value){disabled.value=!!value},
      setEnabled(value){enabled.value=!!value},
      select(value){return labs.selectWorkspaceTarget(value)},
      submit(text,turns){return labs.submitWorkspaceModification(text,{turns:turns||[]})},
      retry(){return labs.retryWorkspaceModification()},
      cancel(){labs.cancelWorkspaceModification()},
      clearTarget(){labs.clearWorkspaceTarget()},
      resume(){labs.resumeWorkspaceQueue()},
      reset(clear){labs.resetLabs(clear===true)},
      switchAccount(token){try{localStorage.token=token}catch{};scope.value+=1;labs.resetLabs(true)},
      state(){return {target:target(),error:labs.workspaceError.value,notice:labs.workspaceNotice.value,busy:labs.workspaceBusy.value,queued:labs.workspaceQueuedCount.value,retryable:labs.workspaceRetryable.value,storage:storage()}},
    }
    onBeforeUnmount(()=>labs.resetLabs(true))
    return ()=>h('div',{class:'harness-body'},[
      ...frames.value.map(item=>h(AppFrame,{key:item.key,detail:item.detail,disabled:disabled.value})),
      h('p',{id:'ws-target',class:'ws-debug'},labs.workspaceTarget.value?workspaceTargetLabel(labs.workspaceTarget.value):'无修改目标'),
      h('p',{id:'ws-error',class:'ws-debug'},labs.workspaceError.value),
      h('p',{id:'ws-notice',class:'ws-debug'},labs.workspaceNotice.value),
    ])
  }
}
createApp(Root).mount('#root')
window.__wsReady=true
</script></body></html>`

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

function deferred() {
  let resolveFn
  let rejectFn
  const promise = new Promise((resolve, reject) => {
    resolveFn = resolve
    rejectFn = reject
  })
  return { promise, resolve: resolveFn, reject: rejectFn }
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
    state: record.state ? clone(record.state) : null,
  }
}

function summaryResponse(app, record) {
  const detail = detailResponse(app, record)
  delete detail.artifact
  delete detail.state
  return detail
}

function createVisualStore(initial) {
  const apps = new Map()
  const jobs = new Map()
  const jobsByRequest = new Map()
  const allJobBodies = []
  const editBodies = []
  const statePuts = []
  const detailGets = []
  const listGets = []
  const cancelBodies = []
  let nextApp = 0
  let jobSeq = 0

  function addApp(id, { sourceTurn, title, versions, html = STACK_HTML }) {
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
        verification: { tested: ['计数'], checks: [], data_policy: 'illustrative' },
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
    const revision = base.state?.revision ?? 0
    if (body.state_revision !== revision) return { error: 409, detail: '状态冲突' }
    const version = app.head + 1
    const next = {
      version,
      parent: base.version,
      title: base.title,
      instruction: body.instruction,
      favorite: false,
      created: version,
      artifact: clone(base.artifact),
      verification: clone(base.verification),
      state: null,
    }
    app.versions.set(version, next)
    app.head = version
    app.updated = ++nextApp
    return { version, slot: { slot_id: `slot-${version}`, status: 'ready', app_id: app.id, version } }
  }

  function publishNew(body) {
    const id = `app-new-${++nextApp}`
    const app = addApp(id, {
      sourceTurn: body.source.id,
      title: body.instruction ? body.instruction.slice(0, 12) : '新实验',
      versions: [{ version: 1, state: null, instruction: body.instruction || '' }],
    })
    return { version: 1, app, slot: { slot_id: `slot-${app.id}-1`, status: 'ready', app_id: app.id, version: 1 } }
  }

  function nextJobId() { return `job-${++jobSeq}` }
  function rememberJob(jobId, body, snapshot) {
    const job = { id: jobId, body: clone(body), snapshot }
    jobs.set(jobId, job)
    if (typeof body?.request_id === 'string') jobsByRequest.set(body.request_id, job)
    return job
  }

  const store = {
    apps, jobs, jobsByRequest, allJobBodies, editBodies, statePuts, detailGets, listGets, cancelBodies,
    addApp, publishEdit, publishNew, nextJobId, rememberJob,
    get nextJobSeq() { return jobSeq },
  }
  for (const item of initial || []) addApp(item.id, item)
  return store
}

function createStoreApi(store, origin, page, external) {
  const state = {
    putHolds: new Map(),
    detailHolds: [],
    listHolds: [],
    editHold: null,
    failPuts: new Set(),
    forceEditConflict: 0,
    unexpected: [],
    prefs: { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' },
    conversation: null,
    turns: null,
  }

  function holdNextPut(appId) {
    let release
    let arrivedResolve
    const gate = new Promise(done => { release = done })
    const arrived = new Promise(done => { arrivedResolve = done })
    state.putHolds.set(appId, { gate, arrived: arrivedResolve })
    return { arrived, release: () => release() }
  }
  function holdNextDetail(appId, version, options = {}) {
    let release
    let arrivedResolve
    const gate = new Promise(done => { release = done })
    const arrived = new Promise(done => { arrivedResolve = done })
    const entry = { appId, version, skip: options.skip ?? 0, gate, arrived: arrivedResolve }
    state.detailHolds.push(entry)
    return { arrived, release: () => release() }
  }
  function holdNextList(sourceId) {
    let release
    let arrivedResolve
    const gate = new Promise(done => { release = done })
    const arrived = new Promise(done => { arrivedResolve = done })
    state.listHolds.push({ sourceId, gate, arrived: arrivedResolve })
    return { arrived, release: () => release() }
  }
  function holdNextEditPost(mode = 'normal') {
    let release
    let arrivedResolve
    const gate = new Promise(done => { release = done })
    const arrived = new Promise(done => { arrivedResolve = done })
    state.editHold = { mode, gate, arrived: arrivedResolve }
    return { arrived, release: () => release() }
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
        store.listGets.push({ sourceId, sourceKind })
        let apps = [...store.apps.values()]
        if (sourceId || sourceKind) {
          apps = apps.filter(app => (!sourceKind || app.source.kind === sourceKind)
            && (!sourceId || app.source.id === sourceId))
        }
        const items = apps.map(app => summaryResponse(app, app.versions.get(app.head)))
        let holdIndex = -1
        for (let index = 0; index < state.listHolds.length; index += 1) {
          const hold = state.listHolds[index]
          if (!hold.sourceId || hold.sourceId === sourceId) { holdIndex = index; break }
        }
        if (holdIndex >= 0) {
          const hold = state.listHolds.splice(holdIndex, 1)[0]
          hold.arrived()
          await hold.gate
        }
        return route.fulfill({ json: { items, cursor: null } })
      }
      if (path === '/api/visual-apps/jobs' && method === 'POST') {
        const payload = clone(body)
        store.allJobBodies.push(payload)
        if (payload.mode === 'edit') store.editBodies.push(payload)
        if (typeof payload.request_id === 'string' && store.jobsByRequest.has(payload.request_id)) {
          const old = store.jobsByRequest.get(payload.request_id)
          if (JSON.stringify(old.body) !== JSON.stringify(payload)) {
            return route.fulfill({ status: 409, json: { detail: '请求编号已被使用' } })
          }
          return route.fulfill({ status: 202, json: clone(old.snapshot) })
        }
        let created
        if (payload.mode === 'edit') {
          const hold = state.editHold
          if (hold) {
            state.editHold = null
            hold.arrived()
            await hold.gate
            if (hold.mode === 'conflict') {
              const app = store.apps.get(payload.app_id)
              const record = app?.versions.get(payload.base_version)
              if (record) {
                const current = record.state || { schema: 's', revision: 0, last_seq: 0, snapshot: {} }
                record.state = {
                  schema: current.schema || 's',
                  revision: (current.revision ?? 0) + 1,
                  last_seq: current.last_seq ?? 0,
                  snapshot: { ...(current.snapshot || {}), n: (current.snapshot?.n ?? 0) + 100 },
                }
              }
              return route.fulfill({ status: 409, json: { detail: '状态冲突' } })
            }
            if (hold.mode === 'reject') {
              return route.fulfill({ status: 409, json: { detail: '请求冲突' } })
            }
          }
          if (state.forceEditConflict > 0) {
            state.forceEditConflict -= 1
            return route.fulfill({ status: 409, json: { detail: '状态冲突' } })
          }
          const result = store.publishEdit(payload)
          if (result.error) return route.fulfill({ status: result.error, json: { detail: result.detail } })
          created = result
        } else {
          created = store.publishNew(payload)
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
        const job = store.jobs.get(decodeURIComponent(jobMatch[1]))
        if (!job) return route.fulfill({ status: 404, json: { detail: '任务不可用' } })
        return route.fulfill({ json: clone(job.snapshot) })
      }
      const cancelMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)\/cancel$/)
      if (cancelMatch && method === 'POST') {
        store.cancelBodies.push(clone(body))
        const job = store.jobs.get(decodeURIComponent(cancelMatch[1]))
        if (job) job.snapshot.status = 'cancelled'
        return route.fulfill({ json: clone(job?.snapshot || {}) })
      }
      const versionMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
      if (versionMatch && method === 'GET') {
        const appId = decodeURIComponent(versionMatch[1])
        const version = Number(versionMatch[2])
        const app = store.apps.get(appId)
        const record = app?.versions.get(version)
        if (!app || !record) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        store.detailGets.push({ appId, version })
        const response = detailResponse(app, record)
        let holdIndex = -1
        for (let index = 0; index < state.detailHolds.length; index += 1) {
          const hold = state.detailHolds[index]
          if (hold.appId !== appId || hold.version !== version) continue
          if (hold.skip > 0) {
            hold.skip -= 1
            break
          }
          holdIndex = index
          break
        }
        if (holdIndex >= 0) {
          const hold = state.detailHolds.splice(holdIndex, 1)[0]
          hold.arrived()
          await hold.gate
        }
        return route.fulfill({ json: response })
      }
      const versionsMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
      if (versionsMatch && method === 'GET') {
        const app = store.apps.get(decodeURIComponent(versionsMatch[1]))
        if (!app) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        const items = [...app.versions.keys()].sort((a, b) => b - a)
          .map(version => summaryResponse(app, app.versions.get(version)))
        return route.fulfill({ json: { items, cursor: null } })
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
        const hold = state.putHolds.get(appId)
        if (hold) {
          state.putHolds.delete(appId)
          hold.arrived()
          await hold.gate
        }
        const app = store.apps.get(appId)
        const record = app?.versions.get(version)
        if (!app || !record) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
        const current = record.state || {}
        if (body?.schema !== record.artifact.state_schema
          || body?.revision !== (current.revision ?? 0)
          || body?.last_seq <= (current.last_seq ?? -1)) {
          return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
        }
        record.state = {
          schema: body.schema, revision: body.revision + 1,
          last_seq: body.last_seq, snapshot: clone(body.snapshot),
        }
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
    holdNextPut,
    holdNextDetail,
    holdNextList,
    holdNextEditPost,
    failNextPut(appId) { state.failPuts.add(appId) },
    forceEditConflict(times = 1) { state.forceEditConflict += times },
    editBodies() { return store.editBodies },
    allJobBodies() { return store.allJobBodies },
    statePuts() { return store.statePuts },
    detailGets() { return store.detailGets },
    cancelBodies() { return store.cancelBodies },
    unexpected() { return state.unexpected },
    setConversation(payload) {
      state.turns = payload.turns
      state.conversation = payload.conversation
    },
  }
}

function createPanelApi(page, origin, external) {
  const store = createVisualStore([
    {
      id: 'app-a', sourceTurn: 't1', title: '双栈共享',
      versions: [
        { version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } },
        { version: 2, state: { schema: 's', revision: 2, last_seq: 0, snapshot: { n: 2 } } },
      ],
    },
    {
      id: 'app-b', sourceTurn: 't2', title: '循环队列',
      versions: [
        { version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } },
        { version: 2, state: { schema: 's', revision: 4, last_seq: 0, snapshot: { n: 5 } } },
      ],
    },
    {
      id: 'app-c', sourceTurn: 't3', title: '三号实验',
      versions: [
        { version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 10 } } },
        { version: 2, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 10 } } },
      ],
    },
  ])
  const api = createStoreApi(store, origin, page, external)

  const turnsMap = new Map()
  const turnOrder = []
  let runtimeRevision = 10
  let nextTurn = 4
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
  addTurn('t1', '给我演示一下双向栈。', '这是双向栈实验。')
  addTurn('t2', '来个共享栈的流程图。', '这是共享栈实验。')
  addTurn('t3', '再做一个三号实验。', '这是三号实验。')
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
    id: 'chat-1', course_id: 1, title: '双栈学习对话', revision: 10,
    archived_at: null, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z',
  }
  api.setConversation({ conversation, turns })
  return api
}

function createHarnessApi(page, origin, external, apps) {
  const store = createVisualStore(apps)
  const api = createStoreApi(store, origin, page, external)
  api.detail = (appId, version) => {
    const app = store.apps.get(appId)
    const record = app?.versions.get(version)
    assert.ok(app && record, `夹具应用 ${appId}:v${version} 存在`)
    return detailResponse(app, record)
  }
  api.bumpState = (appId, version, state) => {
    const record = store.apps.get(appId)?.versions.get(version)
    assert.ok(record, `夹具版本 ${appId}:v${version} 存在`)
    record.state = clone(state)
  }
  api.head = appId => store.apps.get(appId)?.head
  return api
}

async function waitFor(check, timeout = 10000, interval = 25) {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (await check()) return
    await new Promise(done => setTimeout(done, interval))
  }
  throw new Error('等待条件超时')
}

async function waitFrameText(frame, selector, expected, timeout = 10000) {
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
  if (injected.length) console.log(width, '已拦截浏览器扩展注入请求', injected.length, '条')
}

function boxesOverlap(a, b) {
  if (!a || !b) return false
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
}

async function layoutMetrics(page) {
  return await page.evaluate(() => {
    const root = document.documentElement
    const bar = document.querySelector('[data-testid="workspace-target-bar"]')
    if (bar) bar.scrollIntoView({ block: 'center', inline: 'nearest' })
    const composer = document.querySelector('.runtime-chat-dock')
    const rect = element => {
      if (!element) return null
      const box = element.getBoundingClientRect()
      return { top: box.top, bottom: box.bottom, left: box.left, right: box.right, width: box.width, height: box.height }
    }
    return {
      scrollWidth: root.scrollWidth,
      clientWidth: root.clientWidth,
      innerWidth: window.innerWidth,
      bar: rect(bar),
      composer: rect(composer),
      logScrollable: (() => {
        const log = document.querySelector('.runtime-chat-log')
        if (!log) return true
        log.scrollTop = log.scrollHeight
        return log.scrollTop + log.clientHeight >= log.scrollHeight - 2 || log.scrollHeight <= log.clientHeight + 2
      })(),
    }
  })
}

async function assertClickable(locator, label) {
  await locator.evaluate(element => element.scrollIntoView({ block: 'center', inline: 'nearest' }))
  await new Promise(done => setTimeout(done, 30))
  const box = await locator.boundingBox()
  assert.ok(box && box.width > 0 && box.height > 0, `${label} 应该有可点击尺寸`)
  const hit = await locator.evaluate(element => {
    const rect = element.getBoundingClientRect()
    const node = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
    return {
      ok: !!node && (node === element || element.contains(node)),
      node: node ? `${node.tagName}.${node.className}` : 'none',
      rect: { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
    }
  })
  assert.ok(hit.ok, `${label} 不应被其他元素遮挡: ${JSON.stringify(hit)}`)
}

async function assertHarnessOverflow(width, page) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  assertNoHorizontalOverflow(width, metrics)
}

async function runPanelScenario(browser, origin, width, evidenceDir) {
  const context = await browser.newContext({ viewport: { width, height: 860 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = []
  const external = []
  page.on('pageerror', error => { errors.push(error.message); console.error('pageerror:', error.message) })
  page.on('dialog', dialog => dialog.accept())
  const api = createPanelApi(page, origin, external)
  const shot = name => page.screenshot({ path: join(evidenceDir, `${width}-panel-${name}.png`), fullPage: true })

  await page.goto(origin + '/panel')
  await page.waitForFunction(() => window.__panelReady === true)
  await page.getByText('这是双向栈实验。', { exact: true }).waitFor()
  await page.getByText('这是共享栈实验。', { exact: true }).waitFor()
  await page.getByText('这是三号实验。', { exact: true }).waitFor()

  const t1Message = page.locator('.runtime-chat-message.assistant').filter({ hasText: '这是双向栈实验。' }).first()
  const t2Message = page.locator('.runtime-chat-message.assistant').filter({ hasText: '这是共享栈实验。' }).first()
  const t3Message = page.locator('.runtime-chat-message.assistant').filter({ hasText: '这是三号实验。' }).first()
  const targetBar = page.locator('[data-testid="workspace-target-bar"]')
  const composer = page.getByLabel('学习助手输入')
  const sendButton = page.getByRole('button', { name: '发送', exact: true })

  async function waitTarget(text) {
    await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-current').textContent().catch(() => '')) || '').includes(text))
  }
  async function openLab(message, title, version, counterText) {
    await message.locator('.lab').getByRole('button', { name: '互动实验', exact: true }).click()
    const center = message.getByRole('region', { name: '实验版本管理' })
    await center.waitFor()
    const openButton = center.locator('button.vc-open', { hasText: `${title} · v${version}` })
    await openButton.waitFor()
    await openButton.click()
    const frame = page.frameLocator(`iframe[title="${title}"]`)
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', counterText)
    return frame
  }
  async function selectTargetByClick(message, candidatePattern, targetText) {
    await message.getByRole('button', { name: '选择修改目标', exact: true }).click()
    const candidate = message.locator('.runtime-workspace-target-list').getByRole('button', { name: candidatePattern })
    await candidate.waitFor()
    await candidate.click()
    await waitTarget(targetText)
  }
  async function waitComposerReady() {
    await waitFor(() => composer.isEnabled())
  }

  // 1. 真实 iframe 点击后立刻提交修改，延迟保存与详情读取，核对请求顺序与准确修订。
  const frameA = await openLab(t1Message, '双栈共享', 2, '2')
  await selectTargetByClick(t1Message, /双栈共享 · v2/, '双栈共享 · v2（回合 t1）')
  await waitComposerReady()
  await composer.fill('把容量改成 12')
  const putHold = api.holdNextPut('app-a')
  const detailHold = api.holdNextDetail('app-a', 2)
  const detailCountBefore = api.detailGets().filter(item => item.appId === 'app-a' && item.version === 2).length
  const editCountBefore = api.editBodies().length
  const putResponse = page.waitForResponse(response =>
    response.url().includes('/api/visual-apps/app-a/versions/2/state') && response.request().method() === 'PUT')
  await frameA.locator('#counter').click()
  await sendButton.click()
  await putHold.arrived
  assert.equal(api.editBodies().length, editCountBefore, '保存未完成前不得提交修改任务')
  assert.equal(api.detailGets().filter(item => item.appId === 'app-a' && item.version === 2).length,
    detailCountBefore, '保存未完成前不得读取详情')
  const firstPut = api.statePuts().filter(item => item.appId === 'app-a').at(-1)
  assert.deepEqual(firstPut.body, { schema: 's', revision: 2, last_seq: 1, snapshot: { n: 3 } })
  putHold.release()
  assert.equal((await putResponse).status(), 200)
  await detailHold.arrived
  assert.equal(api.editBodies().length, editCountBefore, '详情未返回前不得提交修改任务')
  detailHold.release()
  await waitFor(() => api.editBodies().length === editCountBefore + 1)
  const firstEdit = api.editBodies()[0]
  assert.equal(firstEdit.source.kind, 'workspace')
  assert.equal(firstEdit.source.id, 't1')
  assert.equal(firstEdit.mode, 'edit')
  assert.equal(firstEdit.instruction, '把容量改成 12')
  assert.equal(firstEdit.app_id, 'app-a')
  assert.equal(firstEdit.base_version, 2)
  assert.equal(firstEdit.state_revision, 3)
  assert.equal(firstEdit.force_new, false)
  assert.ok(typeof firstEdit.request_id === 'string' && firstEdit.request_id.length > 0)
  await waitTarget('双栈共享 · v3（回合 t1）')
  await shot('01-save-order-success')

  // 2. 第二回合与第一回合应用同版本号（v2），使用键盘选择目标并提交修改。
  const frameB = await openLab(t2Message, '循环队列', 2, '5')
  const t2TargetToggle = t2Message.getByRole('button', { name: '选择修改目标', exact: true })
  await t2TargetToggle.focus()
  await page.keyboard.press('Enter')
  const t2Candidate = t2Message.locator('.runtime-workspace-target-list').getByRole('button', { name: /循环队列 · v2/ })
  await t2Candidate.waitFor()
  await t2Candidate.focus()
  await page.keyboard.press('Enter')
  await waitTarget('循环队列 · v2（回合 t2）')
  await waitComposerReady()
  await composer.fill('增加栈满判断')
  await frameB.locator('#counter').click()
  await composer.focus()
  await page.keyboard.press('Enter')
  await waitFor(() => api.editBodies().length === editCountBefore + 2)
  const secondEdit = api.editBodies()[1]
  assert.equal(secondEdit.source.id, 't2')
  assert.equal(secondEdit.app_id, 'app-b')
  assert.equal(secondEdit.base_version, 2)
  assert.equal(secondEdit.state_revision, 5)
  assert.equal(secondEdit.instruction, '增加栈满判断')
  assert.notEqual(secondEdit.request_id, firstEdit.request_id)
  await waitTarget('循环队列 · v3（回合 t2）')
  await shot('02-same-version-multiturn')

  // 三宽下的窄屏操作、滚动、遮挡与键盘可达。
  await page.setViewportSize({ width, height: 520 })
  const narrow = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, narrow)
  assert.ok(!boxesOverlap(narrow.bar, narrow.composer), '窄屏下目标栏不应遮挡输入区')
  assert.ok(narrow.logScrollable, '对话区域应能滚动到最新消息')
  await assertClickable(t2TargetToggle, '窄屏下目标选择按钮')
  await page.setViewportSize({ width, height: 860 })

  // 3. 同步完成后又操作：详情读取延迟且返回旧修订时必须阻断，重试后按最新修订提交。
  const frameC = await openLab(t3Message, '三号实验', 2, '10')
  await selectTargetByClick(t3Message, /三号实验 · v2/, '三号实验 · v2（回合 t3）')
  await waitComposerReady()
  await composer.fill('把容量改成 12')
  const putHold3 = api.holdNextPut('app-c')
  const detailHold3 = api.holdNextDetail('app-c', 2)
  const editCountBeforeRace = api.editBodies().length
  const putResponse3 = page.waitForResponse(response =>
    response.url().includes('/api/visual-apps/app-c/versions/2/state') && response.request().method() === 'PUT')
  await frameC.locator('#counter').click()
  await sendButton.click()
  await putHold3.arrived
  const racePut = api.statePuts().filter(item => item.appId === 'app-c').at(-1)
  assert.deepEqual(racePut.body, { schema: 's', revision: 1, last_seq: 1, snapshot: { n: 11 } })
  putHold3.release()
  assert.equal((await putResponse3).status(), 200)
  await detailHold3.arrived
  assert.equal(api.editBodies().length, editCountBeforeRace, '详情未返回前不得提交修改任务')
  await frameC.locator('#counter').click()
  await page.evaluate(() => window.dispatchEvent(new Event('blur')))
  await waitFrameText(frameC, '#ack', 'saved:r3')
  await waitFor(() => api.statePuts().filter(item => item.appId === 'app-c').length === 2)
  assert.deepEqual(api.statePuts().filter(item => item.appId === 'app-c').at(-1).body,
    { schema: 's', revision: 2, last_seq: 2, snapshot: { n: 12 } })
  detailHold3.release()
  await targetBar.getByText('实验状态未同步或已改变，请确认最新操作后重新提交。').waitFor()
  assert.equal(api.editBodies().length, editCountBeforeRace, '同步后又操作不得用旧修订提交修改')
  const retryButton = targetBar.getByRole('button', { name: '重试修改', exact: true })
  await retryButton.waitFor()
  await shot('03-sync-again-blocked')
  await retryButton.focus()
  await page.keyboard.press('Enter')
  await waitFor(() => api.editBodies().length === editCountBeforeRace + 1)
  const thirdEdit = api.editBodies()[2]
  assert.equal(thirdEdit.source.id, 't3')
  assert.equal(thirdEdit.app_id, 'app-c')
  assert.equal(thirdEdit.base_version, 2)
  assert.equal(thirdEdit.state_revision, 3)
  assert.equal(thirdEdit.instruction, '把容量改成 12')
  await waitTarget('三号实验 · v3（回合 t3）')
  await shot('04-sync-again-retried')

  assert.ok(api.store.apps.get('app-a').versions.has(1) && api.store.apps.get('app-a').versions.has(3))
  assert.ok(api.store.apps.get('app-b').versions.has(1) && api.store.apps.get('app-b').versions.has(3))
  assert.ok(api.store.apps.get('app-c').versions.has(1) && api.store.apps.get('app-c').versions.has(3))

  const metrics = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, metrics)
  assert.ok(!boxesOverlap(metrics.bar, metrics.composer), '目标栏不应遮挡输入区')
  assert.ok(metrics.logScrollable, '对话区域应能滚动到最新消息')
  await page.setViewportSize({ width, height: 520 })
  const narrowBar = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, narrowBar)
  assert.ok(!boxesOverlap(narrowBar.bar, narrowBar.composer), '窄屏下目标栏不应遮挡输入区')
  await page.setViewportSize({ width, height: 860 })

  // 账号切换后清理本人目标缓存，不再提交修改任务。
  const editsBeforeSwitch = api.editBodies().length
  await page.evaluate(token => {
    localStorage.token = token
    window.dispatchEvent(new StorageEvent('storage', { key: 'token', oldValue: '${TOKEN_1}', newValue: token }))
  }, TOKEN_2)
  await targetBar.waitFor({ state: 'detached' })
  await page.waitForTimeout(150)
  const stored = await page.evaluate(() => {
    const entries = {}
    for (let index = 0; index < sessionStorage.length; index += 1) {
      const key = sessionStorage.key(index)
      if (key && key.includes('workspace-target')) entries[key] = sessionStorage.getItem(key)
    }
    return entries
  })
  assert.deepEqual(stored, {})
  assert.equal(api.editBodies().length, editsBeforeSwitch)
  await shot('05-account-switch')
  assert.deepEqual(api.unexpected(), [])
  assert.deepEqual(errors, [])
  assertExternalBlocked(width, external)
  await context.close()
  console.log(width, '真实 RuntimeChatPanel/VisualLab/AppFrame 保存顺序、同步竞态与多目标通过')
}

async function withHarness(browser, origin, width, evidenceDir, name, apps, body) {
  const context = await browser.newContext({ viewport: { width, height: 860 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = []
  const external = []
  const dialogs = []
  page.on('pageerror', error => { errors.push(error.message); console.error('pageerror:', error.message) })
  page.on('dialog', dialog => { dialogs.push(dialog.message()); dialog.accept() })
  const api = createHarnessApi(page, origin, external, apps)
  await page.goto(origin + '/harness')
  await page.waitForFunction(() => window.__wsReady === true)
  try {
    await body({ page, api, dialogs })
    await assertHarnessOverflow(width, page)
    await page.screenshot({ path: join(evidenceDir, `${width}-harness-${name}.png`), fullPage: true })
    assert.deepEqual(api.unexpected(), [])
    assert.deepEqual(errors, [])
    assertExternalBlocked(width, external)
  } finally {
    await context.close()
  }
}

async function runHarnessScenarios(browser, origin, width, evidenceDir) {
  // 1. 保存失败后阻断修改，重试同步成功再提交。
  await withHarness(browser, origin, width, evidenceDir, 'save-failure', [{
    id: 'app-f', sourceTurn: 't1', title: '失败实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 5 } } }],
  }], async ({ page, api }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'f', detail: api.detail('app-f', 1) }])
    const frame = page.frameLocator('iframe[title="失败实验"]')
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', '5')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-f', version: 1 })), true)
    api.failNextPut('app-f')
    await frame.locator('#counter').click()
    const outcome = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(outcome.status, 'error')
    assert.equal(api.editBodies().length, 0, '保存失败不得提交修改任务')
    await page.locator('.sync-status [role="alert"]').filter({ hasText: '状态未同步' }).waitFor()
    const retrySync = page.getByRole('button', { name: '重试同步', exact: true })
    await retrySync.waitFor()
    await retrySync.click()
    await waitFrameText(frame, '#ack', 'saved:r2')
    const retried = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(retried.status, 'submitted')
    assert.equal(api.editBodies().length, 1)
    assert.equal(api.editBodies()[0].base_version, 1)
    assert.equal(api.editBodies()[0].state_revision, 2)
    await waitFor(async () => (await page.evaluate(() => window.__ws.state())).target?.version === 2)
  })

  // 2. 保存中卸载实例：阻断修改，重新挂载后按服务端已保存修订继续。
  await withHarness(browser, origin, width, evidenceDir, 'unmount-saving', [{
    id: 'app-u', sourceTurn: 't1', title: '卸载实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } }],
  }], async ({ page, api }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'u', detail: api.detail('app-u', 1) }])
    const frame = page.frameLocator('iframe[title="卸载实验"]')
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', '1')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-u', version: 1 })), true)
    const hold = api.holdNextPut('app-u')
    await frame.locator('#counter').click()
    await page.evaluate(() => { window.__pendingSubmit = window.__ws.submit('增加栈满判断') })
    await hold.arrived
    await page.evaluate(() => window.__ws.setFrames([]))
    await page.locator('iframe[title="卸载实验"]').waitFor({ state: 'detached' })
    hold.release()
    const outcome = await page.evaluate(() => window.__pendingSubmit)
    assert.equal(outcome.status, 'error')
    assert.equal(api.editBodies().length, 0, '保存中卸载不得提交修改任务')
    const state = await page.evaluate(() => window.__ws.state())
    assert.ok(state.error.includes('未同步'))
    assert.equal(api.store.apps.get('app-u').versions.get(1).state.revision, 2)
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'u2', detail: api.detail('app-u', 1) }])
    const remounted = page.frameLocator('iframe[title="卸载实验"]')
    await remounted.locator('#counter').waitFor()
    await waitFrameText(remounted, '#counter', '2')
    const retried = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(retried.status, 'submitted')
    assert.equal(api.editBodies().length, 1)
    assert.equal(api.editBodies()[0].state_revision, 2)
  })

  // 3. 详情重读期间切号：不提交、不写回目标、不清理新账号状态。
  await withHarness(browser, origin, width, evidenceDir, 'account-switch-detail', [{
    id: 'app-s', sourceTurn: 't1', title: '切号实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } }],
  }], async ({ page, api }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 's', detail: api.detail('app-s', 1) }])
    const frame = page.frameLocator('iframe[title="切号实验"]')
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', '1')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-s', version: 1 })), true)
    const detailHold = api.holdNextDetail('app-s', 1)
    await frame.locator('#counter').click()
    await page.evaluate(() => { window.__pendingSubmit = window.__ws.submit('增加栈满判断') })
    await detailHold.arrived
    await page.evaluate(token => window.__ws.switchAccount(token), TOKEN_2)
    detailHold.release()
    const outcome = await page.evaluate(() => window.__pendingSubmit)
    assert.equal(outcome.status, 'error')
    await page.waitForTimeout(80)
    const state = await page.evaluate(() => window.__ws.state())
    assert.equal(api.editBodies().length, 0)
    assert.equal(state.target, null)
    assert.equal(state.storage, null)
    assert.equal(state.error, '')
    assert.equal(state.notice, '')
  })

  // 4. 自动解析目标期间用户改选目标：不覆盖新目标、不提交旧解析目标。
  await withHarness(browser, origin, width, evidenceDir, 'change-target', [
    { id: 'app-aa', sourceTurn: 't1', title: '回合一实验', versions: [{ version: 2, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } }] },
    { id: 'app-bb', sourceTurn: 't2', title: '回合二实验', versions: [{ version: 2, state: { schema: 's', revision: 4, last_seq: 0, snapshot: { n: 5 } } }] },
  ], async ({ page, api }) => {
    const listHold = api.holdNextList('t1')
    await page.evaluate(() => { window.__pendingSubmit = window.__ws.submit('把容量改成 12', ['t1']) })
    await listHold.arrived
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't2', appId: 'app-bb', version: 2 })), true)
    listHold.release()
    const outcome = await page.evaluate(() => window.__pendingSubmit)
    assert.equal(outcome.status, 'error')
    assert.equal(api.editBodies().length, 0)
    const state = await page.evaluate(() => window.__ws.state())
    assert.equal(state.target.appId, 'app-bb')
    assert.equal(state.target.version, 2)
    assert.equal(JSON.parse(state.storage).appId, 'app-bb')
  })

  // 5. 冲突刷新详情期间取消：不复活错误、重试或目标。
  await withHarness(browser, origin, width, evidenceDir, 'cancel-conflict', [{
    id: 'app-cn', sourceTurn: 't1', title: '取消实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } }],
  }], async ({ page, api }) => {
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-cn', version: 1 })), true)
    api.forceEditConflict(1)
    const detailHold = api.holdNextDetail('app-cn', 1, { skip: 1 })
    await page.evaluate(() => { window.__pendingSubmit = window.__ws.submit('增加栈满判断') })
    await detailHold.arrived
    await page.evaluate(() => window.__ws.cancel())
    detailHold.release()
    const outcome = await page.evaluate(() => window.__pendingSubmit)
    assert.equal(outcome.status, 'error')
    await page.waitForTimeout(80)
    const state = await page.evaluate(() => window.__ws.state())
    assert.equal(api.editBodies().length, 1)
    assert.equal(state.target, null)
    assert.equal(state.storage, null)
    assert.equal(state.error, '')
    assert.equal(state.retryable, false)
    assert.ok(state.notice.includes('已取消'))
  })

  // 6. 同一版本多实例：一致时可共同保存；操作后修订不同则阻断；重新载入一致后可继续。
  await withHarness(browser, origin, width, evidenceDir, 'multi-instance', [{
    id: 'app-m', sourceTurn: 't1', title: '多实例实验',
    versions: [{ version: 1, state: { schema: 's', revision: 2, last_seq: 0, snapshot: { n: 2 } } }],
  }], async ({ page, api }) => {
    const base = api.detail('app-m', 1)
    await page.evaluate(list => window.__ws.setFrames(list), [
      { key: 'm1', detail: base }, { key: 'm2', detail: clone(base) },
    ])
    const frames = page.frameLocator('iframe[title="多实例实验"]')
    await frames.nth(0).locator('#counter').waitFor()
    await frames.nth(1).locator('#counter').waitFor()
    await waitFrameText(frames.nth(0), '#counter', '2')
    await waitFrameText(frames.nth(1), '#counter', '2')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-m', version: 1 })), true)
    const cleanSubmit = await page.evaluate(() => window.__ws.submit('把容量改成 12'))
    assert.equal(cleanSubmit.status, 'submitted')
    assert.equal(api.editBodies().length, 1)
    assert.equal(api.editBodies()[0].state_revision, 2)
    await waitFor(() => api.head('app-m') === 2)
    // 新版 v2 挂载两个实例，只操作其中一个导致修订不同，提交必须阻断。
    const next = api.detail('app-m', 2)
    await page.evaluate(list => window.__ws.setFrames(list), [
      { key: 'm3', detail: next }, { key: 'm4', detail: clone(next) },
    ])
    const frames2 = page.frameLocator('iframe[title="多实例实验"]')
    await frames2.nth(0).locator('#counter').waitFor()
    await frames2.nth(1).locator('#counter').waitFor()
    await waitFrameText(frames2.nth(0), '#counter', '0')
    await waitFrameText(frames2.nth(1), '#counter', '0')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-m', version: 2 })), true)
    const putsBefore = api.statePuts().length
    await frames2.nth(0).locator('#counter').click()
    const blocked = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(blocked.status, 'error')
    assert.equal(api.editBodies().length, 1, '同版本多实例修订不同不得提交修改')
    assert.equal(api.statePuts().length, putsBefore + 1, '仅被点击实例保存一次')
    const putsAfter = api.statePuts().length
    const again = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(again.status, 'error')
    assert.equal(api.statePuts().length, putsAfter, '修订已不同时不得再触发保存')
    const state = await page.evaluate(() => window.__ws.state())
    assert.ok(state.error.includes('未同步'))
    // 两个实例重新读取共同修订后可继续修改。
    const synced = api.detail('app-m', 2)
    await page.evaluate(list => window.__ws.setFrames(list), [
      { key: 'm5', detail: synced }, { key: 'm6', detail: clone(synced) },
    ])
    const frames3 = page.frameLocator('iframe[title="多实例实验"]')
    await frames3.nth(0).locator('#counter').waitFor()
    await waitFrameText(frames3.nth(0), '#counter', '1')
    const recovered = await page.evaluate(() => window.__ws.submit('把容量改成 12'))
    assert.equal(recovered.status, 'submitted')
    assert.equal(api.editBodies().length, 2)
    assert.equal(api.editBodies()[1].base_version, 2)
    assert.equal(api.editBodies()[1].state_revision, 1)
  })

  // 7. 冲突失败后重试先恢复原修改，再按更新版本继续队列。
  await withHarness(browser, origin, width, evidenceDir, 'queue-retry', [{
    id: 'app-q', sourceTurn: 't1', title: '队列实验',
    versions: [{ version: 1, state: { schema: 's', revision: 2, last_seq: 0, snapshot: { n: 1 } } }],
  }], async ({ page, api }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'q', detail: api.detail('app-q', 1) }])
    const frame = page.frameLocator('iframe[title="队列实验"]')
    await frame.locator('#counter').waitFor()
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-q', version: 1 })), true)
    const hold = api.holdNextEditPost('reject')
    await page.evaluate(() => { window.__pendingSubmit = window.__ws.submit('把容量改成 12') })
    await hold.arrived
    const queued = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(queued.status, 'queued')
    hold.release()
    const failed = await page.evaluate(() => window.__pendingSubmit)
    assert.equal(failed.status, 'error')
    await waitFor(async () => (await page.evaluate(() => window.__ws.state())).retryable === true)
    await page.evaluate(() => { window.__retry = window.__ws.retry() })
    await waitFor(() => api.editBodies().length === 3)
    const retryOutcome = await page.evaluate(() => window.__retry)
    assert.equal(retryOutcome.status, 'submitted')
    const [first, retried, queuedBody] = api.editBodies()
    assert.equal(first.instruction, '把容量改成 12')
    assert.equal(first.state_revision, 2)
    assert.equal(retried.instruction, '把容量改成 12')
    assert.equal(retried.base_version, 1)
    assert.equal(retried.state_revision, 2)
    assert.notEqual(retried.request_id, first.request_id)
    assert.equal(queuedBody.instruction, '增加栈满判断')
    assert.equal(queuedBody.base_version, 2)
    assert.equal(queuedBody.state_revision, 0)
    assert.notEqual(queuedBody.request_id, first.request_id)
    await waitFor(() => api.head('app-q') === 3)
  })

  // 8. 禁用写入：禁用期间不保存、不提交；重新启用后补存待保存操作。
  await withHarness(browser, origin, width, evidenceDir, 'disabled', [{
    id: 'app-d', sourceTurn: 't1', title: '禁用实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } }],
  }], async ({ page, api }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'd', detail: api.detail('app-d', 1) }])
    const frame = page.frameLocator('iframe[title="禁用实验"]')
    await frame.locator('#counter').waitFor()
    await page.evaluate(() => window.__ws.setDisabled(true))
    await page.waitForTimeout(80)
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-d', version: 1 })), true)
    const blocked = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(blocked.status, 'error')
    assert.equal(api.editBodies().length, 0)
    assert.equal(api.statePuts().length, 0)
    await frame.locator('#counter').click()
    await waitFrameText(frame, '#counter', '2')
    await page.waitForTimeout(650)
    assert.equal(api.statePuts().length, 0, '禁用期间 iframe 操作不得写入')
    assert.equal(await frame.locator('#ack').textContent(), '')
    await page.evaluate(() => window.__ws.setDisabled(false))
    await waitFrameText(frame, '#ack', 'saved:r2')
    const submitted = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(submitted.status, 'submitted')
    assert.equal(api.editBodies().length, 1)
    assert.equal(api.editBodies()[0].state_revision, 2)
  })

  // 9. 旧版隔离：老版本自身可查看和操作，但不得影响新版修改；过期旧版目标被拒绝。
  await withHarness(browser, origin, width, evidenceDir, 'old-version', [{
    id: 'app-o', sourceTurn: 't1', title: '旧版实验',
    versions: [
      { version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 1 } } },
      { version: 2, state: { schema: 's', revision: 2, last_seq: 0, snapshot: { n: 2 } } },
    ],
  }], async ({ page, api }) => {
    const oldDetail = { ...api.detail('app-o', 1), title: '旧版实验 v1', head_version: 2 }
    const newDetail = { ...api.detail('app-o', 2), title: '旧版实验 v2' }
    await page.evaluate(list => window.__ws.setFrames(list), [
      { key: 'o1', detail: oldDetail }, { key: 'o2', detail: newDetail },
    ])
    const oldFrame = page.frameLocator('iframe[title="旧版实验 v1"]')
    const newFrame = page.frameLocator('iframe[title="旧版实验 v2"]')
    await oldFrame.locator('#counter').waitFor()
    await newFrame.locator('#counter').waitFor()
    await waitFrameText(oldFrame, '#counter', '1')
    await waitFrameText(newFrame, '#counter', '2')
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-o', version: 1 })), false)
    const staleState = await page.evaluate(() => window.__ws.state())
    assert.ok(staleState.error.includes('v2'))
    assert.equal(await page.evaluate(() => window.__ws.select({ sourceTurn: 't1', appId: 'app-o', version: 2 })), true)
    await oldFrame.locator('#counter').click()
    const submitted = await page.evaluate(() => window.__ws.submit('增加栈满判断'))
    assert.equal(submitted.status, 'submitted')
    assert.equal(api.editBodies().length, 1)
    assert.equal(api.editBodies()[0].app_id, 'app-o')
    assert.equal(api.editBodies()[0].base_version, 2)
    assert.equal(api.editBodies()[0].state_revision, 2)
    assert.notEqual(api.editBodies()[0].base_version, 1)
  })

  // 10. 同步冲突阻断与恢复重试：409 后不放行、不重试按钮；确认放弃后重读并继续保存。
  await withHarness(browser, origin, width, evidenceDir, 'conflict-recovery', [{
    id: 'app-r', sourceTurn: 't1', title: '冲突实验',
    versions: [{ version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 2 } } }],
  }], async ({ page, api, dialogs }) => {
    await page.evaluate(list => window.__ws.setFrames(list), [{ key: 'r', detail: api.detail('app-r', 1) }])
    const frame = page.frameLocator('iframe[title="冲突实验"]')
    await frame.locator('#counter').waitFor()
    await waitFrameText(frame, '#counter', '2')
    api.bumpState('app-r', 1, { schema: 's', revision: 2, last_seq: 1, snapshot: { n: 20 } })
    await frame.locator('#counter').click()
    await page.locator('.sync-status [role="alert"]').filter({ hasText: '状态已在其他操作中更新' }).waitFor()
    assert.equal(await page.getByRole('button', { name: '重试同步', exact: true }).count(), 0)
    const recoveryButton = page.getByRole('button', { name: '放弃本地修改并读取最新状态', exact: true })
    await recoveryButton.waitFor()
    await recoveryButton.click()
    await waitFrameText(frame, '#counter', '20')
    await recoveryButton.waitFor({ state: 'detached' })
    assert.ok(dialogs.some(message => /放弃本地修改/.test(message)))
    await frame.locator('#counter').click()
    await waitFrameText(frame, '#ack', 'saved:r3')
    assert.deepEqual(api.statePuts().at(-1).body, {
      schema: 's', revision: 2, last_seq: 2, snapshot: { n: 21 },
    })
  })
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

const cache = mkdtempSync(join(tmpdir(), 'gui-v1-w08c-vite-'))
const evidenceDir = mkdtempSync(join(tmpdir(), 'gui-v1-w08c-evidence-'))
const port = await freePort()
assert.ok(port > 0, '获取随机本机端口')
const server = await createServer({
  configFile: false,
  cacheDir: cache,
  resolve: { alias: { '@': resolve('src') } },
  server: { host: '127.0.0.1', port, strictPort: true },
  plugins: [vue(), {
    name: 'gui-v1-w08c-fixture',
    configureServer(s) {
      s.middlewares.use(async (req, res, next) => {
        const path = (req.url || '').split('?')[0]
        if (path !== '/panel' && path !== '/harness') return next()
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml(path, path === '/panel' ? PANEL_FIXTURE : HARNESS_FIXTURE))
      })
    },
  }],
})
await server.listen()
const origin = server.resolvedUrls.local[0].replace(/\/$/, '')
assert.ok(origin === `http://127.0.0.1:${port}`, '只使用本机随机端口')
console.log('origin:', origin)
console.log('evidence:', evidenceDir)

let browser
try {
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })
  for (const width of [390, 768, 1366]) {
    await runPanelScenario(browser, origin, width, evidenceDir)
    await runHarnessScenarios(browser, origin, width, evidenceDir)
  }
  console.log('screenshots:', evidenceDir)
} finally {
  await browser?.close()
  await server.close()
  rmSync(cache, { recursive: true, force: true })
}
