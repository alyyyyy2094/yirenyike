import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve, join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer as createNetServer } from 'node:net'
import assert from 'node:assert/strict'

// 仅使用手写静态夹具、模拟 API 与独立 Chromium 上下文；不读取真实账号或外部服务。
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../../..')
const TOKEN_1 = 'x.eyJzdWIiOiIxIn0.x'
const TOKEN_2 = 'x.eyJzdWIiOiIyIn0.x'
const LABEL = '资料实验'
const SPLIT = '分栏'
const INLINE = '内嵌'
const FULLSCREEN = '切换全屏'

const COUNTER_HTML = `<output id="motion"></output><output id="ack"></output>
<div style="height:520px"></div>
<button id="counter">0</button>
<script>
const counter=document.getElementById('counter'),ack=document.getElementById('ack'),motion=document.getElementById('motion')
counter.onclick=()=>{const n=Number(counter.textContent)+1;counter.textContent=String(n);LearningUI.stateChanged({n})}
LearningUI.on('restore',state=>{counter.textContent=String(state.n)})
LearningUI.on('saveAck',payload=>{ack.textContent='saved:r'+payload.revision})
LearningUI.on('pause',()=>{document.body.dataset.paused='1'})
LearningUI.on('resume',()=>{document.body.dataset.paused='0'})
LearningUI.on('motion',value=>{motion.textContent=String(value)})
LearningUI.on('theme',()=>{document.body.dataset.scheme=document.documentElement.style.colorScheme||''})
</script>`

const DUAL_FIXTURE = `<style>
html[data-theme='light']{color-scheme:light;--bg-card:#ffffff;--text-primary:#222222;--bg-divider:#cccccc;--text-secondary:#555555}
html[data-theme='dark']{color-scheme:dark;--bg-card:#1e1e2e;--text-primary:#eeeeee;--bg-divider:#556677;--text-secondary:#bbbbbb}
body{margin:0;font-family:system-ui}
.spacer{height:900px}
</style>
<button id="foreign-full" type="button">外部全屏</button>
<div id="foreign" style="padding:8px;border:1px solid #888">外部全屏目标</div>
<div id="app"></div>
<script>localStorage.token='${TOKEN_1}';document.documentElement.dataset.theme='light';document.getElementById('foreign-full').onclick=()=>document.getElementById('foreign').requestFullscreen()</script>
<script type="module">
import { createApp, defineComponent, h, ref } from 'vue'
import Lab from '/src/features/visual-apps/VisualLab.vue'
const Root=defineComponent({
  setup(){
    const show1=ref(true),show2=ref(true),disabled1=ref(false),disabled2=ref(false)
    window.__fixture={
      setVisible(which,value){ if(which==='1')show1.value=value; else show2.value=value },
      setDisabled(which,value){ if(which==='1')disabled1.value=value; else disabled2.value=value },
      setTheme(value){ document.documentElement.dataset.theme=value },
    }
    return ()=>h('div',{class:'fixture-page'},[
      h('div',{class:'spacer'}),
      h('section',{id:'slot1'},[show1.value?h(Lab,{key:'lab-one',kind:'material',id:'1',disabled:disabled1.value}):null]),
      h('section',{id:'slot2'},[show2.value?h(Lab,{key:'lab-two',kind:'material',id:'2',disabled:disabled2.value}):null]),
      h('div',{class:'spacer'}),
    ])
  },
})
createApp(Root).mount('#app')
</script>`

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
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

function createMockApi(page) {
  const apps = new Map()
  const requests = []
  const unexpected = []
  let prefs = { trigger: 'smart', complexity: 'standard', motion: 'normal', layout: 'inline', code: 'auto' }

  function addApp(id, options = {}) {
    const {
      title = `count${id.toUpperCase()}`,
      sourceId = '1',
      html = COUNTER_HTML,
      initial = { n: 1 },
      version = 1,
      topic,
    } = options
    const app = { id, title, sourceId, topic, versions: new Map(), favoriteVersion: null }
    for (let v = 1; v <= version; v += 1) {
      app.versions.set(v, {
        version: v,
        artifact: { runtime_version: '2', state_schema: 's', html },
        state: { schema: 's', revision: 1, last_seq: 0, snapshot: clone(initial) },
        verification: { tested: ['counter'], checks: [], data_policy: 'illustrative' },
      })
    }
    apps.set(id, app)
    return app
  }

  function summaryOf(app, version) {
    const record = app.versions.get(version)
    return {
      app_id: app.id,
      version: record.version,
      head_version: app.versions.size,
      title: app.title,
      favorite: app.favoriteVersion === record.version,
      source: { kind: 'material', id: app.sourceId },
      instruction: '',
      topic: app.topic,
      verification: clone(record.verification),
    }
  }

  function detailOf(app, version) {
    const record = app.versions.get(version)
    return {
      ...summaryOf(app, version),
      artifact: clone(record.artifact),
      state: clone(record.state),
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

  page.route('**/api/**', async route => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname
    const method = req.method()
    if (path === '/api/visual-apps/preferences' && method === 'GET') {
      record(route, 'preferences')
      return route.fulfill({ json: prefs })
    }
    if (path === '/api/visual-apps/preferences' && method === 'PUT') {
      const entry = record(route, 'save-preferences')
      prefs = { ...prefs, ...(entry.body || {}) }
      return route.fulfill({ json: prefs })
    }
    if (path === '/api/visual-apps' && method === 'GET') {
      const favorite = url.searchParams.get('favorite') === 'true'
      const kind = favorite ? 'list-favorites' : 'list'
      record(route, kind)
      const sourceKind = url.searchParams.get('kind')
      const sourceId = url.searchParams.get('source_id')
      let items = [...apps.values()]
      if (favorite) items = items.filter(app => app.favoriteVersion !== null)
      else if (sourceKind || sourceId) {
        items = items.filter(app => (!sourceKind || app.sourceId === sourceId) && (!sourceId || app.sourceId === sourceId))
      }
      items.sort((a, b) => a.id.localeCompare(b.id))
      return route.fulfill({
        json: {
          items: items.map(app => summaryOf(app, favorite ? app.favoriteVersion : app.versions.size)),
          cursor: null,
        },
      })
    }
    let match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
    if (match && method === 'GET') {
      const appId = decodeURIComponent(match[1])
      const version = Number(match[2])
      record(route, 'detail', { appId, version })
      const app = apps.get(appId)
      if (!app || !app.versions.has(version)) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      return route.fulfill({ json: detailOf(app, version) })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
    if (match && method === 'GET') {
      const appId = decodeURIComponent(match[1])
      record(route, 'versions', { appId })
      const app = apps.get(appId)
      if (!app) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      const items = [...app.versions.keys()].sort((a, b) => b - a).map(v => summaryOf(app, v))
      return route.fulfill({ json: { items, cursor: null } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
    if (match && method === 'PUT') {
      const appId = decodeURIComponent(match[1])
      const version = Number(match[2])
      const entry = record(route, 'state', { appId, version })
      const app = apps.get(appId)
      const current = app?.versions.get(version)
      if (!app || !current) return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      const body = entry.body
      const saved = current.state
      if (body?.schema !== current.artifact.state_schema
        || body?.revision !== saved.revision
        || body?.last_seq <= saved.last_seq) {
        return route.fulfill({ status: 409, json: { detail: '请重新加载最新状态' } })
      }
      current.state = {
        schema: body.schema,
        revision: body.revision + 1,
        last_seq: body.last_seq,
        snapshot: clone(body.snapshot),
      }
      return route.fulfill({ json: clone(current.state) })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/favorite$/)
    if (match && method === 'PUT') {
      const appId = decodeURIComponent(match[1])
      const entry = record(route, 'favorite', { appId })
      const app = apps.get(appId)
      const body = entry.body
      if (!app || !body || !app.versions.has(body.version)) {
        return route.fulfill({ status: 404, json: { detail: '版本不可用' } })
      }
      app.favoriteVersion = body.favorite ? body.version : null
      return route.fulfill({ json: { version: body.version, favorite: body.favorite } })
    }
    match = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/explain$/)
    if (match && method === 'POST') {
      record(route, 'explain', { appId: decodeURIComponent(match[1]) })
      return route.fulfill({ json: { answer: '示例解释', revision: route.request().postDataJSON()?.revision ?? 0 } })
    }
    const unknown = record(route, 'unexpected')
    unexpected.push(unknown)
    return route.fulfill({ status: 404, json: { detail: '未模拟的接口' } })
  })

  return {
    apps,
    requests,
    unexpected,
    addApp,
    stateRequests(appId) {
      return requests.filter(item => item.kind === 'state' && item.appId === appId)
    },
    putCount(appId) {
      return requests.filter(item => item.kind === 'state' && item.appId === appId).length
    },
    favoriteCount(appId) {
      return requests.filter(item => item.kind === 'favorite' && item.appId === appId).length
    },
  }
}

async function openDualLabs(page, withSecond = true) {
  const api = createMockApi(page)
  api.addApp('a', { title: 'countA', sourceId: '1', initial: { n: 1 } })
  if (withSecond) api.addApp('b', { title: 'countB', sourceId: '2', initial: { n: 10 } })
  await page.goto(origin + '/dual')
  await page.waitForFunction(() => typeof window.__fixture === 'object')
  return api
}

async function expandLab(page, slot, titlePattern) {
  const lab = page.locator(`${slot} .lab`)
  await lab.getByRole('button', { name: LABEL, exact: true }).click()
  const panel = lab.getByRole('region', { name: '实验版本管理' })
  await panel.waitFor()
  const open = panel.locator('button.vc-open', { hasText: titlePattern })
  await open.waitFor()
  await open.click()
  const article = lab.locator('article').filter({ hasText: titlePattern }).first()
  await article.waitFor()
  const iframe = lab.locator('iframe')
  await iframe.waitFor()
  const handle = await iframe.elementHandle()
  const frame = await handle.contentFrame()
  assert.ok(frame, 'iframe 内容上下文存在')
  await frame.locator('#counter').waitFor()
  return { lab, panel, article, iframe, handle, frame }
}

async function suppressDebounce(page) {
  await page.evaluate(() => {
    if (window.__originalSetTimeout) return
    window.__originalSetTimeout = window.setTimeout
    window.setTimeout = function (callback, delay, ...args) {
      if (delay === 450) return 0
      return window.__originalSetTimeout(callback, delay, ...args)
    }
  })
}

async function domClick(page, slot, text) {
  await page.evaluate(({ slot, text }) => {
    const lab = document.querySelector(`${slot} .lab`)
    const button = [...lab.querySelectorAll('button')].find(item => item.textContent.trim() === text)
    if (!button) throw new Error(`未找到按钮 ${text}`)
    button.click()
  }, { slot, text })
}

async function waitLayout(page, slot, mode, kind) {
  await page.waitForFunction(({ slot, mode, kind }) => {
    const lab = document.querySelector(`${slot} .lab`)
    if (!lab || lab.getAttribute('data-layout') !== mode) return false
    if (kind !== undefined) return lab.getAttribute('data-fullscreen-kind') === kind
    return true
  }, { slot, mode, kind }, { timeout: 6000 })
}

async function channelOf(page, slot) {
  return await page.evaluate(slot => {
    const frame = document.querySelector(`${slot} iframe`)
    const srcdoc = frame?.getAttribute('srcdoc') || ''
    return srcdoc.match(/const channel="([^"]+)"/)?.[1] || ''
  }, slot)
}

async function assertNoOverflow(page, label) {
  const result = await page.evaluate(() => ({
    doc: document.documentElement.scrollWidth > innerWidth + 1,
    body: document.body ? document.body.scrollWidth > innerWidth + 1 : false,
    width: innerWidth,
  }))
  assert.equal(result.doc, false, `${label}: 页面不应横向溢出 ${JSON.stringify(result)}`)
  assert.equal(result.body, false, `${label}: body 不应横向溢出 ${JSON.stringify(result)}`)
}

async function assertHitVisible(locator, label) {
  const info = await locator.evaluate(el => {
    const r = el.getBoundingClientRect()
    const x = Math.min(innerWidth - 1, Math.max(0, r.left + r.width / 2))
    const y = Math.min(innerHeight - 1, Math.max(0, r.top + r.height / 2))
    const hit = document.elementFromPoint(x, y)
    return {
      ok: r.width > 0 && r.height > 0 && r.left >= -1 && r.right <= innerWidth + 1
        && r.top >= -1 && r.bottom <= innerHeight + 1
        && !!hit && (hit === el || el.contains(hit) || hit.contains(el)),
      rect: { x: r.x, y: r.y, width: r.width, height: r.height },
      hit: hit?.tagName,
    }
  })
  assert.ok(info.ok, `${label} 应位于视口内且未被遮挡: ${JSON.stringify(info)}`)
}

async function assertClickable(locator, label) {
  await locator.scrollIntoViewIfNeeded()
  await assertHitVisible(locator, label)
}

async function assertStickyReturn(page, slot, label, maxViewportHeight) {
  const sticky = page.locator(`${slot} .lab .layout-controls button`).first()
  const box = await sticky.boundingBox()
  assert.ok(box && box.width > 0 && box.height > 0, `${label}: 返回按钮应有尺寸`)
  assert.ok(box.y >= -1 && box.y + box.height <= maxViewportHeight + 1, `${label}: 返回按钮应在视口内 ${JSON.stringify(box)}`)
  const hit = await sticky.evaluate(el => {
    const r = el.getBoundingClientRect()
    const target = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
    return !!target && (target === el || el.contains(target) || target.contains(el))
  })
  assert.ok(hit, `${label}: 返回按钮不应被遮挡`)
}

const screenshots = []
async function shot(page, name, width) {
  const path = join(tmpdir(), `gui-w07c-${name}-${width}.png`)
  await page.screenshot({ path })
  screenshots.push(path)
  console.log('截图', path)
}

let origin = ''
let cacheDir = ''
let server

async function dualLayoutScenario(page, width) {
  const api = await openDualLabs(page)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  const s2 = await expandLab(page, '#slot2', /countB · v1/)

  // 两个实例同版本号且各自独立
  assert.equal(api.apps.get('a').versions.size, 1)
  assert.equal(api.apps.get('b').versions.size, 1)
  assert.equal((await page.locator('#slot1 button.vc-open').first().textContent()).trim(), 'countA · v1')
  assert.equal((await page.locator('#slot2 button.vc-open').first().textContent()).trim(), 'countB · v1')

  await page.evaluate(() => {
    window.__f1 = document.querySelector('#slot1 iframe')
    window.__f2 = document.querySelector('#slot2 iframe')
  })
  await s1.frame.evaluate(() => { window.__marker = 'A1' })
  await s2.frame.evaluate(() => { window.__marker = 'B2' })
  const chA = await channelOf(page, '#slot1')
  const chB = await channelOf(page, '#slot2')
  assert.ok(chA && chB && chA !== chB, '两个实例应使用独立消息通道')

  // 主题与减少动态效果
  await page.evaluate(() => window.__fixture.setTheme('dark'))
  await waitFor(async () => await s1.frame.evaluate(() => document.documentElement.style.colorScheme) === 'dark')
  assert.equal(await s2.frame.evaluate(() => document.documentElement.style.colorScheme), 'dark')
  await page.evaluate(() => window.__fixture.setTheme('light'))
  await waitFor(async () => await s1.frame.evaluate(() => document.documentElement.style.colorScheme) === 'light')
  await page.evaluate(() => window.__fixture.setTheme('dark'))
  await waitFor(async () => await s1.frame.evaluate(() => document.documentElement.style.colorScheme) === 'dark')
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await waitFor(async () => await s1.frame.locator('#motion').textContent() === 'reduced')
  await waitFor(async () => await s2.frame.locator('#motion').textContent() === 'reduced')

  // 暂停与提问，后续切换布局必须保留
  await page.locator('#slot1').getByRole('button', { name: '暂停', exact: true }).click()
  await waitFor(async () => await s1.frame.evaluate(() => document.body.dataset.paused) === '1')
  const q1 = page.locator('#slot1').getByLabel('当前实验问题')
  await q1.fill('为什么不能入栈？')

  await suppressDebounce(page)
  await page.evaluate(() => window.scrollTo(0, 240))
  await domClick(page, '#slot1', SPLIT)
  await waitLayout(page, '#slot1', 'split')
  assert.equal(await page.locator('.lab.split').count(), 1)
  assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
  assert.equal(await page.locator('#slot2 .lab.split').count(), 0)
  assert.equal(Math.round(await page.evaluate(() => window.scrollY)), 240, '进入分栏不应丢失页面滚动')
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  assert.equal(await s1.frame.locator('#counter').textContent(), '1')
  assert.equal(await q1.inputValue(), '为什么不能入栈？')
  assert.equal(await s1.frame.evaluate(() => document.body.dataset.paused), '1')
  assert.equal(await s1.frame.evaluate(() => document.documentElement.style.colorScheme), 'dark')
  assert.equal(await s1.frame.locator('#motion').textContent(), 'reduced')
  assert.equal(await page.locator('#slot1 .lab.split').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(30, 30, 46)')
  assert.equal(await page.locator('#slot1 .lab.split').evaluate(el => getComputedStyle(el).transitionDuration), '0s')
  await assertNoOverflow(page, `${width} 分栏`)
  await assertHitVisible(page.locator('#slot1 .lab.split .layout-controls button').first(), `${width} 分栏返回按钮`)
  await shot(page, 'split', width)

  // 两个实例互斥：B 进入分栏时 A 回到内嵌且保留状态
  await domClick(page, '#slot2', SPLIT)
  await waitLayout(page, '#slot2', 'split')
  await waitLayout(page, '#slot1', 'inline')
  assert.equal(await page.locator('.lab.split').count(), 1)
  assert.equal(await page.locator('#slot2 .lab.split').count(), 1)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  assert.equal(await q1.inputValue(), '为什么不能入栈？')
  await domClick(page, '#slot1', SPLIT)
  await waitLayout(page, '#slot1', 'split')
  await waitLayout(page, '#slot2', 'inline')
  assert.equal(await page.locator('.lab.split').count(), 1)
  assert.equal(await page.evaluate(() => window.__f2 === document.querySelector('#slot2 iframe')), true)
  assert.equal(await s2.frame.evaluate(() => window.__marker), 'B2')

  // 未保存操作只存在同一个 iframe 中，布局切换不触发写入
  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '2')
  assert.equal(await s2.frame.locator('#counter').textContent(), '10')
  assert.equal(api.putCount('a'), 0)
  assert.equal(api.putCount('b'), 0)

  // 原生全屏：同 iframe、未保存操作、提问、暂停、主题保留，退出恢复分栏与焦点
  await page.locator('#slot1 .lab.split').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === document.querySelector('#slot1 .lab'))
  await waitLayout(page, '#slot1', 'fullscreen', 'native')
  assert.equal(await page.locator('#slot1 .lab.split').count(), 0)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  assert.equal(await s1.frame.locator('#counter').textContent(), '2')
  assert.equal(await q1.inputValue(), '为什么不能入栈？')
  assert.equal(await s1.frame.evaluate(() => document.body.dataset.paused), '1')
  assert.equal(await s1.frame.locator('#motion').textContent(), 'reduced')
  await assertNoOverflow(page, `${width} 原生全屏`)
  await shot(page, 'native-fullscreen', width)
  await q1.focus()
  await q1.fill('全屏内的问题')
  await page.evaluate(() => document.exitFullscreen())
  await page.waitForFunction(() => document.fullscreenElement === null)
  await waitLayout(page, '#slot1', 'split')
  assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.locator('#counter').textContent(), '2')
  assert.equal(await q1.inputValue(), '全屏内的问题')
  assert.equal(await s1.frame.evaluate(() => document.body.dataset.paused), '1')
  assert.equal(await page.evaluate(() => document.querySelector('#slot1 .lab').contains(document.activeElement)), true)
  await assertNoOverflow(page, `${width} 退出全屏`)

  // 返回内嵌并恢复滚动、焦点与暂停状态
  await page.evaluate(() => window.scrollTo(0, 240))
  await domClick(page, '#slot1', INLINE)
  await waitLayout(page, '#slot1', 'inline')
  assert.equal(await page.locator('.lab.split').count(), 0)
  assert.equal(Math.round(await page.evaluate(() => window.scrollY)), 240, '退出分栏应恢复页面滚动')
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await q1.inputValue(), '全屏内的问题')
  assert.equal(await s1.frame.evaluate(() => document.body.dataset.paused), '1')
  await page.locator('#slot1').getByRole('button', { name: '继续', exact: true }).click()
  await waitFor(async () => await s1.frame.evaluate(() => document.body.dataset.paused) === '0')

  // 布局切换后延迟保存只发生一次，B 独立保存
  assert.equal(api.putCount('a'), 0)
  await page.evaluate(() => window.dispatchEvent(new Event('blur')))
  await waitFor(() => api.putCount('a') === 1)
  assert.deepEqual(api.stateRequests('a')[0].body, {
    schema: 's', revision: 1, last_seq: 1, snapshot: { n: 2 },
  })
  await waitFrameText(s1.frame, '#ack', 'saved:r2')
  assert.equal(api.putCount('b'), 0)
  await s2.frame.locator('#counter').click()
  await waitFrameText(s2.frame, '#counter', '11')
  await page.evaluate(() => window.dispatchEvent(new Event('blur')))
  await waitFor(() => api.putCount('b') === 1)
  assert.deepEqual(api.stateRequests('b')[0].body, {
    schema: 's', revision: 1, last_seq: 1, snapshot: { n: 11 },
  })
  await waitFrameText(s2.frame, '#ack', 'saved:r2')
  assert.equal(api.putCount('a'), 1)

  // 消息通道隔离：A 伪造 B 的频道、宿主伪造频道均被忽略
  await s1.frame.evaluate(channel => parent.postMessage({ channel, type: 'stateChanged', seq: 900, payload: { n: 777 } }, '*'), chB)
  await page.evaluate(channel => window.postMessage({ channel, type: 'stateChanged', seq: 901, payload: { n: 888 } }, '*'), chA)
  await page.waitForTimeout(140)
  assert.equal(await s2.frame.locator('#counter').textContent(), '11')
  assert.equal(await s1.frame.locator('#counter').textContent(), '2')
  await page.evaluate(() => window.dispatchEvent(new Event('blur')))
  await page.waitForTimeout(650)
  assert.equal(api.putCount('a'), 1)
  assert.equal(api.putCount('b'), 1)
  assert.deepEqual(api.stateRequests('a')[0].body.snapshot, { n: 2 })
  assert.deepEqual(api.stateRequests('b')[0].body.snapshot, { n: 11 })
  assert.deepEqual(api.unexpected, [])
}

async function fallbackForeignScenario(page, width) {
  const api = await openDualLabs(page)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  const s2 = await expandLab(page, '#slot2', /countB · v1/)
  await page.evaluate(() => {
    window.__f1 = document.querySelector('#slot1 iframe')
    window.__f2 = document.querySelector('#slot2 iframe')
  })
  await s1.frame.evaluate(() => { window.__marker = 'A1' })
  await s2.frame.evaluate(() => { window.__marker = 'B2' })
  await suppressDebounce(page)
  const q1 = page.locator('#slot1').getByLabel('当前实验问题')
  await q1.fill('拒绝降级前的问题')

  await domClick(page, '#slot1', SPLIT)
  await waitLayout(page, '#slot1', 'split')
  const savedRoot = await page.locator('#slot1 .lab.split').evaluate(el => {
    const max = el.scrollHeight - el.clientHeight
    el.scrollTop = Math.min(140, Math.max(0, max))
    return el.scrollTop
  })
  assert.ok(savedRoot > 0, `${width} 分栏内容应可滚动`)

  // 申请被拒 + 重复点击只发一次 + 页面内降级与明确提示
  await page.evaluate(() => {
    const el = document.querySelector('#slot1 .lab')
    window.__rejectCalls = 0
    el.requestFullscreen = () => {
      window.__rejectCalls += 1
      return new Promise((_, reject) => {
        setTimeout(() => reject(new DOMException('denied', 'NotAllowedError')), 60)
      })
    }
  })
  await page.evaluate(() => {
    const button = [...document.querySelectorAll('#slot1 .lab .layout-controls button')]
      .find(item => item.textContent.trim() === '切换全屏')
    button.click()
    button.click()
  })
  const notice = page.locator('#slot1 .layout-notice')
  await notice.waitFor()
  assert.match(await notice.textContent(), /页面内全屏/)
  await waitLayout(page, '#slot1', 'fullscreen', 'fallback')
  assert.equal(await page.evaluate(() => window.__rejectCalls), 1, '重复点击只应发起一次全屏申请')
  assert.equal(await page.evaluate(() => document.fullscreenElement), null)
  assert.equal(await page.locator('#slot1 .fullscreen-fallback').count(), 1)
  assert.equal(await page.locator('#slot1 .lab.split').count(), 0)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  assert.equal(await q1.inputValue(), '拒绝降级前的问题')
  assert.equal(api.putCount('a'), 0)
  await assertNoOverflow(page, `${width} 降级全屏`)
  await assertHitVisible(page.locator('#slot1 .fullscreen-fallback .layout-controls button').first(), `${width} 降级全屏控件`)
  await shot(page, 'fallback', width)

  // 降级全屏内滚动，Esc 返回分栏并恢复分栏滚动
  await page.locator('#slot1 .lab').evaluate(el => { el.scrollTop = Math.min(80, el.scrollHeight - el.clientHeight) })
  await page.locator('#slot1 .lab .layout-controls button').first().focus()
  await page.keyboard.press('Escape')
  await waitLayout(page, '#slot1', 'split')
  assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
  assert.equal(Math.round(await page.locator('#slot1 .lab.split').evaluate(el => el.scrollTop)), Math.round(savedRoot))
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  assert.equal(await q1.inputValue(), '拒绝降级前的问题')
  await page.evaluate(() => { delete document.querySelector('#slot1 .lab').requestFullscreen })
  await domClick(page, '#slot1', INLINE)
  await waitLayout(page, '#slot1', 'inline')

  // 自己的原生全屏：再次点击退出且焦点回到实验内
  await page.locator('#slot1 .lab').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === document.querySelector('#slot1 .lab'))
  await waitLayout(page, '#slot1', 'fullscreen', 'native')
  await page.locator('#slot1 .lab').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === null)
  await waitLayout(page, '#slot1', 'inline')
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await q1.inputValue(), '拒绝降级前的问题')
  assert.equal(await page.evaluate(() => document.querySelector('#slot1 .lab').contains(document.activeElement)), true)

  // 其他实例持有的原生全屏不能被本实例点击退出
  await page.locator('#slot1 .lab').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === document.querySelector('#slot1 .lab'))
  await waitLayout(page, '#slot1', 'fullscreen', 'native')
  await domClick(page, '#slot2', FULLSCREEN)
  await waitLayout(page, '#slot2', 'fullscreen', 'fallback')
  assert.equal(await page.evaluate(() => document.fullscreenElement === document.querySelector('#slot1 .lab')), true, '不应退出另一实例的原生全屏')
  assert.match(await page.locator('#slot2 .layout-notice').textContent(), /其他功能正在全屏|未退出/)
  assert.equal(await page.evaluate(() => window.__f2 === document.querySelector('#slot2 iframe')), true)
  await shot(page, 'other-instance-foreign', width)
  await page.evaluate(() => document.exitFullscreen())
  await page.waitForFunction(() => document.fullscreenElement === null)
  await waitLayout(page, '#slot1', 'inline')
  await waitLayout(page, '#slot2', 'fullscreen', 'fallback')
  await page.locator('#slot2 .lab .layout-controls button').first().focus()
  await page.keyboard.press('Escape')
  await waitLayout(page, '#slot2', 'inline')

  // 真实外部功能全屏：不退出外部全屏，退出外部后仍可返回
  await page.locator('#foreign-full').click()
  await page.waitForFunction(() => document.fullscreenElement === document.getElementById('foreign'))
  await domClick(page, '#slot1', FULLSCREEN)
  await waitLayout(page, '#slot1', 'fullscreen', 'fallback')
  assert.equal(await page.evaluate(() => document.fullscreenElement === document.getElementById('foreign')), true, '不能退出其他功能的全屏')
  assert.match(await page.locator('#slot1 .layout-notice').textContent(), /其他功能正在全屏|未退出/)
  await page.evaluate(() => document.exitFullscreen())
  await page.waitForFunction(() => document.fullscreenElement === null)
  await page.locator('#slot1 .lab .layout-controls button').first().focus()
  await page.keyboard.press('Escape')
  await waitLayout(page, '#slot1', 'inline')

  // 卸载其他实例不退出外部全屏
  await page.locator('#foreign-full').click()
  await page.waitForFunction(() => document.fullscreenElement === document.getElementById('foreign'))
  await page.evaluate(() => window.__fixture.setVisible('2', false))
  await page.locator('#slot2 .lab').waitFor({ state: 'detached' })
  assert.equal(await page.evaluate(() => document.fullscreenElement === document.getElementById('foreign')), true, '卸载其他实例不应退出外部全屏')
  await page.evaluate(() => document.exitFullscreen())
  await page.waitForFunction(() => document.fullscreenElement === null)
  assert.equal(await page.locator('#slot1 iframe').count(), 1)

  // 自己持有原生全屏时卸载：只退出自己的全屏，不留全局副作用
  await page.locator('#slot1 .lab').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === document.querySelector('#slot1 .lab'))
  await waitLayout(page, '#slot1', 'fullscreen', 'native')
  await page.evaluate(() => window.__fixture.setVisible('1', false))
  await page.locator('#slot1 .lab').waitFor({ state: 'detached' })
  await page.waitForFunction(() => document.fullscreenElement === null)
  assert.equal(await page.evaluate(() => !!document.querySelector('#slot1 iframe')), false)
  assert.equal(api.putCount('a'), 0)
  assert.equal(api.putCount('b'), 0)
  assert.deepEqual(api.unexpected, [])
  await shot(page, 'unmounted', width)
}

async function disabledScenario(page, width) {
  const api = await openDualLabs(page)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  await page.evaluate(() => window.__fixture.setDisabled('1', true))
  await page.waitForTimeout(80)
  const favButton = page.locator('#slot1 article').getByRole('button', { name: '收藏', exact: true })
  assert.equal(await favButton.isDisabled(), true, '禁用时收藏按钮应禁用')

  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '2')
  await page.waitForTimeout(650)
  assert.equal(api.putCount('a'), 0, '禁用时 iframe 操作不得写入')
  assert.equal(await s1.frame.locator('#ack').textContent(), '')
  await page.evaluate(() => {
    const button = [...document.querySelectorAll('#slot1 .vc-actions button')]
      .find(item => item.textContent.trim() === '收藏')
    if (button) button.click()
  })
  await page.waitForTimeout(120)
  assert.equal(api.favoriteCount('a'), 0, '禁用时列表收藏也不得写入')
  await shot(page, 'disabled', width)

  await page.evaluate(() => window.__fixture.setDisabled('1', false))
  await waitFor(() => api.putCount('a') === 1)
  assert.deepEqual(api.stateRequests('a')[0].body, {
    schema: 's', revision: 1, last_seq: 1, snapshot: { n: 2 },
  })
  await waitFrameText(s1.frame, '#ack', 'saved:r2')

  await page.evaluate(() => window.__fixture.setDisabled('1', true))
  await page.waitForTimeout(80)
  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '3')
  await page.evaluate(() => window.__fixture.setVisible('1', false))
  await page.locator('#slot1 .lab').waitFor({ state: 'detached' })
  await page.waitForTimeout(650)
  assert.equal(api.putCount('a'), 1, '禁用期间卸载不得写入')
  assert.deepEqual(api.unexpected, [])
}

async function accountScenario(page, width) {
  const api = await openDualLabs(page)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  await suppressDebounce(page)
  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '2')
  await page.locator('#slot1 .lab').getByRole('button', { name: FULLSCREEN, exact: true }).click()
  await page.waitForFunction(() => document.fullscreenElement === document.querySelector('#slot1 .lab'))
  await waitLayout(page, '#slot1', 'fullscreen', 'native')
  await page.evaluate(token => {
    localStorage.setItem('token', token)
    window.dispatchEvent(new StorageEvent('storage', { key: 'token', newValue: token }))
  }, TOKEN_2)
  await page.locator('#slot1 .lab iframe').waitFor({ state: 'detached' })
  await waitFor(async () => (await page.locator('#slot1 article').count()) === 0)
  await waitLayout(page, '#slot1', 'inline')
  await page.waitForFunction(() => document.fullscreenElement === null)
  assert.equal(await page.locator('#slot1 .lab').evaluate(el => el.classList.contains('fullscreen-fallback')), false)
  const before = api.requests.length
  await page.locator('#slot1 .lab').getByRole('button', { name: LABEL, exact: true }).click()
  await page.waitForTimeout(150)
  assert.equal(await page.locator('#slot1 .vc-title').count(), 0, '切号后不能展开旧账号列表')
  assert.equal(api.requests.length, before)
  await page.waitForTimeout(650)
  assert.equal(api.putCount('a'), 0, '切号后不得写入旧账号状态')
  assert.equal(api.putCount('b'), 0)
  assert.deepEqual(api.unexpected, [])
  await shot(page, 'account', width)
}

async function sameTabAccountScenario(page) {
  const api = await openDualLabs(page)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  await suppressDebounce(page)
  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '2')
  await page.evaluate(token => {
    localStorage.setItem('token', token)
    window.dispatchEvent(new Event('focus'))
  }, TOKEN_2)
  await page.locator('#slot1 .lab iframe').waitFor({ state: 'detached' })
  await waitLayout(page, '#slot1', 'inline')
  await page.waitForTimeout(650)
  assert.equal(api.putCount('a'), 0, '同标签页账号失效后不得写入')
  assert.deepEqual(api.unexpected, [])
}

async function narrowScenario(page, width) {
  const api = await openDualLabs(page, false)
  const s1 = await expandLab(page, '#slot1', /countA · v1/)
  await suppressDebounce(page)
  await s1.frame.evaluate(() => { window.__marker = 'A1' })
  await page.evaluate(() => { window.__f1 = document.querySelector('#slot1 iframe') })
  const layoutButton = page.locator('#slot1 .lab .layout-controls button').first()

  // 键盘进入/退出分栏，焦点保持在同一控件
  await layoutButton.focus()
  await page.keyboard.press('Enter')
  await waitLayout(page, '#slot1', 'split')
  assert.equal((await layoutButton.textContent()).trim(), INLINE)
  assert.equal(await page.evaluate(() => document.activeElement === document.querySelector('#slot1 .lab .layout-controls button')), true)
  assert.equal(await page.locator('.lab.split').count(), 1)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  assert.equal(await s1.frame.evaluate(() => window.__marker), 'A1')
  await page.keyboard.press('Escape')
  await waitLayout(page, '#slot1', 'inline')
  assert.equal((await layoutButton.textContent()).trim(), SPLIT)
  assert.equal(await page.evaluate(() => document.activeElement === document.querySelector('#slot1 .lab .layout-controls button')), true)
  assert.equal(await page.locator('.lab.split').count(), 0)

  // 滚动分栏内容后粘性布局条仍可点击返回
  await layoutButton.click()
  await waitLayout(page, '#slot1', 'split')
  const scrolled = await page.locator('#slot1 .lab.split').evaluate(el => {
    const max = el.scrollHeight - el.clientHeight
    el.scrollTop = Math.min(200, Math.max(0, max))
    return { top: el.scrollTop, max }
  })
  assert.ok(scrolled.max > 0, `${width} 分栏内容应可滚动`)
  assert.ok(scrolled.top > 0)
  await assertStickyReturn(page, '#slot1', `${width} 分栏滚动后`, 850)
  await assertNoOverflow(page, `${width} 粘性返回`)
  await shot(page, 'split-sticky', width)
  if (width === 390) {
    const box = await page.locator('#slot1 .lab.split .layout-controls button').first().boundingBox()
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
  } else {
    await page.locator('#slot1 .lab.split .layout-controls button').first().click()
  }
  await waitLayout(page, '#slot1', 'inline')
  assert.equal(await page.locator('.lab.split').count(), 0)
  assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)

  // 操作 iframe 内控件（验证窄屏无遮挡、可点击）
  await s1.frame.locator('#counter').click()
  await waitFrameText(s1.frame, '#counter', '2')

  if (width === 390) {
    // 软键盘压缩视口后仍可返回
    await page.locator('#slot1 .lab .layout-controls button').first().click()
    await waitLayout(page, '#slot1', 'split')
    await page.setViewportSize({ width: 390, height: 420 })
    await page.waitForTimeout(120)
    assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
    await page.locator('#slot1 .lab.split').evaluate(el => { el.scrollTop = el.scrollHeight })
    await assertStickyReturn(page, '#slot1', '390 键盘压缩', 420)
    const box = await page.locator('#slot1 .lab.split .layout-controls button').first().boundingBox()
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
    await waitLayout(page, '#slot1', 'inline')
    assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
    assert.equal(await s1.frame.locator('#counter').textContent(), '2')
    await shot(page, 'narrow-keyboard', width)
    await page.setViewportSize({ width: 390, height: 850 })
    await page.waitForTimeout(120)

    // 窄屏旋转保持分栏与状态，返回按钮仍可点击
    await page.locator('#slot1 .lab .layout-controls button').first().click()
    await waitLayout(page, '#slot1', 'split')
    await page.setViewportSize({ width: 844, height: 390 })
    await page.waitForTimeout(150)
    assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
    assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
    assert.equal(await s1.frame.locator('#counter').textContent(), '2')
    await assertNoOverflow(page, '390 旋转横屏')
    await assertStickyReturn(page, '#slot1', '390 旋转横屏', 390)
    await shot(page, 'rotated', 390)
    await page.setViewportSize({ width: 390, height: 700 })
    await page.waitForTimeout(150)
    assert.equal(await page.locator('#slot1 .lab.split').count(), 1)
    assert.equal(await s1.frame.locator('#counter').textContent(), '2')
    await assertNoOverflow(page, '390 旋转回竖屏')
    await page.locator('#slot1 .lab.split .layout-controls button').first().focus()
    await page.keyboard.press('Escape')
    await waitLayout(page, '#slot1', 'inline')
    assert.equal(await page.locator('.lab.split').count(), 0)
    assert.equal(await page.evaluate(() => window.__f1 === document.querySelector('#slot1 iframe')), true)
  }
  assert.deepEqual(api.unexpected, [])
}

const cacheDirPath = mkdtempSync(join(tmpdir(), 'gui-w07c-vite-'))
cacheDir = cacheDirPath
const port = await freePort()
server = await createServer({
  root,
  configFile: false,
  cacheDir,
  resolve: { alias: { '@': resolve(root, 'src') } },
  server: { host: '127.0.0.1', port, strictPort: true },
  plugins: [vue(), {
    name: 'dual-fixture',
    configureServer(s) {
      s.middlewares.use(async (req, res, next) => {
        const path = (req.url || '').split('?')[0]
        if (path !== '/dual') return next()
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(await s.transformIndexHtml(path, DUAL_FIXTURE))
      })
    },
  }],
})
await server.listen()
origin = server.resolvedUrls.local[0].replace(/\/$/, '')
assert.ok(origin === `http://127.0.0.1:${port}`, '只使用本机随机端口')

let browser
try {
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })
  for (const width of [390, 768, 1366]) {
    const context = await browser.newContext({ viewport: { width, height: 850 }, hasTouch: width === 390 })
    const pageErrors = []
    const blockedExternal = []
    await context.route(/^https?:\/\/(?!127\.0\.0\.1:)/, route => {
      blockedExternal.push(new URL(route.request().url()).host)
      return route.abort()
    })
    const freshPage = async () => {
      const page = await context.newPage()
      page.setDefaultTimeout(10000)
      page.on('pageerror', error => pageErrors.push(error.message))
      return page
    }
    const scenarios = [
      ['双实例布局与状态保留', dualLayoutScenario],
      ['拒绝降级与外部全屏', fallbackForeignScenario],
      ['禁用不写入', disabledScenario],
      ['切账号隔离与全屏退出', accountScenario],
      ['同标签页账号失效', sameTabAccountScenario],
      ['键盘触控与旋转', narrowScenario],
    ]
    for (const [name, runner] of scenarios) {
      const page = await freshPage()
      try {
        await runner(page, width)
      } catch (error) {
        console.error(`${width} 场景失败: ${name}`)
        throw error
      } finally {
        await page.close()
      }
    }
    assert.deepEqual(pageErrors, [], `${width} 页面异常`)
    console.log(width, '通过', '已阻断外部请求', blockedExternal.length)
    await context.close()
  }
  console.log('截图目录', tmpdir())
  console.log('截图文件', screenshots.join(' | '))
} finally {
  await browser?.close()
  await server?.close()
  rmSync(cacheDir, { recursive: true, force: true })
}
