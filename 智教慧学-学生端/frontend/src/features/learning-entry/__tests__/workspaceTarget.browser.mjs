import assert from 'node:assert/strict'
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'

// 真实工作台组件 + 手写静态夹具 + 模拟接口，不读取真实账号、密钥或模型制品。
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
.harness{max-width:980px;margin:0 auto}
</style>`

const PANEL_FIXTURE = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${STYLE}</head>
<body><div id="root" class="fixture"></div>
<script>localStorage.token='${TOKEN_1}';localStorage.removeItem('runtime-conversation:1:student:1')</script>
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
<script>localStorage.token='${TOKEN_1}'</script>
<script type="module">
import { createApp, h, onBeforeUnmount, ref } from 'vue'
import { createPinia } from 'pinia'
import { useWorkspaceLabs } from '/src/features/learning-entry/useWorkspaceLabs.ts'
import Message from '/src/features/learning-entry/RuntimeMessageItem.vue'
const Child = {
  setup(){
    const scope=ref(0), enabled=ref(true)
    const items=ref([
      {id:'m1',scenarioTurn:'t1',role:'assistant',text:'双栈实验一',tools:[]},
      {id:'m2',scenarioTurn:'t2',role:'assistant',text:'循环队列实验二',tools:[]},
    ])
    const legacy={manual(){},auto(){},retry(){},reset(){},clearFallback(){}}
    const labs=useWorkspaceLabs(legacy,()=>scope.value,()=>enabled.value,{pollMs:20,targetStorageKey:()=>'workspace-target:harness'})
    onBeforeUnmount(()=>labs.resetLabs(true))
    const plainTarget=()=>labs.workspaceTarget.value ? {
      sourceTurn:labs.workspaceTarget.value.sourceTurn,appId:labs.workspaceTarget.value.appId,
      version:labs.workspaceTarget.value.version,title:labs.workspaceTarget.value.title||'',
      stateRevision:labs.workspaceTarget.value.stateRevision,
    } : null
    const storageEntries=()=>{
      const out={}
      for(let index=0;index<sessionStorage.length;index+=1){
        const key=sessionStorage.key(index)
        if(key&&key.includes('workspace-target'))out[key]=sessionStorage.getItem(key)
      }
      return out
    }
    window.__harness={
      select:(target)=>labs.selectWorkspaceTarget(target),
      submit:(text,turns)=>labs.submitWorkspaceModification(text,{turns:turns||[]}),
      inspect:(turn)=>labs.inspectWorkspaceTurn(turn),
      removeTurn:(turn)=>{
        items.value=items.value.filter(item=>item.scenarioTurn!==turn)
        labs.removeWorkspaceTurn(turn)
      },
      reset:(clear)=>labs.resetLabs(clear===true),
      switchAccount:()=>{localStorage.token='${TOKEN_2}';scope.value+=1;labs.resetLabs(true)},
      state:()=>({
        target:plainTarget(),
        candidates:Object.fromEntries(Object.entries(labs.workspaceCandidates.value).map(([k,v])=>[k,v.map(c=>({sourceTurn:c.sourceTurn,appId:c.appId,version:c.version,title:c.title}))])),
        choice:labs.workspaceChoice.value ? {instruction:labs.workspaceChoice.value.instruction,candidates:labs.workspaceChoice.value.candidates.map(c=>c.appId)} : null,
        notice:labs.workspaceNotice.value,
        error:labs.workspaceError.value,
        busy:labs.workspaceBusy.value,
        queued:labs.workspaceQueuedCount.value,
        retryable:labs.workspaceRetryable.value,
        storage:storageEntries(),
      }),
    }
    return ()=>h('div',{class:'harness-body'},[
      ...items.value.map(item=>h(Message,{
        key:item.id,item,courseId:1,waitId:'',busy:false,historyBusy:false,archived:false,
        taskMode:false,canStartGoal:false,canActivateWait:()=>false,
        workspaceTarget:labs.workspaceTarget.value,
        workspaceCandidates:labs.workspaceCandidates.value[item.scenarioTurn]||[],
        workspaceLoading:!!labs.workspaceLoading.value[item.scenarioTurn],
        workspaceBusy:labs.workspaceBusy.value,
        onInspectTargets:(turn)=>labs.inspectWorkspaceTurn(turn),
        onSelectTarget:(candidate)=>labs.selectWorkspaceTarget(candidate),
        onClearTarget:()=>labs.clearWorkspaceTarget(),
      })),
      h('div',{id:'harness-target'},plainTarget()?plainTarget().title+' · v'+plainTarget().version:''),
    ])
  }
}
const Root={setup(){
  const mounted=ref(true)
  return ()=>h('div',[
    h('button',{id:'toggle-mount',onClick:()=>mounted.value=!mounted.value},'切换挂载'),
    mounted.value?h(Child,{key:1}):null,
  ])
}}
createApp(Root).use(createPinia()).mount('#root')
window.__harnessReady=true
</script></body></html>`

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

function deferred() {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function detailResponse(app, versionRecord) {
  return {
    app_id: app.id,
    version: versionRecord.version,
    head_version: app.head,
    parent: versionRecord.parent ?? null,
    source: { ...app.source },
    title: versionRecord.title,
    instruction: versionRecord.instruction || '',
    favorite: app.favorite === versionRecord.version,
    verification: clone(versionRecord.verification),
    created: versionRecord.created,
    artifact: clone(versionRecord.artifact),
    state: versionRecord.state ? clone(versionRecord.state) : null,
  }
}

function summaryResponse(app, versionRecord) {
  const detail = detailResponse(app, versionRecord)
  delete detail.artifact
  delete detail.state
  return detail
}

function createVisualStore(initial) {
  const apps = new Map()
  const jobs = new Map()
  const jobsByRequest = new Map()
  const allJobBodies = []
  const editJobBodies = []
  const statePuts = []
  const cancelBodies = []
  const requests = []
  let nextApp = 0
  let jobSeq = 0

  function addApp(id, { sourceTurn, title, versions, html = STACK_HTML }) {
    const map = new Map()
    for (const entry of versions) {
      map.set(entry.version, {
        version: entry.version,
        parent: entry.version > 1 ? entry.version - 1 : null,
        title: entry.title ?? title,
        instruction: entry.instruction ?? '',
        favorite: false,
        created: entry.version,
        artifact: { runtime_version: '2', state_schema: 's', html },
        verification: { tested: ['计数'], checks: [], data_policy: 'illustrative' },
        state: entry.state === null ? null : clone(entry.state),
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

  const store = {
    apps,
    jobs,
    jobsByRequest,
    allJobBodies,
    editJobBodies,
    statePuts,
    cancelBodies,
    requests,
    addApp,
    publishEdit,
    publishNew,
    nextJobId() { return `job-${++jobSeq}` },
    get nextJobSeq() { return jobSeq },
  }
  for (const item of initial || []) addApp(item.id, item)
  return store
}

function createPanelMock(page) {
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
  ])
  const conversation = {
    id: 'chat-1', course_id: 1, title: '双栈学习对话', revision: 10,
    archived_at: null, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z',
  }
  const turns = new Map()
  const turnOrder = []
  const runtimeAccepts = []
  const unexpected = []
  let nextTurn = 3
  let runtimeRevision = 10
  let prefs = { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' }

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
    turns.set(turnId, {
      conversation_id: 'chat-1', turn_id: turnId, status: 'finished', kind: 'auto',
      message, capability: 'tutor', revision: runtimeRevision, created_at: '2026-12-20T00:00:00Z',
      updated_at: '2026-12-20T00:00:00Z', last_event_seq: 0, wait_id: null, snapshot,
    })
    turnOrder.unshift(turnId)
  }
  addTurn('t1', '给我演示一下双向栈。', '这是双向栈实验。')
  addTurn('t2', '来个共享栈的流程图。', '这是共享栈实验。')

  const api = {
    store,
    conversation,
    runtimeAccepts,
    unexpected,
    get jobSeq() { return store.nextJobSeq },
    editBodies() { return store.editJobBodies },
    bumpState(appId, version, state) {
      const app = store.apps.get(appId)
      assert.ok(app, `应用 ${appId} 存在`)
      const record = app.versions.get(version)
      assert.ok(record, `版本 ${appId}:${version} 存在`)
      record.state = clone(state)
    },
    appHead(appId) { return store.apps.get(appId)?.head },
    jobSnapshot(jobId) { return clone(store.jobs.get(jobId)?.snapshot) },
  }

  async function handleApi(route, url, req) {
    const path = url.pathname
    const method = req.method()
    const raw = req.postData()
    let body
    if (raw) {
      try { body = JSON.parse(raw) } catch { body = raw }
    }
    store.requests.push({ method, path, query: Object.fromEntries(url.searchParams), body: clone(body) })
    const token = req.headers()['authorization'] || ''
    const main = token === `Bearer ${TOKEN_1}`

    if (main && path === '/api/learning/reflections' && method === 'GET') {
      return route.fulfill({ json: { items: [] } })
    }
    if (main && path === '/api/ocr/limits' && method === 'GET') {
      return route.fulfill({ json: { max_file_mb: 10, max_files: 5, max_total_mb: 50, pdf_batch_pages: 20 } })
    }

    if (path.startsWith('/api/learning/workspace/runtime')) {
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
        runtimeAccepts.push(clone(body))
        const turnId = `t${nextTurn}`
        nextTurn += 1
        runtimeRevision += 1
        addTurn(turnId, body?.message || '修改实验', `收到：${body?.message || ''}`)
        return route.fulfill({
          json: {
            conversation_id: 'chat-1', turn_id: turnId, status: 'finished',
            capability: 'tutor', revision: runtimeRevision, last_event_seq: 0, idempotent: false,
          },
        })
      }
      if (path.endsWith('/turns') && method === 'GET') {
        return route.fulfill({ json: turnOrder.map(id => turns.get(id)) })
      }
      const turnMatch = path.match(/\/turns\/([^/]+)$/)
      if (turnMatch && method === 'GET') {
        const row = turns.get(decodeURIComponent(turnMatch[1]))
        if (!row) return route.fulfill({ status: 404, json: { detail: '回合不可用' } })
        return route.fulfill({ json: row.snapshot })
      }
      unexpected.push({ method, path })
      return route.fulfill({ status: 404, json: { detail: '未模拟的运行时接口' } })
    }

    if (path.startsWith('/api/visual-apps')) {
      if (!main) return route.fulfill({ status: 404, json: { detail: '应用不可用' } })
      if (path === '/api/visual-apps/preferences' && method === 'GET') {
        return route.fulfill({ json: prefs })
      }
      if (path === '/api/visual-apps/preferences' && method === 'PUT') {
        prefs = { ...prefs, ...(body || {}) }
        return route.fulfill({ json: prefs })
      }
      if (path === '/api/visual-apps' && method === 'GET') {
        const favorite = url.searchParams.get('favorite') === 'true'
        const sourceKind = url.searchParams.get('kind')
        const sourceId = url.searchParams.get('source_id')
        let apps = [...store.apps.values()]
        if (favorite) apps = apps.filter(app => app.favorite !== null)
        else if (sourceKind || sourceId) {
          apps = apps.filter(app => (!sourceKind || app.source.kind === sourceKind)
            && (!sourceId || app.source.id === sourceId))
        }
        const items = apps.map(app => {
          const version = favorite ? app.favorite : app.head
          return summaryResponse(app, app.versions.get(version))
        })
        return route.fulfill({ json: { items, cursor: null } })
      }
      if (path === '/api/visual-apps/jobs' && method === 'POST') {
        const payload = clone(body)
        store.allJobBodies.push(payload)
        if (payload.mode === 'edit') store.editJobBodies.push(payload)
        if (payload.request_id && store.jobsByRequest.has(payload.request_id)) {
          const old = store.jobsByRequest.get(payload.request_id)
          if (JSON.stringify(old.body) !== JSON.stringify(payload)) {
            return route.fulfill({ status: 409, json: { detail: '请求编号已被使用' } })
          }
          return route.fulfill({ status: 202, json: clone(old.snapshot) })
        }
        let created
        if (payload.mode === 'edit') {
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
        const job = { id: jobId, body: payload, snapshot }
        store.jobs.set(jobId, job)
        store.jobsByRequest.set(payload.request_id, job)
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
        if (!job) return route.fulfill({ status: 404, json: { detail: '任务不可用' } })
        if (['accepted', 'planning', 'composing', 'validating', 'repairing'].includes(job.snapshot.status)) {
          job.snapshot.status = 'cancelled'
        }
        return route.fulfill({ json: clone(job.snapshot) })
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
      const stateMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
      if (stateMatch && method === 'PUT') {
        const appId = decodeURIComponent(stateMatch[1])
        const version = Number(stateMatch[2])
        store.statePuts.push({ appId, version, body: clone(body) })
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
      unexpected.push({ method, path })
      return route.fulfill({ status: 404, json: { detail: '未模拟的实验接口' } })
    }

    unexpected.push({ method, path })
    return route.fulfill({ status: 404, json: { detail: '未模拟的接口' } })
  }

  return { api, handleApi }
}

async function waitFor(check, timeout = 8000, interval = 25) {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (await check()) return
    await new Promise(done => setTimeout(done, interval))
  }
  throw new Error('等待条件超时')
}

async function waitFrameText(frame, selector, expected, timeout = 8000) {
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
  // 本机 Chrome 可能被安全扩展注入脚本；这些请求同样被拦截，页面自身不得发出外部请求。
  const injected = external.filter(url => url.includes('kaspersky-labs.com'))
  const unexpected = external.filter(url => !url.includes('kaspersky-labs.com'))
  assert.deepEqual(unexpected, [], '页面不得加载任何外部请求')
  if (injected.length) console.log(width, '已拦截浏览器扩展注入请求', injected.length, '条')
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

function boxesOverlap(a, b) {
  if (!a || !b) return false
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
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
      text: node?.textContent?.trim().slice(0, 60) || '',
      rect: { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
      viewport: { width: window.innerWidth, height: window.innerHeight, scrollY: window.scrollY },
    }
  })
  assert.ok(hit.ok, `${label} 不应被其他元素遮挡: ${JSON.stringify(hit)}`)
}

async function runPanelScenario(browser, origin, width, evidenceDir) {
  const context = await browser.newContext({ viewport: { width, height: 860 } })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const errors = []
  const external = []
  page.on('pageerror', error => { errors.push(error.message); console.error('pageerror:', error.message) })
  page.on('dialog', dialog => dialog.accept())
  const { api, handleApi } = createPanelMock(page)
  await page.route('**/*', async route => {
    const requestUrl = new URL(route.request().url())
    if (requestUrl.origin !== new URL(origin).origin) {
      external.push(requestUrl.href)
      return route.abort()
    }
    if (!requestUrl.pathname.startsWith('/api/')) return route.continue()
    return handleApi(route, requestUrl, route.request())
  })
  const screenshot = name => page.screenshot({
    path: join(evidenceDir, `${width}-${name}.png`), fullPage: true,
  })

  await page.goto(origin + 'panel')
  await page.waitForFunction(() => window.__panelReady === true)
  await page.getByText('这是双向栈实验。', { exact: true }).waitFor()
  await page.getByText('这是共享栈实验。', { exact: true }).waitFor()
  const controls = page.locator('[data-testid="workspace-target-controls"]')
  assert.equal(await controls.count(), 2, '两个回合都应有目标选择控件')
  const targetBar = page.locator('[data-testid="workspace-target-bar"]')
  const waitTarget = async text => {
    await waitFor(async () => ((await targetBar.locator('.runtime-workspace-target-current').textContent().catch(() => '')) || '').includes(text))
  }
  assert.equal(await targetBar.count(), 0, '未选择目标时不应显示修改目标栏')
  assert.equal(api.editBodies().length, 0)

  const t1Message = page.locator('.runtime-chat-message.assistant').filter({ hasText: '这是双向栈实验。' }).first()
  const t2Message = page.locator('.runtime-chat-message.assistant').filter({ hasText: '这是共享栈实验。' }).first()
  const t1TargetToggle = t1Message.getByRole('button', { name: '选择修改目标', exact: true })
  const t2TargetToggle = t2Message.getByRole('button', { name: '选择修改目标', exact: true })

  // 手选目标：通过键盘打开第一回合实验列表并选择应用
  await t1TargetToggle.focus()
  await page.keyboard.press('Enter')
  const firstCandidate = t1Message.getByRole('button', { name: /双栈共享 · v2/ })
  await firstCandidate.waitFor()
  await firstCandidate.focus()
  await page.keyboard.press('Enter')
  await waitTarget('双栈共享 · v2（回合 t1）')
  await t1Message.locator('[data-testid="workspace-target-turn-t1"]').waitFor()
  assert.equal(api.editBodies().length, 0)

  // 手动切换到第二回合应用，旧回合不显示当前目标
  await t2TargetToggle.click()
  const secondCandidate = t2Message.getByRole('button', { name: /循环队列 · v2/ })
  await secondCandidate.waitFor()
  assert.ok(await t1Message.getByRole('button', { name: '选择修改目标', exact: true }).isVisible())
  assert.ok(await t1Message.locator('[data-testid="workspace-target-turn-t1"]').isVisible())
  await assertClickable(secondCandidate, '第二回合候选目标')
  await secondCandidate.click()
  await waitTarget('循环队列 · v2（回合 t2）')
  await t2Message.locator('[data-testid="workspace-target-turn-t2"]').waitFor()
  assert.equal(await t1Message.locator('[data-testid="workspace-target-turn-t1"]').count(), 0)
  await screenshot('manual-target')

  // 取消目标后无明确目标：两个应用必须选择或取消，不提交旧实验
  await targetBar.getByRole('button', { name: '取消目标', exact: true }).click()
  await targetBar.getByText('已取消修改目标，原实验保持不变。').waitFor()
  assert.equal(await targetBar.locator('.runtime-workspace-target-current').count(), 0)
  const composer = page.getByLabel('学习助手输入')
  await composer.fill('把容量改成 12')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await targetBar.getByText('有多个可用实验，请选择要修改的实验；未选择前不会改动任何旧实验。').waitFor()
  const options = targetBar.getByRole('group', { name: '选择要修改的实验' }).getByRole('button')
  await waitFor(async () => (await options.count()) === 3)
  const optionTexts = await options.allTextContents()
  assert.ok(optionTexts.some(text => text.includes('双栈共享 · v2')))
  assert.ok(optionTexts.some(text => text.includes('循环队列 · v2')))
  assert.equal(api.editBodies().length, 0, '目标未确认前不得提交修改任务')
  await assertClickable(options.nth(0), '歧义候选目标')
  await screenshot('choice-cancel')
  await targetBar.getByRole('button', { name: '取消修改', exact: true }).click()
  await targetBar.getByText('已取消本次修改，原有实验保持不变。').waitFor()
  assert.equal(api.editBodies().length, 0)
  assert.equal(api.appHead('app-a'), 2)
  assert.equal(api.appHead('app-b'), 2)
  await waitFor(() => api.runtimeAccepts.length === 1)
  assert.equal(api.runtimeAccepts[0].message, '把容量改成 12')

  // 手选双栈共享 v2 并连续修改两轮
  await t1Message.getByRole('button', { name: '选择修改目标', exact: true }).click()
  await t1Message.getByRole('button', { name: /双栈共享 · v2/ }).click()
  await waitTarget('双栈共享 · v2（回合 t1）')
  await composer.fill('把容量改成 12')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await waitFor(() => api.editBodies().length === 1)
  const firstEdit = api.editBodies()[0]
  assert.equal(firstEdit.source.kind, 'workspace')
  assert.equal(firstEdit.source.id, 't1')
  assert.equal(firstEdit.mode, 'edit')
  assert.equal(firstEdit.instruction, '把容量改成 12')
  assert.equal(firstEdit.app_id, 'app-a')
  assert.equal(firstEdit.base_version, 2)
  assert.equal(firstEdit.state_revision, 2)
  assert.equal(firstEdit.force_new, false)
  assert.equal(firstEdit.selection, undefined)
  assert.ok(typeof firstEdit.request_id === 'string' && firstEdit.request_id.length > 0)
  await waitTarget('双栈共享 · v3（回合 t1）')
  assert.equal(api.appHead('app-a'), 3)
  assert.ok((await t1Message.locator('.lab').textContent()).includes('双栈共享 · v3'))

  await composer.fill('增加栈满判断')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await waitFor(() => api.editBodies().length === 2)
  const secondEdit = api.editBodies()[1]
  assert.equal(secondEdit.source.id, 't1')
  assert.equal(secondEdit.app_id, 'app-a')
  assert.equal(secondEdit.base_version, 3)
  assert.equal(secondEdit.state_revision, 0)
  assert.equal(secondEdit.instruction, '增加栈满判断')
  assert.notEqual(secondEdit.request_id, firstEdit.request_id)
  await waitTarget('双栈共享 · v4（回合 t1）')
  assert.equal(api.appHead('app-a'), 4)
  assert.ok(api.store.apps.get('app-a').versions.has(1) && api.store.apps.get('app-a').versions.has(2),
    '连续修改保留旧版本回放')
  await screenshot('continuous')

  // 切回第二回合应用，在真实宿主 iframe 中进行状态保存冲突与恢复
  await t2Message.getByRole('button', { name: '选择修改目标', exact: true }).click()
  await t2Message.getByRole('button', { name: /循环队列 · v2/ }).click()
  await waitTarget('循环队列 · v2（回合 t2）')
  const t2Lab = t2Message.locator('.lab')
  await t2Lab.getByRole('button', { name: '互动实验', exact: true }).click()
  const versionCenter = t2Lab.getByRole('region', { name: '实验版本管理' })
  await versionCenter.waitFor()
  const openButton = versionCenter.locator('button.vc-open', { hasText: '循环队列' })
  await openButton.waitFor()
  await openButton.click()
  const t2Article = t2Lab.locator('article').filter({ hasText: '循环队列' }).first()
  await t2Article.waitFor()
  const t2Iframe = t2Lab.locator('iframe').first()
  await t2Iframe.waitFor()
  await waitFrameText(await (await t2Iframe.elementHandle()).contentFrame(), '#counter', '5')
  // 另一个保存先把服务端修订推进到 5，当前帧仍持修订 4
  api.bumpState('app-b', 2, { schema: 's', revision: 5, last_seq: 1, snapshot: { n: 99 } })
  const t2Frame = await (await t2Iframe.elementHandle()).contentFrame()
  await t2Frame.locator('#counter').click()
  await t2Article.getByText('状态已在其他操作中更新，本地修改尚未保存。请放弃本地修改并重新读取最新状态。').waitFor()
  assert.equal(api.store.statePuts.filter(item => item.appId === 'app-b').length, 1)
  await screenshot('save-conflict')
  await t2Article.getByRole('button', { name: '放弃本地修改并读取最新状态', exact: true }).click()
  await waitFrameText(t2Frame, '#counter', '99')
  await t2Article.getByText('状态已在其他操作中更新，本地修改尚未保存。请放弃本地修改并重新读取最新状态。').waitFor({ state: 'detached' })
  assert.equal(api.editBodies().length, 2, '状态冲突后不得自动提交修改')

  // 冲突恢复后再次修改第二回合应用，复用最新已保存修订
  await composer.fill('增加左右两个栈独立入栈和出栈的功能')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await waitFor(() => api.editBodies().length === 3)
  const thirdEdit = api.editBodies()[2]
  assert.equal(thirdEdit.source.id, 't2')
  assert.equal(thirdEdit.app_id, 'app-b')
  assert.equal(thirdEdit.base_version, 2)
  assert.equal(thirdEdit.state_revision, 5)
  assert.equal(thirdEdit.instruction, '增加左右两个栈独立入栈和出栈的功能')
  await waitTarget('循环队列 · v3（回合 t2）')
  assert.equal(api.appHead('app-b'), 3)
  await t2Lab.getByText(/循环队列 · v3/).first().waitFor()

  // 普通状态问答不得误触发修改任务
  const editCountBeforeQuestion = api.editBodies().length
  const acceptsBeforeQuestion = api.runtimeAccepts.length
  await composer.fill('为什么现在不能继续入栈了？')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await waitFor(() => api.runtimeAccepts.length === acceptsBeforeQuestion + 1)
  await page.waitForTimeout(120)
  assert.equal(api.editBodies().length, editCountBeforeQuestion)

  // 刷新恢复：目标坐标按本人详情校验后恢复，宿主保留已打开版本
  await page.reload()
  await page.waitForFunction(() => window.__panelReady === true)
  await waitTarget('循环队列 · v3（回合 t2）')
  const persisted = await page.evaluate(() => {
    const entries = {}
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const key = sessionStorage.key(i)
      if (key && key.includes('workspace-target')) entries[key] = sessionStorage.getItem(key)
    }
    return entries
  })
  assert.ok(Object.keys(persisted).length === 1)
  assert.ok(!JSON.stringify(persisted).includes('增加左右两个栈'))
  assert.ok(!JSON.stringify(persisted).includes('把容量'))
  await screenshot('reload-restored')

  // 显式可视化请求仍走独立任务，不串用当前修改目标，也不重复提交修改任务
  const editCountBeforeExplicit = api.editBodies().length
  const jobsBeforeExplicit = api.store.allJobBodies.length
  const acceptsBeforeExplicit = api.runtimeAccepts.length
  await composer.fill('给我画一个共享栈的流程图')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await waitFor(() => api.runtimeAccepts.length === acceptsBeforeExplicit + 1)
  await waitFor(() => api.store.allJobBodies.length === jobsBeforeExplicit + 1)
  const explicitJob = api.store.allJobBodies[api.store.allJobBodies.length - 1]
  assert.notEqual(explicitJob.mode, 'edit')
  assert.equal(explicitJob.app_id, undefined)
  assert.equal(explicitJob.source.kind, 'workspace')
  assert.ok(explicitJob.source.id !== 't1' && explicitJob.source.id !== 't2')
  assert.equal(explicitJob.request_id, `auto:workspace:${explicitJob.source.id}`)
  assert.equal(api.editBodies().length, editCountBeforeExplicit)
  await waitTarget('循环队列 · v3（回合 t2）')

  // 目标栏可见时的滚动、遮挡与窄屏检查
  const withBar = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, withBar)
  assert.ok(withBar.bar && withBar.composer, '目标栏与输入区应可见')
  assert.ok(!boxesOverlap(withBar.bar, withBar.composer), '目标栏不应遮挡输入区')
  assert.ok(withBar.logScrollable, '对话区域应能滚动到最新消息')
  await page.setViewportSize({ width, height: 520 })
  const narrowWithBar = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, narrowWithBar)
  assert.ok(!boxesOverlap(narrowWithBar.bar, narrowWithBar.composer), '窄屏下目标栏不应遮挡输入区')
  await page.setViewportSize({ width, height: 860 })

  // 切号：storage 事件清理目标与本人缓存
  await page.evaluate(token => {
    localStorage.token = token
    window.dispatchEvent(new StorageEvent('storage', { key: 'token', oldValue: '${TOKEN_1}', newValue: token }))
  }, TOKEN_2)
  await targetBar.waitFor({ state: 'detached' })
  await page.waitForTimeout(120)
  const afterSwitch = await page.evaluate(() => {
    const entries = {}
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const key = sessionStorage.key(i)
      if (key && key.includes('workspace-target')) entries[key] = sessionStorage.getItem(key)
    }
    return entries
  })
  assert.deepEqual(afterSwitch, {}, '切号后必须清理旧账号的修改目标缓存')
  assert.equal(api.editBodies().length, editCountBeforeQuestion)

  // 布局、滚动、遮挡与键盘检查
  const metrics = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, metrics)
  assert.ok(!boxesOverlap(metrics.bar, metrics.composer), '目标栏不应遮挡输入区')
  assert.ok(metrics.logScrollable, '对话区域应能滚动到最新消息')
  await page.setViewportSize({ width, height: 520 })
  const narrowMetrics = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, narrowMetrics)
  await page.setViewportSize({ width, height: 860 })
  assert.deepEqual(api.unexpected, [])
  assert.deepEqual(errors, [])
  assertExternalBlocked(width, external)
  await context.close()
  console.log(width, '工作台多目标、连续修改、冲突、刷新与切号通过')
}

async function runHarnessScenario(browser, origin, width, evidenceDir) {
  const context = await browser.newContext({ viewport: { width, height: 860 } })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const errors = []
  const external = []
  page.on('pageerror', error => { errors.push(error.message); console.error('pageerror:', error.message) })
  page.on('dialog', dialog => dialog.accept())
  const screenshot = name => page.screenshot({
    path: join(evidenceDir, `${width}-${name}.png`), fullPage: true,
  })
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
  ])
  const state = {
    postGate: null,
    jobGates: new Map(),
    deferJobGets: false,
    crossSourceNextDetail: false,
    unexpected: [],
  }
  let prefs = { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' }

  function releasePost() {
    const gate = state.postGate
    state.postGate = null
    gate?.resolve()
  }
  function releaseJobGets() {
    for (const gate of state.jobGates.values()) gate.resolve()
    state.jobGates.clear()
  }

  await page.route('**/*', async route => {
    const requestUrl = new URL(route.request().url())
    if (requestUrl.origin !== new URL(origin).origin) {
      external.push(requestUrl.href)
      return route.abort()
    }
    if (!requestUrl.pathname.startsWith('/api/')) return route.continue()
    const req = route.request()
    const url = requestUrl
    const path = url.pathname
    const method = req.method()
    const raw = req.postData()
    let body
    if (raw) {
      try { body = JSON.parse(raw) } catch { body = raw }
    }
    store.requests.push({ method, path, body: clone(body) })
    const token = req.headers()['authorization'] || ''
    if (path === '/api/learning/reflections' && method === 'GET') {
      return route.fulfill({ json: { items: [] } })
    }
    if (path === '/api/ocr/limits' && method === 'GET') {
      return route.fulfill({ json: { max_file_mb: 10, max_files: 5, max_total_mb: 50, pdf_batch_pages: 20 } })
    }
    if (path === '/api/visual-apps/preferences' && method === 'GET') {
      return route.fulfill({ json: prefs })
    }
    if (path === '/api/visual-apps' && method === 'GET') {
      const sourceId = url.searchParams.get('source_id')
      const apps = [...store.apps.values()].filter(app => !sourceId || app.source.id === sourceId)
      return route.fulfill({ json: { items: apps.map(app => summaryResponse(app, app.versions.get(app.head))), cursor: null } })
    }
    if (path === '/api/visual-apps/jobs' && method === 'POST') {
      const payload = clone(body)
      store.allJobBodies.push(payload)
      if (payload.mode === 'edit') store.editJobBodies.push(payload)
      if (state.postGate) await state.postGate.promise
      if (payload.mode === 'edit') {
        const result = store.publishEdit(payload)
        if (result.error) return route.fulfill({ status: result.error, json: { detail: result.detail } })
        const jobId = store.nextJobId()
        const snapshot = {
          job_id: jobId, status: 'ready', slots: [result.slot], cursor: 1, sequence: 1,
          code: null, clarification: null,
        }
        store.jobs.set(jobId, { id: jobId, body: payload, snapshot })
        return route.fulfill({ status: 202, json: clone(snapshot) })
      }
      const result = store.publishNew(payload)
      const jobId = `job-${++store.nextJobSeq}`
      store.jobs.set(jobId, {
        id: jobId, body: payload,
        snapshot: { job_id: jobId, status: 'ready', slots: [result.slot], cursor: 1, sequence: 1, code: null, clarification: null },
      })
      return route.fulfill({ status: 202, json: clone(store.jobs.get(jobId).snapshot) })
    }
    const jobMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)$/)
    if (jobMatch && method === 'GET') {
      const jobId = decodeURIComponent(jobMatch[1])
      const job = store.jobs.get(jobId)
      if (!job) return route.fulfill({ status: 404, json: { detail: '任务不可用' } })
      if (state.deferJobGets) {
        let gate = state.jobGates.get(jobId)
        if (!gate) {
          gate = deferred()
          state.jobGates.set(jobId, gate)
        }
        await gate.promise
        state.jobGates.delete(jobId)
      }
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
      const app = store.apps.get(decodeURIComponent(versionMatch[1]))
      const record = app?.versions.get(Number(versionMatch[2]))
      if (!app || !record) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      const response = detailResponse(app, record)
      if (state.crossSourceNextDetail && app.id === 'app-a' && record.version === 2) {
        state.crossSourceNextDetail = false
        response.source = { kind: 'workspace', id: 't2' }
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
      const app = store.apps.get(decodeURIComponent(stateMatch[1]))
      const record = app?.versions.get(Number(stateMatch[2]))
      if (!app || !record) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      const current = record.state || {}
      if (body?.schema !== record.artifact.state_schema || body?.revision !== (current.revision ?? 0)
        || body?.last_seq <= (current.last_seq ?? -1)) {
        return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
      }
      record.state = { schema: body.schema, revision: body.revision + 1, last_seq: body.last_seq, snapshot: clone(body.snapshot) }
      return route.fulfill({ json: clone(record.state) })
    }
    state.unexpected.push({ method, path, token: !!token })
    return route.fulfill({ status: 404, json: { detail: '未模拟接口' } })
  })

  await page.goto(origin + 'harness')
  await page.waitForFunction(() => window.__harnessReady === true)
  await page.locator('[data-testid="workspace-target-controls"]').first().waitFor()

  // 跨来源详情必须拒绝，不写入目标或缓存
  state.crossSourceNextDetail = true
  const crossSource = await page.evaluate(() => window.__harness.select({ sourceTurn: 't1', appId: 'app-a', version: 2 }))
  assert.equal(crossSource, false)
  const crossState = await page.evaluate(() => window.__harness.state())
  assert.equal(crossState.target, null)
  assert.ok(crossState.error.includes('跨来源'))
  assert.deepEqual(crossState.storage, {})

  // 快速重复提交同一请求只发一次 POST；不同修改排队不丢失
  assert.equal(await page.evaluate(() => window.__harness.select({ sourceTurn: 't1', appId: 'app-a', version: 2 })), true)
  state.postGate = deferred()
  const firstSubmit = page.evaluate(() => window.__harness.submit('把容量改成 12', ['t1']))
  await waitFor(async () => store.editJobBodies.length === 1)
  const duplicateSubmit = page.evaluate(() => window.__harness.submit('把容量改成 12', ['t1']))
  const queuedSubmit = await page.evaluate(() => window.__harness.submit('增加栈满判断', ['t1']))
  assert.equal(queuedSubmit.status, 'queued')
  await waitFor(async () => (await page.evaluate(() => window.__harness.state().queued)) === 1)
  assert.equal(store.editJobBodies.length, 1, '快速重复提交不得发起第二个 POST')
  releasePost()
  const firstOutcome = await firstSubmit
  assert.equal(firstOutcome.status, 'submitted')
  const duplicateOutcome = await duplicateSubmit
  assert.equal(duplicateOutcome.status, 'duplicate')
  await waitFor(async () => store.editJobBodies.length === 2)
  assert.equal(store.editJobBodies[0].base_version, 2)
  assert.equal(store.editJobBodies[0].state_revision, 2)
  assert.equal(store.editJobBodies[1].base_version, 3)
  assert.equal(store.editJobBodies[1].state_revision, 0)
  assert.notEqual(store.editJobBodies[0].request_id, store.editJobBodies[1].request_id)
  await waitFor(async () => (await page.evaluate(() => window.__harness.state().target?.version)) === 4)

  // 旧任务晚到不得覆盖新切换的目标
  assert.equal(await page.evaluate(() => window.__harness.select({ sourceTurn: 't2', appId: 'app-b', version: 2 })), true)
  state.deferJobGets = true
  const lateSubmit = await page.evaluate(() => window.__harness.submit('增加栈满判断', ['t2']))
  assert.equal(lateSubmit.status, 'submitted')
  await waitFor(async () => store.jobs.size >= 3)
  assert.equal(await page.evaluate(() => window.__harness.select({ sourceTurn: 't1', appId: 'app-a', version: 4 })), true)
  await waitFor(async () => (await page.evaluate(() => window.__harness.state().target?.appId)) === 'app-a')
  releaseJobGets()
  await page.waitForTimeout(120)
  const afterLate = await page.evaluate(() => window.__harness.state())
  assert.equal(afterLate.target.appId, 'app-a')
  assert.equal(afterLate.target.version, 4)

  // 移除回合清理目标与缓存
  state.deferJobGets = false
  assert.equal(await page.evaluate(() => window.__harness.select({ sourceTurn: 't2', appId: 'app-b', version: 3 })), true)
  await page.evaluate(() => window.__harness.removeTurn('t2'))
  const removed = await page.evaluate(() => window.__harness.state())
  assert.equal(removed.target, null)
  assert.deepEqual(removed.storage, {})
  assert.equal(removed.choice, null)
  assert.equal(await page.locator('[data-testid="workspace-target-turn-t2"]').count(), 0)
  await screenshot('harness-remove')

  // 切号清理目标与缓存，迟到详情不写回
  assert.equal(await page.evaluate(() => window.__harness.select({ sourceTurn: 't1', appId: 'app-a', version: 4 })), true)
  const beforeSwitch = await page.evaluate(() => window.__harness.state())
  assert.ok(Object.keys(beforeSwitch.storage).length === 1)
  await page.evaluate(() => window.__harness.switchAccount())
  const switched = await page.evaluate(() => window.__harness.state())
  assert.equal(switched.target, null)
  assert.deepEqual(switched.storage, {})

  // 卸载清理目标、缓存与未完成请求
  await page.evaluate(token => { localStorage.token = token }, TOKEN_1)
  state.deferJobGets = true
  const unmountSelect = await page.evaluate(() => window.__harness.select({ sourceTurn: 't1', appId: 'app-a', version: 4 }))
  assert.equal(unmountSelect, true, '卸载前应能重新选择目标')
  const unmountSubmit = await page.evaluate(() => window.__harness.submit('增加栈满判断', ['t1']))
  assert.equal(unmountSubmit.status, 'submitted')
  await waitFor(async () => store.jobs.size >= 4)
  await page.locator('#toggle-mount').click()
  await page.locator('[data-testid="workspace-target-controls"]').first().waitFor({ state: 'detached' })
  const unmounted = await page.evaluate(() => window.__harness.state())
  assert.equal(unmounted.target, null)
  assert.deepEqual(unmounted.storage, {})
  assert.equal(unmounted.error, '')
  releaseJobGets()
  await page.waitForTimeout(120)
  const afterUnmountLate = await page.evaluate(() => window.__harness.state())
  assert.equal(afterUnmountLate.target, null)
  assert.deepEqual(afterUnmountLate.storage, {})

  const metrics = await layoutMetrics(page)
  assertNoHorizontalOverflow(width, metrics)
  assert.deepEqual(state.unexpected, [])
  assert.deepEqual(errors, [])
  assertExternalBlocked(width, external)
  await context.close()
  console.log(width, '低层重复提交、排队、迟到、移除与切号通过')
}

const cache = mkdtempSync(join(tmpdir(), 'gui-v1-w08b-vite-'))
const evidenceDir = mkdtempSync(join(tmpdir(), 'gui-v1-w08b-evidence-'))
const server = await createServer({
  configFile: false,
  cacheDir: cache,
  resolve: { alias: { '@': resolve('src') } },
  server: { host: '127.0.0.1', port: 0 },
  plugins: [vue(), {
    name: 'gui-v1-w08b-fixture',
    configureServer(s) {
      s.middlewares.use('/panel', async (_, res) => {
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml('/panel', PANEL_FIXTURE))
      })
      s.middlewares.use('/harness', async (_, res) => {
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml('/harness', HARNESS_FIXTURE))
      })
    },
  }],
})
let browser
try {
  await server.listen()
  const origin = server.resolvedUrls.local[0]
  console.log('origin:', origin)
  console.log('evidence:', evidenceDir)
  browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true })
  for (const width of [390, 768, 1366]) {
    await runPanelScenario(browser, origin, width, evidenceDir)
    await runHarnessScenario(browser, origin, width, evidenceDir)
  }
  console.log('screenshots:', evidenceDir)
} finally {
  await browser?.close()
  await server.close()
  rmSync(cache, { recursive: true, force: true })
}
