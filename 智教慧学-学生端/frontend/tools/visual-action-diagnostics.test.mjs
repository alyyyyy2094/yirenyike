import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import {
  DIAGNOSTIC_SCHEMA, FEEDBACK_SCHEMA,
  BROWSER_ERROR_CODES, BROWSER_STAGES, BROWSER_ACTIONS,
  classifyBrowserFailure, summarizeBrowserDiagnostics, projectRepairFeedback,
} from './visual-action-diagnostics.mjs'

const SENTINEL = '敏感原文哨兵-不得输出'
const DIAGNOSTIC_KEYS = [
  'action', 'code', 'control_index', 'first_divergence', 'retryable',
  'schema', 'snapshot_consistent', 'stage', 'step_index',
]

function assertDiagnosticShape(diagnostic) {
  assert.deepEqual(Object.keys(diagnostic).sort(), DIAGNOSTIC_KEYS)
  assert.equal(diagnostic.schema, DIAGNOSTIC_SCHEMA)
  assert.ok(BROWSER_ERROR_CODES.includes(diagnostic.code))
  assert.ok(BROWSER_STAGES.includes(diagnostic.stage))
  assert.ok(diagnostic.action === null || BROWSER_ACTIONS.includes(diagnostic.action))
  assert.equal(typeof diagnostic.first_divergence, 'boolean')
  assert.equal(typeof diagnostic.retryable, 'boolean')
  assert.ok(diagnostic.snapshot_consistent === null || typeof diagnostic.snapshot_consistent === 'boolean')
  assert.ok(diagnostic.step_index === null || Number.isInteger(diagnostic.step_index))
  assert.ok(diagnostic.control_index === null || Number.isInteger(diagnostic.control_index))
}

test('固定错误码按可用证据保守分类', () => {
  const cases = [
    [{ control: { present: false } }, 'control_missing', 'action'],
    [{ raw_error: { name: 'Error', message: 'strict mode violation: resolved to 2 elements' } }, 'control_duplicate', 'action'],
    [{ control: { present: true, disabled: true } }, 'control_disabled', 'action'],
    [{ control: { present: true, obscured: true, blocked: true } }, 'control_obscured', 'action'],
    [{ raw_error: { name: 'Error', message: 'Element is not attached to the DOM' } }, 'node_detached', 'action'],
    [{ action: 'fill', control: { present: true } }, 'fill_failed', 'action'],
    [{ action: 'select', raw_error: { message: 'did not find some options' } }, 'option_missing', 'action'],
    [{ action: 'click', raw_error: { name: 'TimeoutError', message: 'locator.click: Timeout 2000ms exceeded.' } }, 'action_timeout', 'action'],
    [{ raw_error: { name: 'TypeError', message: 'x is undefined' } }, 'script_error', 'action'],
    [{ state_missing: true }, 'state_missing', 'compare'],
    [{ code: 'observe_timeout' }, 'observe_timeout', 'compare'],
    [{ restore_failed: true }, 'restore_failed', 'restore'],
    [{ layout: { overflow: true, obscured: [], clipped: [] } }, 'layout_overflow', 'layout'],
    [{ layout: { overflow: false, obscured: ['b'], clipped: [] } }, 'layout_obscured', 'layout'],
    [{ layout: { overflow: true, obscured: [], clipped: ['clip'] } }, 'clipped', 'layout'],
    [{ interaction: { visibleChange: true, mutation: false } }, 'no_visible_change', 'compare'],
    [{}, 'unknown_error', 'review'],
    ['非法输入', 'unknown_error', 'review'],
  ]
  for (const [input, code, stage] of cases) {
    const diagnostic = classifyBrowserFailure(input)
    assertDiagnosticShape(diagnostic)
    assert.equal(diagnostic.code, code)
    assert.equal(diagnostic.stage, stage)
  }
})

test('重点映射：控件不可用细分、未达终态与操作未完成', () => {
  assert.equal(classifyBrowserFailure({ control: { present: true, inert: true } }).code, 'control_disabled')
  assert.equal(classifyBrowserFailure({ control: { present: true, visible: false } }).code, 'control_disabled')
  assert.equal(classifyBrowserFailure({ action: 'advance', done: false }).code, 'action_timeout')
  assert.equal(classifyBrowserFailure({ action: 'fill', raw_error: { name: 'TimeoutError', message: 'element is not stable' } }).code, 'action_timeout')
  assert.equal(classifyBrowserFailure({ action: 'click', raw_error: { message: 'element is not enabled' } }).code, 'control_disabled')
  assert.equal(classifyBrowserFailure({ action: 'click', raw_error: { message: 'intercepts pointer events' } }).code, 'control_obscured')
  assert.equal(classifyBrowserFailure({ action: 'click', raw_error: { message: 'waiting for locator("#x")' } }).code, 'control_missing')
  assert.equal(classifyBrowserFailure({ selector_invalid: true }).code, 'control_missing')
})

test('首个分歧、阶段与可重试保持固定字段语义', () => {
  const explicit = classifyBrowserFailure({ code: 'control_missing', first_divergence: false, step_index: 3 })
  assert.equal(explicit.first_divergence, false)
  assert.equal(explicit.step_index, 3)
  const derived = classifyBrowserFailure({ code: 'control_obscured', step_index: 2, divergence_index: 2 })
  assert.equal(derived.first_divergence, true)
  assert.equal(classifyBrowserFailure({ code: 'control_obscured', step_index: 4, divergence_index: 2 }).first_divergence, false)
  assert.equal(classifyBrowserFailure({ code: 'control_missing' }).first_divergence, true)
  assert.equal(classifyBrowserFailure({ code: 'state_missing' }).snapshot_consistent, false)
  assert.equal(classifyBrowserFailure({ code: 'unknown_error' }).retryable, false)
  assert.equal(classifyBrowserFailure({ code: 'script_error' }).retryable, false)
  assert.equal(classifyBrowserFailure({ code: 'control_missing', stage: '非法阶段' }).stage, 'action')
  assert.equal(classifyBrowserFailure({ code: 'control_missing', 'action': 'drop' }).action, null)
  assert.equal(classifyBrowserFailure({ code: 'control_missing', step_index: SENTINEL }).step_index, null)
})

test('诊断不携带原文、值、选择器或堆栈', () => {
  const inputs = [
    { raw_error: { name: 'Error', message: `${SENTINEL} waiting for locator("#secret")` }, action: 'click' },
    { control: { present: false, label: SENTINEL, selector: '#secret' } },
    { layout: { overflow: true, obscured: [SENTINEL], clipped: [SENTINEL] } },
    { state_missing: true, snapshot: { values: SENTINEL } },
    { interaction: { visibleChange: true, mutation: false, text: SENTINEL } },
  ]
  for (const input of inputs) {
    const rendered = JSON.stringify(classifyBrowserFailure(input))
    assert.ok(!rendered.includes(SENTINEL), rendered)
    assert.ok(!rendered.includes('#secret'), rendered)
  }
  const raw = new TypeError(`${SENTINEL} 堆栈`)
  raw.stack = `${SENTINEL}\n at secret (#secret)`
  assert.ok(!JSON.stringify(classifyBrowserFailure({ raw_error: raw })).includes(SENTINEL))
})

test('诊断汇总固定排序、去重并封顶 16 条', () => {
  const rows = []
  for (const width of [960, 360, 390, 768]) {
    for (let index = 0; index < 8; index += 1) {
      rows.push({
        width,
        diagnostics: [
          classifyBrowserFailure({ code: 'control_obscured', step_index: index, text: SENTINEL }),
          classifyBrowserFailure({ code: 'control_missing', step_index: index }),
          { schema: DIAGNOSTIC_SCHEMA, code: 'not_a_code', stage: 'action', first_divergence: true, retryable: true },
          { schema: DIAGNOSTIC_SCHEMA, code: 'control_missing', stage: 'action', first_divergence: true, retryable: true, note: SENTINEL },
        ],
      })
    }
  }
  rows.push({ width: 960, diagnostic: classifyBrowserFailure({ code: 'layout_overflow' }) })
  const summarized = summarizeBrowserDiagnostics(rows)
  assert.equal(summarized.length, 16)
  const rendered = JSON.stringify(summarized)
  assert.ok(!rendered.includes(SENTINEL), rendered)
  for (const item of summarized) {
    assert.deepEqual(Object.keys(item).sort(), [
      'action', 'code', 'control_index', 'first_divergence', 'retryable',
      'snapshot_consistent', 'stage', 'step_index', 'width',
    ])
  }
  const order = summarized.map(item => [item.width, item.step_index, item.control_index, item.code])
  const sorted = [...order].sort((left, right) => {
    for (let i = 0; i < 3; i += 1) {
      const a = left[i] ?? -1, b = right[i] ?? -1
      if (a !== b) return a - b
    }
    return left[3] < right[3] ? -1 : left[3] > right[3] ? 1 : 0
  })
  assert.deepEqual(order, sorted)
  assert.equal(summarizeBrowserDiagnostics('非法输入').length, 0)
})

test('修复反馈只复制固定键并判定停止原因', () => {
  const diagnostic = classifyBrowserFailure({ code: 'control_obscured', step_index: 2 })
  const healthy = projectRepairFeedback([], diagnostic, { calls: 8, tokens: 900, repairs: 2 })
  assert.equal(healthy.schema, FEEDBACK_SCHEMA)
  assert.equal(healthy.previous_fingerprint_changed, null)
  assert.deepEqual(healthy.remaining, { calls: 8, tokens: 900, repairs: 2 })
  assert.equal(healthy.stop, false)
  assert.equal(healthy.reason_code, 'continue')

  const unchanged = projectRepairFeedback(
    [{ fingerprint_changed: false, diagnostic_code: 'control_obscured' }], diagnostic, { calls: 8, tokens: 900, repairs: 2 })
  assert.equal(unchanged.stop, true)
  assert.equal(unchanged.reason_code, 'fingerprint_unchanged')

  const ineffective = projectRepairFeedback(
    [{ fingerprint_changed: true, patch_effect: 'none', diagnostic_code: 'control_missing' }], diagnostic, { calls: 8, tokens: 900, repairs: 2 })
  assert.equal(ineffective.reason_code, 'no_effective_change')

  const repeated = projectRepairFeedback(
    [{ fingerprint_changed: true, diagnostic_code: 'control_obscured', first_divergence: true }], diagnostic, { calls: 8, tokens: 900, repairs: 2 })
  assert.equal(repeated.stop, true)
  assert.equal(repeated.reason_code, 'repeated_diagnostic')

  const budget = projectRepairFeedback([], diagnostic, { calls: 0, tokens: 900, repairs: 2 })
  assert.equal(budget.reason_code, 'budget_exhausted')
  assert.equal(projectRepairFeedback([], classifyBrowserFailure({}), { calls: 1, tokens: 1, repairs: 1 }).reason_code, 'unknown_evidence')
  const repairs = projectRepairFeedback([
    { fingerprint_changed: true, patch_effect: 'repair', diagnostic_code: 'control_missing' },
    { fingerprint_changed: true, patch_effect: 'repair', diagnostic_code: 'layout_overflow' },
  ], diagnostic, { calls: 5, tokens: 500, repairs: 2 })
  assert.equal(repairs.reason_code, 'repair_limit')

  const sentinelAttempts = [{ fingerprint_changed: true, diagnostic_code: 'control_obscured', note: SENTINEL, text: SENTINEL }]
  const safe = projectRepairFeedback(sentinelAttempts, diagnostic, { calls: 'x', tokens: null, repairs: 1, secret: SENTINEL })
  assert.ok(!JSON.stringify(safe).includes(SENTINEL))
  assert.deepEqual(safe.remaining, { calls: null, tokens: null, repairs: 1 })
})

test('修复反馈不修改输入', () => {
  const attempts = [{ fingerprint_changed: true, diagnostic_code: 'control_missing', first_divergence: true }]
  const diagnostic = classifyBrowserFailure({ code: 'control_missing' })
  const remaining = { calls: 3, tokens: 30, repairs: 1 }
  const snapshot = JSON.stringify([attempts, diagnostic, remaining])
  projectRepairFeedback(attempts, diagnostic, remaining)
  assert.equal(JSON.stringify([attempts, diagnostic, remaining]), snapshot)
})

// —— 真实隔离浏览器夹具：合成 HTML、离线上下文、仓库现有 visual-check 路径。 ——

const CHECK_SCRIPT = fileURLToPath(new URL('./visual-check.mjs', import.meta.url))

async function skipReasonForBrowser() {
  let chromium
  try {
    ({ chromium } = await import('playwright'))
  } catch {
    return 'playwright 未安装，跳过真实隔离浏览器夹具'
  }
  let browser
  try {
    browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true, timeout: 8000 })
  } catch {
    return '本机 Chrome 不可用，跳过真实隔离浏览器夹具'
  }
  await browser.close()
  return null
}

function runVisualCheck(html, cases) {
  const stdout = execFileSync(process.execPath, ['--experimental-strip-types', CHECK_SCRIPT], {
    input: JSON.stringify({ html, cases }),
    encoding: 'utf8',
    timeout: 115000,
    windowsHide: true,
  })
  return JSON.parse(stdout)
}

function findRow(rows, name, width = 960) {
  const row = rows.find(item => item.name === name && item.width === width)
  assert.ok(row, `缺少结果行 ${name}`)
  return row
}

function codesOf(row) {
  return (row.diagnostics ?? []).map(diagnostic => diagnostic.code)
}

test('真实隔离浏览器合成夹具产生结构化诊断且保留原结果字段', async t => {
  const reason = await skipReasonForBrowser()
  if (reason) {
    t.skip(reason)
    return
  }
  const coreHtml = `<style>
    body{margin:0;padding:10px}
    button{min-width:60px;min-height:32px}
    .box{position:relative;width:140px}
    #blocked{width:120px;height:40px}
    #cover{position:absolute;left:0;top:0;width:120px;height:40px;background:rgba(0,0,0,.01)}
    #focus:focus{outline:3px solid red}
  </style>
  <div class="box" data-secret="${SENTINEL}"><button id="blocked">遮挡</button><div id="cover"></div></div>
  <button id="disabled" disabled>禁用</button>
  <button id="advance">0</button>
  <button id="focus">焦点</button>
  <button id="emit">发出状态</button>
  <button id="plain">无状态</button>
  <script>
    let n=0
    const emit=document.querySelector('#emit')
    emit.addEventListener('click',()=>{n++;emit.textContent='已'+n;LearningUI.stateChanged({n})})
    document.querySelector('#blocked').addEventListener('click',()=>{n++;LearningUI.stateChanged({n})})
    document.querySelector('#plain').addEventListener('click',()=>{document.querySelector('#plain').textContent='已点'})
    const advance=document.querySelector('#advance')
    advance.addEventListener('click',()=>{advance.textContent=String((Number(advance.textContent)+1)%3)})
  </script>`
  const coreCases = [
    { name: '遮挡', steps: [{ action: 'click', selector: '#emit' }, { action: 'click', selector: '#blocked' }], expected: { n: 1 } },
    { name: '缺失', steps: [{ action: 'click', selector: '#emit' }, { action: 'click', selector: '#absent' }], expected: { n: 1 } },
    { name: '禁用', steps: [{ action: 'click', selector: '#emit' }, { action: 'click', selector: '#disabled' }], expected: { n: 1 } },
    { name: '未达终态', steps: [{ action: 'click', selector: '#emit' }, { action: 'advance', selector: '#advance' }], expected: {} },
    { name: '焦点无变化', steps: [{ action: 'click', selector: '#focus' }], expected: { n: 0 } },
  ]
  const overflowHtml = `<style>body{margin:0;padding:10px}button{min-height:32px}</style>
  <div style="width:1400px;height:18px">宽内容</div>
  <button id="emit">发出状态</button><button id="plain">无变化</button>
  <script>
    let n=0
    const emit=document.querySelector('#emit')
    emit.addEventListener('click',()=>{n++;emit.textContent='已'+n;LearningUI.stateChanged({n})})
    document.querySelector('#plain').addEventListener('click',()=>{document.querySelector('#plain').textContent='已点'})
  </script>`
  const overflowCases = [
    { name: '布局溢出', steps: [{ action: 'click', selector: '#emit' }, { action: 'click', selector: '#plain' }], expected: { n: 1 } },
  ]

  let coreRows
  let overflowRows
  try {
    coreRows = runVisualCheck(coreHtml, coreCases)
    overflowRows = runVisualCheck(overflowHtml, overflowCases)
  } catch (error) {
    const detail = `${error.message ?? ''} ${error.stderr ?? ''}`
    if (/chrome|chromium|browserType\.launch|Executable doesn't exist|spawn/i.test(detail)) {
      t.skip('隔离浏览器启动失败，跳过真实夹具')
      return
    }
    throw error
  }

  assert.equal(Array.isArray(coreRows), true, JSON.stringify(coreRows))
  assert.equal(Array.isArray(overflowRows), true, JSON.stringify(overflowRows))
  assert.equal(coreRows.length, 4 * coreCases.length)
  assert.equal(overflowRows.length, 4 * overflowCases.length)

  const legacyKeys = ['name', 'width', 'ok', 'layout', 'before', 'intermediate', 'after',
    'matched', 'mismatches', 'domChanged', 'stateChanged', 'trace']
  for (const row of [...coreRows, ...overflowRows]) {
    for (const key of legacyKeys) assert.ok(key in row, `旧结果字段缺失 ${key}`)
    assert.equal(typeof row.ok, 'boolean')
    for (const diagnostic of row.diagnostics ?? []) assertDiagnosticShape(diagnostic)
  }

  const obscured = findRow(coreRows, '遮挡')
  assert.equal(obscured.ok, false)
  assert.ok(codesOf(obscured).includes('control_obscured'), JSON.stringify(codesOf(obscured)))
  assert.equal(obscured.diagnostic.code, 'control_obscured')
  assert.equal(obscured.diagnostic.stage, 'action')
  assert.ok(obscured.mismatches.some(item => item.error === '控件被遮挡'))

  const missing = findRow(coreRows, '缺失')
  assert.equal(missing.ok, false)
  assert.ok(codesOf(missing).includes('control_missing'), JSON.stringify(codesOf(missing)))

  const disabled = findRow(coreRows, '禁用')
  assert.equal(disabled.ok, false)
  assert.ok(codesOf(disabled).includes('control_disabled'), JSON.stringify(codesOf(disabled)))

  const unfinished = findRow(coreRows, '未达终态')
  assert.equal(unfinished.ok, false)
  assert.ok(codesOf(unfinished).includes('action_timeout'), JSON.stringify(codesOf(unfinished)))

  const focus = findRow(coreRows, '焦点无变化')
  assert.ok(codesOf(focus).includes('no_visible_change') || codesOf(focus).includes('state_missing'),
    JSON.stringify(codesOf(focus)))

  const overflow = findRow(overflowRows, '布局溢出')
  assert.equal(overflow.ok, false)
  assert.ok(codesOf(overflow).includes('layout_overflow'), JSON.stringify(codesOf(overflow)))

  const summarized = summarizeBrowserDiagnostics([...coreRows, ...overflowRows])
  assert.ok(summarized.length > 0)
  assert.ok(summarized.length <= 16)
  assert.ok(new Set(summarized.map(item => item.code)).size >= 4, JSON.stringify(summarized.map(item => item.code)))
  const rendered = JSON.stringify([coreRows, overflowRows, summarized])
  assert.ok(!rendered.includes(SENTINEL), '诊断结果不得包含页面原文')
  assert.ok(!rendered.includes('敏感原文哨兵'), '诊断结果不得包含页面原文')
})
