import { createServer } from 'vite'
import { chromium } from 'playwright'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { mkdtempSync, rmSync } from 'node:fs'
import assert from 'node:assert/strict'

// 只挂载真实入口组件，外围业务接口全部由本脚本内存模拟，不读取真实账号或模型制品。
const cacheDir = mkdtempSync(resolve(tmpdir(), 'visual-entry-vite-'))
const screenshots = []
let server
let browser

function fixtureHtml(kind) {
  const styles = `import '/src/styles/aly.scss'
    import '/src/assets/index.css'
    import 'element-plus/dist/index.css'`
  const mount = {
    records: `${styles}
      import {createApp,h} from 'vue'
      import {createRouter,createMemoryHistory} from 'vue-router'
      import Panel from '/src/components/practice/RecordsPanel.vue'
      const router=createRouter({history:createMemoryHistory(),routes:[{path:'/:pathMatch(.*)*',component:{render:()=>null}}]})
      const app=createApp({render:()=>h(Panel)})
      app.use(router)
      app.mount('#app')`,
    diagnosis: `${styles}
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
    materials: `${styles}
      import {createApp} from 'vue'
      import Panel from '/src/components/knowledge/MaterialsPanel.vue'
      createApp(Panel).mount('#app')`,
  }[kind]
  return `<!doctype html><html><head><meta charset="utf-8"><title>entry-${kind}</title></head>
    <body><div id="app"></div>
    <script>localStorage.token='x.eyJzdWIiOiIxIn0.x'</script>
    <script type="module">${mount}</script></body></html>`
}

function fixturePlugin() {
  return {
    name: 'visual-entry-fixtures',
    configureServer(instance) {
      instance.middlewares.use('/favicon.ico', (_req, res) => {
        res.statusCode = 204
        res.end()
      })
      for (const kind of ['records', 'diagnosis', 'materials']) {
        instance.middlewares.use(`/fixture/${kind}`, async (_req, res) => {
          res.setHeader('Content-Type', 'text/html; charset=utf-8')
          res.end(await instance.transformIndexHtml(`/fixture/${kind}`, fixtureHtml(kind)))
        })
      }
    },
  }
}

function baseDetail() {
  return {
    app_id: 'app-1', version: 1, head_version: 1, parent: null,
    source: { kind: 'wrong', id: '0' }, title: '入口实验', instruction: '根据当前来源生成',
    favorite: false, verification: { tested: [], checks: [] }, created: 1, state: null,
    artifact: {
      runtime_version: '2', state_schema: 'entry.v1',
      html: '<p id="ready">实验已就绪</p>',
    },
  }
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
      return route.fulfill({ json: { total: state.materials.length, items: state.materials } })
    }
    if (api.startsWith('materials/')) {
      const detail = state.details[Number(api.split('/')[1])]
      return detail
        ? route.fulfill({ json: detail })
        : route.fulfill({ status: 404, json: { detail: '资料不存在或无权访问' } })
    }
    if (api === 'visual-apps/preferences') return route.fulfill({ json: state.preferences })
    if (api === 'visual-apps/jobs' && method === 'POST') {
      const body = request.postDataJSON()
      state.jobs.push(body)
      state.detail.source = body.source
      return route.fulfill({ status: 202, json: { job_id: `job-${state.jobs.length}` } })
    }
    if (api.startsWith('visual-apps/jobs/')) {
      return route.fulfill({ json: {
        job_id: api.split('/')[2], status: 'ready', cursor: 1, sequence: 1, code: null,
        clarification: null, slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-1', version: 1 }],
      } })
    }
    if (api === 'visual-apps') return route.fulfill({ json: { items: [], cursor: null } })
    if (api === 'visual-apps/app-1/versions') {
      return route.fulfill({ json: { items: [state.detail], cursor: null } })
    }
    if (api === 'visual-apps/app-1/versions/1') return route.fulfill({ json: state.detail })
    if (api.startsWith('visual-apps/app-1')) return route.fulfill({ json: state.detail })
    return route.fulfill({ status: 404, json: { detail: '未模拟' } })
  })
}

async function openPage(context, origin, kind, beforeGoto) {
  const page = await context.newPage()
  page.setDefaultTimeout(8000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => {
    // 外部请求由本脚本统一 abort；浏览器扩展注入脚本的失败不属于产品错误。
    if (message.type() === 'error' && !message.text().includes('net::ERR_FAILED')) {
      errors.push(message.text().slice(0, 200))
    }
  })
  const pending = beforeGoto?.(page)
  await page.goto(`${origin}/fixture/${kind}`)
  return { page, errors, pending }
}

function noOverflow(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
}

function jobResponse(page) {
  return page.waitForResponse(response => response.request().method() === 'POST'
    && response.url().endsWith('/api/visual-apps/jobs'))
}

async function recordsCase(context, origin, width) {
  const state = {
    preferences: { trigger: 'smart', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    courses: [{ course_id: 1, course_name: '数据结构', created_at: '2026-01-01', updated_at: '2026-01-01' }],
    records: [101, 102, 103, 104, 105].map(id => ({
      do_id: id, question_id: 1, question_description: `栈的次序 ${id}`,
      do_stu_answer: 'B', do_isTrue: false, do_score: 2, created_at: '2026-01-01T00:00:00',
    })).concat([
      {
        do_id: 106, question_id: 1, question_description: '未作答记录',
        do_stu_answer: '   ', do_isTrue: false, do_score: 0, created_at: '2026-01-01T00:00:00',
      },
      // 旧版列表夹具只带 do_id；保留入口并由后端复核，避免误伤既有 E2E。
      { do_id: 107, question_id: 1, question_description: '旧夹具记录', created_at: '2026-01-01T00:00:00' },
    ]),
    jobs: [], detail: baseDetail(),
  }
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, 'records')
  try {
    await page.waitForSelector('.record-item')
    assert.equal(await page.locator('.record-item').count(), 7)
    assert.equal(await page.locator('.lab').count(), 6)
    assert.equal(await page.locator('.record-item').filter({ hasText: '旧夹具记录' })
      .locator('.lab').count(), 1)
    assert(await page.getByText('这条记录没有实际作答，无法生成对照纠错实验').isVisible())
    assert.equal(await page.getByText('你的作答：B').count(), 5)

    const last = page.locator('.record-item').filter({ hasText: '栈的次序 105' })
    await last.scrollIntoViewIfNeeded()
    const lab = last.locator('.lab')
    const toggle = lab.getByRole('button', { name: '对照纠错' })
    const box = await toggle.boundingBox()
    await toggle.focus()
    await page.keyboard.press('Enter')
    await lab.getByText('新建实验').waitFor()
    assert(box)
    assert(await page.evaluate(({ x, y }) => !!document.elementFromPoint(x, y)?.closest('.lab'),
      { x: box.x + box.width / 2, y: box.y + box.height / 2 }))

    await Promise.all([jobResponse(page), lab.getByText('新建实验').click()])
    await page.waitForTimeout(400)
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'wrong', id: '105' })
    assert.equal(state.jobs[0].mode, 'explicit')
    await lab.locator('iframe').waitFor()
    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-entry-records-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('records', width, 'source', state.jobs[0].source, 'jobs', state.jobs.length)
  } finally {
    await page.close()
  }
}

async function diagnosisCase(context, origin, width) {
  const state = {
    preferences: { trigger: 'smart', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    jobs: [], detail: baseDetail(),
  }
  await mockApi(context, state)
  const { page, errors, pending } = await openPage(context, origin, 'diagnosis', jobResponse)
  try {
    await page.waitForSelector('.lab')
    await pending
    await page.waitForTimeout(700)
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'diagnosis', id: 'diag-evidence' })
    assert.equal(state.jobs[0].mode, 'auto')
    assert.equal(state.jobs[0].request_id, 'auto:diagnosis:diag-evidence')
    assert.equal(await page.locator('.lab').count(), 1)
    assert(await page.getByText('这次诊断没有可用于生成实验的有效证据，不会自动发起实验。').isVisible())
    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-entry-diagnosis-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('diagnosis', width, 'source', state.jobs[0].source, 'jobs', state.jobs.length)
  } finally {
    await page.close()
  }
}

async function diagnosisExplicitCase(context, origin) {
  const state = {
    preferences: { trigger: 'explicit', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    jobs: [], detail: baseDetail(),
  }
  await mockApi(context, state)
  const { page } = await openPage(context, origin, 'diagnosis')
  try {
    await page.waitForSelector('.lab')
    await page.waitForTimeout(900)
    assert.equal(state.jobs.length, 0)
    console.log('diagnosis explicit preference', 'jobs', 0)
  } finally {
    await page.close()
  }
}

async function materialsCase(context, origin, width) {
  const state = {
    preferences: { trigger: 'smart', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    materials: [
      { id: 47, kg_graph_id: 1, filename: '栈讲义.md', has_content: true, created_at: '2026-01-01T00:00:00' },
      { id: 49, kg_graph_id: 1, filename: '队列讲义.md', has_content: true, created_at: '2026-01-01T00:00:00' },
      { id: 48, kg_graph_id: 1, filename: '扫描件.pdf', has_content: false, created_at: '2026-01-01T00:00:00' },
    ],
    details: {
      47: { id: 47, filename: '栈讲义.md', has_content: true, content: '# 栈\n先进后出，后进先出。' },
      49: { id: 49, filename: '队列讲义.md', has_content: true, content: '# 队列\n先进先出，后进后出。' },
    },
    jobs: [], detail: baseDetail(),
  }
  await mockApi(context, state)
  const { page, errors } = await openPage(context, origin, 'materials')
  try {
    await page.waitForSelector('.preview-row')
    await page.locator('.preview-row').filter({ hasText: '栈讲义.md' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').waitFor()
    assert(await page.evaluate(() => document.querySelector('.lab')?.previousElementSibling
      ?.classList.contains('md-card') ?? false))

    const lab = page.locator('.lab')
    await lab.getByRole('button', { name: '资料实验' }).click()

    await page.evaluate(() => {
      const title = [...document.querySelectorAll('.aly-section-title')]
        .find(node => node.textContent?.includes('原版预览'))
      const range = document.createRange()
      range.selectNodeContents(title)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    })
    await lab.getByRole('button', { name: '引用所选原文' }).click()
    await lab.getByText('请仅在当前资料原文中选择文字。').waitFor()
    assert.equal(state.jobs.length, 0)

    await page.evaluate(() => {
      const card = document.querySelector('.md-card')
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT)
      let node = walker.nextNode()
      while (node && !node.textContent.includes('先进后出')) node = walker.nextNode()
      const start = node.textContent.indexOf('先进后出')
      const range = document.createRange()
      range.setStart(node, start)
      range.setEnd(node, start + 4)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    })
    await lab.getByRole('button', { name: '引用所选原文' }).click()
    await lab.getByRole('button', { name: /先进后出/ }).waitFor()

    await Promise.all([jobResponse(page), lab.getByText('新建实验').click()])
    assert.equal(state.jobs.length, 1)
    assert.deepEqual(state.jobs[0].source, { kind: 'material', id: '47' })
    assert.equal(state.jobs[0].mode, 'manual')
    assert.equal(state.jobs[0].selection, '先进后出')
    await lab.locator('iframe').waitFor()

    await page.getByRole('button', { name: '收起预览' }).click()
    assert.equal(await page.locator('.lab').count(), 0)
    await page.locator('.preview-row').filter({ hasText: '队列讲义.md' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.locator('.md-card').waitFor()
    await page.evaluate(() => {
      const card = document.querySelector('.md-card')
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT)
      let node = walker.nextNode()
      while (node && !node.textContent.includes('先进先出')) node = walker.nextNode()
      const start = node.textContent.indexOf('先进先出')
      const range = document.createRange()
      range.setStart(node, start)
      range.setEnd(node, start + 4)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    })
    const nextLab = page.locator('.lab')
    await nextLab.getByRole('button', { name: '资料实验' }).click()
    await nextLab.getByRole('button', { name: '引用所选原文' }).click()
    await Promise.all([jobResponse(page), nextLab.getByText('新建实验').click()])
    await page.waitForTimeout(400)
    assert.equal(state.jobs.length, 2)
    assert.deepEqual(state.jobs[1].source, { kind: 'material', id: '49' })
    assert.equal(state.jobs[1].selection, '先进先出')
    assert.equal(await page.locator('.lab').count(), 1)

    await page.getByRole('button', { name: '收起预览' }).click()
    await page.locator('.preview-row').filter({ hasText: '扫描件.pdf' })
      .getByRole('button', { name: '查看原文' }).click()
    await page.getByText(/暂不支持在线预览原版/).waitFor()
    assert.equal(await page.locator('.lab').count(), 0)
    assert.equal(state.jobs.length, 2)
    assert(await noOverflow(page))
    assert.deepEqual(errors, [])
    const path = resolve(tmpdir(), `visual-entry-materials-${width}.png`)
    await page.screenshot({ path, fullPage: true })
    screenshots.push(path)
    console.log('materials', width, 'sources', state.jobs.map(job => job.source))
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
  for (const width of [390, 768, 1366]) {
    const context = await browser.newContext({ viewport: { width, height: 780 } })
    try {
      await recordsCase(context, origin, width)
      await diagnosisCase(context, origin, width)
      await materialsCase(context, origin, width)
      if (width === 1366) await diagnosisExplicitCase(context, origin)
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
