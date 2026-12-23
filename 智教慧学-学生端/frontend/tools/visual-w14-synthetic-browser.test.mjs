import { test, after } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const CHECK_SCRIPT = fileURLToPath(new URL('./visual-check.mjs', import.meta.url))
const VIEWPORTS = [960, 360, 390, 768]
const SUMMARY = {
  real_browser: {
    engine: null,
    rows: 0,
    passed_rows: 0,
    failed_rows: 0,
    by_viewport: {
      960: { rows: 0, passed: 0, failed: 0 },
      360: { rows: 0, passed: 0, failed: 0 },
      390: { rows: 0, passed: 0, failed: 0 },
      768: { rows: 0, passed: 0, failed: 0 },
    },
    by_fixture: {},
  },
  simulated: {
    rows: 0,
    passed_rows: 0,
    failed_rows: 0,
    note: '本文件未使用固定或模拟浏览器输出；所有页面交互结果均来自真实 Chrome 执行，模拟行单独计数为 0。',
  },
}

after(() => {
  console.log(JSON.stringify(SUMMARY, null, 2))
})

let browserSkipReason = null
try {
  const { chromium } = await import('playwright')
  const browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true, timeout: 8000 })
  SUMMARY.real_browser.engine = `chrome ${browser.version()} (playwright channel chrome, offline)`
  await browser.close()
} catch (error) {
  browserSkipReason = `真实浏览器不可用，跳过真实夹具：${error?.message ?? 'unknown'}`
}

const realRunnerOptions = browserSkipReason ? { skip: browserSkipReason } : {}

function runCases(fixture, html, cases) {
  let stdout
  try {
    stdout = execFileSync(process.execPath, ['--experimental-strip-types', CHECK_SCRIPT], {
      input: JSON.stringify({ html, cases }),
      encoding: 'utf8',
      timeout: 115000,
      windowsHide: true,
      maxBuffer: 8 * 1024 * 1024,
    })
  } catch (error) {
    const detail = `${error.message ?? ''} ${error.stderr ?? ''}`.trim().slice(0, 400)
    throw new Error(`visual-check 调用失败（${fixture}）：${detail}`)
  }
  const rows = JSON.parse(stdout)
  assert.ok(Array.isArray(rows), `${fixture} 未返回结果数组：${stdout.slice(0, 200)}`)
  assert.equal(rows.length, VIEWPORTS.length * cases.length, `${fixture} 结果行数不匹配`)

  const fixtureSummary = { rows: 0, passed: 0, failed: 0, cases: cases.map(item => item.name) }
  for (const row of rows) {
    assert.ok(VIEWPORTS.includes(row.width), `${fixture} 出现未知视口 ${row.width}`)
    const widthSummary = SUMMARY.real_browser.by_viewport[row.width]
    SUMMARY.real_browser.rows += 1
    fixtureSummary.rows += 1
    widthSummary.rows += 1
    if (row.ok === true) {
      SUMMARY.real_browser.passed_rows += 1
      fixtureSummary.passed += 1
      widthSummary.passed += 1
    } else {
      SUMMARY.real_browser.failed_rows += 1
      fixtureSummary.failed += 1
      widthSummary.failed += 1
    }
  }
  SUMMARY.real_browser.by_fixture[fixture] = fixtureSummary
  return rows
}

function rowsFor(rows, name) {
  const list = rows.filter(row => row.name === name)
  assert.equal(list.length, VIEWPORTS.length, `${name} 应覆盖四个视口，实际 ${list.length} 行`)
  assert.deepEqual(list.map(row => row.width).sort((a, b) => a - b), [...VIEWPORTS].sort((a, b) => a - b))
  return list
}

function assertPass(rows, name) {
  for (const row of rowsFor(rows, name)) {
    const detail = JSON.stringify({ width: row.width, mismatches: row.mismatches, layout: row.layout, diagnostic: row.diagnostic })
    assert.equal(row.ok, true, `${name}@${row.width} 应通过：${detail}`)
    assert.equal(row.matched, true, `${name}@${row.width} 预期应完全匹配`)
    assert.deepEqual(row.mismatches, [], `${name}@${row.width} 不应存在差异`)
    assert.equal(row.layout.overflow, false, `${name}@${row.width} 不应溢出`)
    assert.deepEqual(row.layout.obscured, [], `${name}@${row.width} 不应遮挡控件`)
    assert.deepEqual(row.layout.clipped, [], `${name}@${row.width} 不应裁切内容`)
  }
}

function codesOf(row) {
  return (row.diagnostics ?? []).map(item => item.code)
}

function clickSnapshots(row) {
  return (row.trace ?? [])
    .filter(entry => entry.clickNumber && typeof entry.snapshot === 'string')
    .map(entry => ({ click: entry.clickNumber, state: JSON.parse(entry.snapshot) }))
}

const ringInitial = Object.freeze({
  items: [1, 2], size: 2, last_result: null, slots: [1, 2, null],
  head: 0, tail: 2, count: 2, wrap_count: 0, feedback: 'ready',
})

function buildRingHtml(buggyWrap = false) {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    input{min-height:32px;width:72px;padding:2px 6px;border:1px solid #777;border-radius:4px;background:#fff;color:#111;outline:none}
    .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;max-width:100%}
    #view{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0;max-width:100%}
    .cell{min-width:42px;min-height:32px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 4px}
    #status{display:block;margin-top:6px;white-space:pre-wrap;max-width:100%}
  </style>
  <h3>环形队列（容量 3）</h3>
  <div class="row">
    <label>入队值 <input id="w14_push_rear_value" value="3"></label>
    <button id="w14_push_rear">push_rear</button>
    <button id="w14_pop_front">pop_front</button>
    <button id="w14_peek_front">peek_front</button>
    <button id="w14_reset">reset</button>
  </div>
  <div id="view"></div>
  <output id="status" role="status"></output>
  <script>
    const CAP = 3
    const countWrap = ${buggyWrap ? 'false' : 'true'}
    let state, feedback
    function initial(){
      return { items:[1,2], size:2, last_result:null, slots:[1,2,null], head:0, tail:2, count:2, wrap_count:0 }
    }
    function reset(){ state = initial(); feedback = 'ready' }
    function ringItems(){
      const out = []
      for (let k = 0; k < state.count; k++) out.push(state.slots[(state.head + k) % CAP])
      return out
    }
    function render(){
      const view = document.querySelector('#view')
      view.replaceChildren(...state.slots.map((value, index) => {
        const cell = document.createElement('span')
        cell.className = 'cell'
        cell.textContent = index + ':' + (value === null ? '-' : value)
        return cell
      }))
      document.querySelector('#status').textContent =
        'items=' + JSON.stringify(state.items) + ' head=' + state.head + ' tail=' + state.tail +
        ' count=' + state.count + ' wrap=' + state.wrap_count + ' last=' + JSON.stringify(state.last_result) +
        ' feedback=' + feedback
      LearningUI.stateChanged({
        items: [...state.items], size: state.size, last_result: state.last_result,
        slots: [...state.slots], head: state.head, tail: state.tail,
        count: state.count, wrap_count: state.wrap_count, feedback,
      })
    }
    function pushRear(){
      const value = Number(document.querySelector('#w14_push_rear_value').value)
      if (!Number.isFinite(value)) { feedback = 'rejected:invalid_value'; render(); return }
      if (state.count >= CAP) { feedback = 'rejected:capacity_full'; render(); return }
      state.slots[state.tail] = value
      if (countWrap && state.tail === CAP - 1) state.wrap_count += 1
      state.tail = (state.tail + 1) % CAP
      state.count += 1
      state.items = ringItems()
      state.size = state.count
      feedback = 'ok:push_rear'
      render()
    }
    function popFront(){
      if (state.count === 0) { feedback = 'rejected:empty_removal_rejected'; render(); return }
      const value = state.slots[state.head]
      state.slots[state.head] = null
      if (countWrap && state.head === CAP - 1) state.wrap_count += 1
      state.head = (state.head + 1) % CAP
      state.count -= 1
      state.last_result = value
      state.items = ringItems()
      state.size = state.count
      feedback = 'ok:pop_front'
      render()
    }
    function peekFront(){
      if (state.count === 0) { feedback = 'rejected:empty_removal_rejected'; render(); return }
      state.last_result = state.slots[state.head]
      feedback = 'ok:peek_front'
      render()
    }
    document.querySelector('#w14_push_rear').addEventListener('click', pushRear)
    document.querySelector('#w14_pop_front').addEventListener('click', popFront)
    document.querySelector('#w14_peek_front').addEventListener('click', peekFront)
    document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
    reset()
    render()
  </script>`
}

const sharedInitial = Object.freeze({
  slots: ['A', null, null, 'B'], stack_a: ['A'], stack_b: ['B'],
  size_a: 1, size_b: 1, count: 2, top_a: 0, top_b: 3,
  last_result: null, feedback: 'ready',
})

function buildSharedStackHtml() {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    input{min-height:32px;width:64px;padding:2px 6px;border:1px solid #777;border-radius:4px;background:#fff;color:#111;outline:none}
    .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;max-width:100%}
    #view{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0;max-width:100%}
    .cell{min-width:42px;min-height:32px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 4px}
    #status{display:block;margin-top:6px;white-space:pre-wrap;max-width:100%}
  </style>
  <h3>共享栈（容量 4）</h3>
  <div class="row">
    <label>A 入栈 <input id="w14_push_a_value" value="C"></label>
    <button id="w14_push_a">push_a</button>
    <button id="w14_pop_a">pop_a</button>
    <button id="w14_peek_a">peek_a</button>
  </div>
  <div class="row">
    <label>B 入栈 <input id="w14_push_b_value" value="D"></label>
    <button id="w14_push_b">push_b</button>
    <button id="w14_pop_b">pop_b</button>
    <button id="w14_peek_b">peek_b</button>
    <button id="w14_reset">reset</button>
  </div>
  <div id="view"></div>
  <output id="status" role="status"></output>
  <script>
    const CAP = 4
    let slots, sizeA, sizeB, lastResult, feedback
    function reset(){ slots = ['A', null, null, 'B']; sizeA = 1; sizeB = 1; lastResult = null; feedback = 'ready' }
    function stacks(){
      const stackA = slots.slice(0, sizeA)
      const stackB = sizeB ? slots.slice(CAP - sizeB).reverse() : []
      return { stackA, stackB }
    }
    function render(){
      const view = document.querySelector('#view')
      view.replaceChildren(...slots.map((value, index) => {
        const cell = document.createElement('span')
        cell.className = 'cell'
        cell.textContent = index + ':' + (value === null ? '-' : value)
        return cell
      }))
      const { stackA, stackB } = stacks()
      document.querySelector('#status').textContent =
        'slots=' + JSON.stringify(slots) + ' A=' + JSON.stringify(stackA) + ' B=' + JSON.stringify(stackB) +
        ' sizeA=' + sizeA + ' sizeB=' + sizeB + ' topA=' + (sizeA - 1) + ' topB=' + (CAP - sizeB) +
        ' last=' + JSON.stringify(lastResult) + ' feedback=' + feedback
      LearningUI.stateChanged({
        slots: [...slots], stack_a: [...stackA], stack_b: [...stackB],
        size_a: sizeA, size_b: sizeB, count: sizeA + sizeB,
        top_a: sizeA - 1, top_b: CAP - sizeB, last_result: lastResult, feedback,
      })
    }
    function push(side){
      const input = document.querySelector(side === 'a' ? '#w14_push_a_value' : '#w14_push_b_value')
      const value = input.value.trim()
      if (!value) { feedback = 'rejected:invalid_value'; render(); return }
      if (sizeA + sizeB >= CAP) { feedback = 'rejected:capacity_full'; render(); return }
      if (side === 'a') { slots[sizeA] = value; sizeA += 1 }
      else { slots[CAP - sizeB - 1] = value; sizeB += 1 }
      feedback = 'ok:push_' + side
      render()
    }
    function popOrPeek(side, verb){
      const size = side === 'a' ? sizeA : sizeB
      if (size === 0) { feedback = 'rejected:empty_removal_rejected'; render(); return }
      const index = side === 'a' ? sizeA - 1 : CAP - sizeB
      const value = slots[index]
      if (verb === 'peek') { lastResult = value; feedback = 'ok:peek_' + side; render(); return }
      slots[index] = null
      if (side === 'a') sizeA -= 1
      else sizeB -= 1
      lastResult = value
      feedback = 'ok:pop_' + side
      render()
    }
    document.querySelector('#w14_push_a').addEventListener('click', () => push('a'))
    document.querySelector('#w14_push_b').addEventListener('click', () => push('b'))
    document.querySelector('#w14_pop_a').addEventListener('click', () => popOrPeek('a', 'pop'))
    document.querySelector('#w14_pop_b').addEventListener('click', () => popOrPeek('b', 'pop'))
    document.querySelector('#w14_peek_a').addEventListener('click', () => popOrPeek('a', 'peek'))
    document.querySelector('#w14_peek_b').addEventListener('click', () => popOrPeek('b', 'peek'))
    document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
    reset()
    render()
  </script>`
}

const sortingInitial = Object.freeze({
  keys: [2, 2, 1], labels: ['a', 'b', 'c'], size: 3, algorithm: 'selection',
  done: false, is_sorted: false, compare_count: 0, swap_count: 0,
  last_action: 'init', pass_index: 0, cursor: 1, min_index: 0, feedback: 'ready',
})

const sortingFinal = Object.freeze({
  keys: [1, 2, 2], labels: ['c', 'b', 'a'], size: 3, algorithm: 'selection',
  done: true, is_sorted: true, compare_count: 3, swap_count: 1,
  last_action: 'commit', pass_index: 2, cursor: 3, min_index: 2, feedback: 'ok:advance',
})

function buildSortingHtml() {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;max-width:100%}
    #view{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0;max-width:100%}
    .cell{min-width:42px;min-height:32px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 4px}
    #status{display:block;margin-top:6px;white-space:pre-wrap;max-width:100%}
  </style>
  <h3>选择排序稳定性反例</h3>
  <div class="row">
    <button id="w14_advance">advance</button>
    <button id="w14_reset">reset</button>
  </div>
  <div id="view"></div>
  <output id="status" role="status"></output>
  <script>
    const N = 3
    let keys, labels, passIndex, cursor, minIndex, done, compareCount, swapCount, lastAction, feedback
    function reset(){
      keys = [2, 2, 1]; labels = ['a', 'b', 'c']
      passIndex = 0; cursor = 1; minIndex = 0; done = false
      compareCount = 0; swapCount = 0; lastAction = 'init'; feedback = 'ready'
    }
    function isSorted(){
      for (let i = 1; i < keys.length; i++) if (keys[i - 1] > keys[i]) return false
      return true
    }
    function render(){
      const view = document.querySelector('#view')
      view.replaceChildren(...keys.map((key, index) => {
        const cell = document.createElement('span')
        cell.className = 'cell'
        cell.textContent = key + ':' + labels[index]
        return cell
      }))
      document.querySelector('#status').textContent =
        'keys=' + JSON.stringify(keys) + ' labels=' + JSON.stringify(labels) +
        ' done=' + done + ' sorted=' + isSorted() + ' compare=' + compareCount + ' swap=' + swapCount +
        ' pass=' + passIndex + ' cursor=' + cursor + ' min=' + minIndex + ' lastAction=' + lastAction +
        ' feedback=' + feedback
      LearningUI.stateChanged({
        keys: [...keys], labels: [...labels], size: N, algorithm: 'selection',
        done, is_sorted: isSorted(), compare_count: compareCount, swap_count: swapCount,
        last_action: lastAction, pass_index: passIndex, cursor, min_index: minIndex, feedback,
      })
    }
    function advance(){
      if (done) { feedback = 'rejected:already_finished'; render(); return }
      compareCount += 1
      if (keys[cursor] < keys[minIndex]) minIndex = cursor
      cursor += 1
      if (cursor >= N) {
        if (minIndex !== passIndex) {
          const key = keys[passIndex]; keys[passIndex] = keys[minIndex]; keys[minIndex] = key
          const label = labels[passIndex]; labels[passIndex] = labels[minIndex]; labels[minIndex] = label
          swapCount += 1
          lastAction = 'swap'
        } else {
          lastAction = 'commit'
        }
        passIndex += 1
        cursor = passIndex + 1
        minIndex = passIndex
        done = passIndex >= N - 1
      } else {
        lastAction = 'compare'
        done = false
      }
      feedback = 'ok:advance'
      render()
    }
    document.querySelector('#w14_advance').addEventListener('click', advance)
    document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
    reset()
    render()
  </script>`
}

const hashInitial = Object.freeze({
  capacity: 5,
  states: ['empty', 'empty', 'empty', 'empty', 'empty'],
  keys: [null, null, null, null, null],
  values: [null, null, null, null, null],
  size: 0, tombstone_count: 0, last_result: null, last_action: 'init',
  probes: [], probe_count: 0, feedback: 'ready',
})

function buildHashHtml() {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    input{min-height:32px;width:72px;padding:2px 6px;border:1px solid #777;border-radius:4px;background:#fff;color:#111;outline:none}
    .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;max-width:100%}
    #view{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0;max-width:100%}
    .cell{min-width:56px;min-height:32px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 4px;font-size:12px}
    #status{display:block;margin-top:6px;white-space:pre-wrap;max-width:100%}
  </style>
  <h3>哈希表线性探测与删除标记（容量 5）</h3>
  <div class="row">
    <label>key <input id="w14_insert_key" value="1"></label>
    <label>value <input id="w14_insert_value" value="a"></label>
    <button id="w14_insert">insert</button>
  </div>
  <div class="row">
    <label>查找键 <input id="w14_find_key" value="6"></label>
    <button id="w14_find">find</button>
  </div>
  <div class="row">
    <label>删除键 <input id="w14_delete_key" value="1"></label>
    <button id="w14_delete">delete</button>
    <button id="w14_reset">reset</button>
  </div>
  <div id="view"></div>
  <output id="status" role="status"></output>
  <script>
    const CAP = 5
    let states, keys, values, size, tombstoneCount, lastResult, lastAction, probes, probeCount, feedback
    function reset(){
      states = Array(CAP).fill('empty')
      keys = Array(CAP).fill(null)
      values = Array(CAP).fill(null)
      size = 0; tombstoneCount = 0; lastResult = null; lastAction = 'init'
      probes = []; probeCount = 0; feedback = 'ready'
    }
    function render(){
      const view = document.querySelector('#view')
      view.replaceChildren(...states.map((slot, index) => {
        const cell = document.createElement('span')
        cell.className = 'cell'
        cell.textContent = index + ':' + slot + ':' + (keys[index] === null ? '-' : keys[index] + '=' + values[index])
        return cell
      }))
      document.querySelector('#status').textContent =
        'states=' + JSON.stringify(states) + ' keys=' + JSON.stringify(keys) + ' values=' + JSON.stringify(values) +
        ' size=' + size + ' tomb=' + tombstoneCount + ' last=' + JSON.stringify(lastResult) +
        ' action=' + lastAction + ' probes=' + JSON.stringify(probes) + ' probeCount=' + probeCount +
        ' feedback=' + feedback
      LearningUI.stateChanged({
        capacity: CAP, states: [...states], keys: [...keys], values: [...values],
        size, tombstone_count: tombstoneCount, last_result: lastResult, last_action: lastAction,
        probes: [...probes], probe_count: probeCount, feedback,
      })
    }
    function readKey(selector){
      const raw = document.querySelector(selector).value.trim()
      if (!/^\\d+$/.test(raw)) return null
      const value = Number(raw)
      return Number.isSafeInteger(value) ? value : null
    }
    function insert(){
      const key = readKey('#w14_insert_key')
      const value = document.querySelector('#w14_insert_value').value.trim()
      if (key === null || !value) { feedback = 'rejected:invalid_parameter'; render(); return }
      const visited = []
      let firstTombstone = -1
      let target = -1
      let index = key % CAP
      for (let i = 0; i < CAP; i++) {
        visited.push(index)
        const slot = states[index]
        if (slot === 'occupied') {
          if (keys[index] === key) {
            values[index] = value
            lastResult = value
            lastAction = 'update'
            probes = visited
            probeCount += visited.length
            feedback = 'ok:insert'
            render()
            return
          }
        } else if (slot === 'tombstone') {
          if (firstTombstone === -1) firstTombstone = index
        } else {
          target = firstTombstone === -1 ? index : firstTombstone
          break
        }
        index = (index + 1) % CAP
      }
      if (target === -1) {
        if (firstTombstone === -1) { feedback = 'rejected:capacity_full'; render(); return }
        target = firstTombstone
      }
      if (states[target] === 'tombstone') tombstoneCount -= 1
      states[target] = 'occupied'
      keys[target] = key
      values[target] = value
      size += 1
      lastResult = value
      lastAction = 'insert'
      probes = visited
      probeCount += visited.length
      feedback = 'ok:insert'
      render()
    }
    function lookup(key){
      const visited = []
      let index = key % CAP
      for (let i = 0; i < CAP; i++) {
        visited.push(index)
        const slot = states[index]
        if (slot === 'empty') return { found: false, visited }
        if (slot === 'occupied' && keys[index] === key) return { found: true, index, visited }
        index = (index + 1) % CAP
      }
      return { found: false, visited }
    }
    function find(){
      const key = readKey('#w14_find_key')
      if (key === null) { feedback = 'rejected:invalid_parameter'; render(); return }
      const result = lookup(key)
      if (!result.found) { feedback = 'rejected:key_not_found'; render(); return }
      lastResult = values[result.index]
      lastAction = 'find'
      probes = result.visited
      probeCount += result.visited.length
      feedback = 'ok:find'
      render()
    }
    function remove(){
      const key = readKey('#w14_delete_key')
      if (key === null) { feedback = 'rejected:invalid_parameter'; render(); return }
      const result = lookup(key)
      if (!result.found) { feedback = 'rejected:key_not_found'; render(); return }
      const oldValue = values[result.index]
      states[result.index] = 'tombstone'
      keys[result.index] = null
      values[result.index] = null
      tombstoneCount += 1
      size -= 1
      lastResult = oldValue
      lastAction = 'delete'
      probes = result.visited
      probeCount += result.visited.length
      feedback = 'ok:delete'
      render()
    }
    document.querySelector('#w14_insert').addEventListener('click', insert)
    document.querySelector('#w14_find').addEventListener('click', find)
    document.querySelector('#w14_delete').addEventListener('click', remove)
    document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
    reset()
    render()
  </script>`
}

const GRAPH_ADJACENCY = Object.freeze({
  A: ['B', 'C'], B: ['A', 'D'], C: ['A', 'D', 'E'],
  D: ['B', 'C', 'F'], E: ['C'], F: ['D'],
})

function buildGraphHtml(traversal) {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    .row{display:flex;flex-wrap:wrap;gap:6px;align-items:center;max-width:100%}
    #view{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0;max-width:100%}
    .node{min-width:34px;min-height:32px;display:grid;place-items:center;border:1px solid #777;border-radius:4px;padding:2px 4px}
    .node.visited{background:#d5f5d5}
    .node.frontier{background:#fff3bf}
    #status{display:block;margin-top:6px;white-space:pre-wrap;max-width:100%}
  </style>
  <h3>图 ${traversal.toUpperCase()} 遍历（起点 A）</h3>
  <div class="row">
    <button id="w14_advance">advance</button>
    <button id="w14_reset">reset</button>
  </div>
  <div id="view"></div>
  <output id="status" role="status"></output>
  <script>
    const TRAVERSAL = '${traversal}'
    const START = 'A'
    const ADJ = { A:['B','C'], B:['A','D'], C:['A','D','E'], D:['B','C','F'], E:['C'], F:['D'] }
    const ORDER = ['A','B','C','D','E','F']
    let frontier, visited, lastVisited, stepCount, done, feedback
    function reset(){
      frontier = [START]; visited = []; lastVisited = null
      stepCount = 0; done = false; feedback = 'ready'
    }
    function render(){
      const view = document.querySelector('#view')
      view.replaceChildren(...ORDER.map(label => {
        const cell = document.createElement('span')
        cell.className = 'node' + (visited.includes(label) ? ' visited' : frontier.includes(label) ? ' frontier' : '')
        cell.textContent = label
        return cell
      }))
      document.querySelector('#status').textContent =
        'traversal=' + TRAVERSAL + ' frontier=' + JSON.stringify(frontier) + ' visited=' + JSON.stringify(visited) +
        ' last=' + JSON.stringify(lastVisited) + ' steps=' + stepCount + ' done=' + done + ' feedback=' + feedback
      LearningUI.stateChanged({
        adjacency: {
          A: [...ADJ.A], B: [...ADJ.B], C: [...ADJ.C],
          D: [...ADJ.D], E: [...ADJ.E], F: [...ADJ.F],
        },
        traversal: TRAVERSAL, start: START, directed: false,
        frontier: [...frontier], visited: [...visited], last_visited: lastVisited,
        step_count: stepCount, done, feedback,
      })
    }
    function advance(){
      if (done) { feedback = 'rejected:already_finished'; render(); return }
      const vertex = TRAVERSAL === 'bfs' ? frontier.shift() : frontier.pop()
      visited.push(vertex)
      const undiscovered = ADJ[vertex].filter(label => !visited.includes(label) && !frontier.includes(label))
      if (TRAVERSAL === 'bfs') {
        for (const label of undiscovered) frontier.push(label)
      } else {
        for (let i = undiscovered.length - 1; i >= 0; i--) frontier.push(undiscovered[i])
      }
      lastVisited = vertex
      stepCount += 1
      done = frontier.length === 0
      feedback = 'ok:advance'
      render()
    }
    document.querySelector('#w14_advance').addEventListener('click', advance)
    document.querySelector('#w14_reset').addEventListener('click', () => { reset(); render() })
    reset()
    render()
  </script>`
}

function buildAnomalyHtml() {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    #status{display:block;margin-top:6px}
  </style>
  <button id="w14_advance">推进</button>
  <button id="w14_disabled" disabled>禁用按钮</button>
  <output id="status" role="status"></output>
  <script>
    let n = 0
    function render(){
      document.querySelector('#status').textContent = 'n=' + n
      LearningUI.stateChanged({ n, feedback: n ? 'ok:advance' : 'ready' })
    }
    document.querySelector('#w14_advance').addEventListener('click', () => { n += 1; render() })
    render()
  </script>`
}

function buildOverflowHtml() {
  return `<style>
    body{padding:12px;font:14px/1.5 system-ui}
    button{min-height:32px;margin:2px;padding:4px 10px;cursor:pointer;border:1px solid #777;border-radius:4px;background:#f3f3f3;color:#111;outline:none}
    #status{display:block;margin-top:6px}
  </style>
  <div style="width:1400px;height:18px">宽内容导致横向溢出</div>
  <button id="w14_advance">推进</button>
  <output id="status" role="status"></output>
  <script>
    let n = 0
    function render(){
      document.querySelector('#status').textContent = 'n=' + n
      LearningUI.stateChanged({ n, feedback: n ? 'ok:advance' : 'ready' })
    }
    document.querySelector('#w14_advance').addEventListener('click', () => { n += 1; render() })
    render()
  </script>`
}

test('环形队列真实浏览器交互：回绕、连续动作、拒绝、复位与错误状态识别', realRunnerOptions, () => {
  const cases = [
    {
      name: 'ring_wrap_sequence',
      steps: [
        { action: 'fill', selector: '#w14_push_rear_value', value: '3' },
        { action: 'click', selector: '#w14_push_rear', expected: {
          items: [1, 2, 3], size: 3, last_result: null, slots: [1, 2, 3],
          head: 0, tail: 0, count: 3, wrap_count: 1, feedback: 'ok:push_rear',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [2, 3], size: 2, last_result: 1, slots: [null, 2, 3],
          head: 1, tail: 0, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
        } },
        { action: 'fill', selector: '#w14_push_rear_value', value: '4' },
        { action: 'click', selector: '#w14_push_rear', expected: {
          items: [2, 3, 4], size: 3, last_result: 1, slots: [4, 2, 3],
          head: 1, tail: 1, count: 3, wrap_count: 1, feedback: 'ok:push_rear',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [3, 4], size: 2, last_result: 2, slots: [4, null, 3],
          head: 2, tail: 1, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
        } },
      ],
      expected: {
        items: [3, 4], size: 2, last_result: 2, slots: [4, null, 3],
        head: 2, tail: 1, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
      },
    },
    {
      name: 'ring_full_reject_peek_reset',
      steps: [
        { action: 'click', selector: '#w14_push_rear', expected: {
          items: [1, 2, 3], size: 3, last_result: null, slots: [1, 2, 3],
          head: 0, tail: 0, count: 3, wrap_count: 1, feedback: 'ok:push_rear',
        } },
        { action: 'click', selector: '#w14_push_rear', expected: {
          items: [1, 2, 3], size: 3, last_result: null, slots: [1, 2, 3],
          head: 0, tail: 0, count: 3, wrap_count: 1, feedback: 'rejected:capacity_full',
        } },
        { action: 'click', selector: '#w14_peek_front', expected: {
          items: [1, 2, 3], size: 3, last_result: 1, slots: [1, 2, 3],
          head: 0, tail: 0, count: 3, wrap_count: 1, feedback: 'ok:peek_front',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [2, 3], size: 2, last_result: 1, slots: [null, 2, 3],
          head: 1, tail: 0, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
        } },
        { action: 'click', selector: '#w14_reset', expected: ringInitial },
      ],
      expected: ringInitial,
    },
    {
      name: 'ring_empty_reject',
      steps: [
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [2], size: 1, last_result: 1, slots: [null, 2, null],
          head: 1, tail: 2, count: 1, wrap_count: 0, feedback: 'ok:pop_front',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [], size: 0, last_result: 2, slots: [null, null, null],
          head: 2, tail: 2, count: 0, wrap_count: 0, feedback: 'ok:pop_front',
        } },
        { action: 'click', selector: '#w14_peek_front', expected: {
          items: [], size: 0, last_result: 2, slots: [null, null, null],
          head: 2, tail: 2, count: 0, wrap_count: 0, feedback: 'rejected:empty_removal_rejected',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [], size: 0, last_result: 2, slots: [null, null, null],
          head: 2, tail: 2, count: 0, wrap_count: 0, feedback: 'rejected:empty_removal_rejected',
        } },
      ],
      expected: {
        items: [], size: 0, last_result: 2, slots: [null, null, null],
        head: 2, tail: 2, count: 0, wrap_count: 0, feedback: 'rejected:empty_removal_rejected',
      },
    },
  ]
  const rows = runCases('ring', buildRingHtml(false), cases)
  for (const item of cases) assertPass(rows, item.name)

  const buggyCases = [
    {
      name: 'ring_wrong_state_detected',
      steps: [
        { action: 'fill', selector: '#w14_push_rear_value', value: '3' },
        { action: 'click', selector: '#w14_push_rear', expected: {
          items: [1, 2, 3], size: 3, last_result: null, slots: [1, 2, 3],
          head: 0, tail: 0, count: 3, wrap_count: 1, feedback: 'ok:push_rear',
        } },
        { action: 'click', selector: '#w14_pop_front', expected: {
          items: [2, 3], size: 2, last_result: 1, slots: [null, 2, 3],
          head: 1, tail: 0, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
        } },
      ],
      expected: {
        items: [2, 3], size: 2, last_result: 1, slots: [null, 2, 3],
        head: 1, tail: 0, count: 2, wrap_count: 1, feedback: 'ok:pop_front',
      },
    },
  ]
  const buggyRows = runCases('ring-buggy', buildRingHtml(true), buggyCases)
  for (const row of rowsFor(buggyRows, 'ring_wrong_state_detected')) {
    assert.equal(row.ok, false, `ring_wrong_state_detected@${row.width} 应识别状态错误`)
    assert.equal(row.matched, false)
    assert.equal(row.domChanged, true)
    assert.equal(row.stateChanged, true)
    assert.ok(row.mismatches.some(item => item.key === 'wrap_count' && item.expected === '1' && item.actual === '0'),
      `ring_wrong_state_detected@${row.width} 应报告 wrap_count 差异：${JSON.stringify(row.mismatches)}`)
    assert.equal(row.layout.overflow, false)
  }
})

test('共享栈真实浏览器交互：相向增长、碰撞拒绝、空栈拒绝、查看、弹出与复位', realRunnerOptions, () => {
  const cases = [
    {
      name: 'shared_stack_growth_collision_peek_reset',
      steps: [
        { action: 'fill', selector: '#w14_push_a_value', value: 'C' },
        { action: 'click', selector: '#w14_push_a', expected: {
          slots: ['A', 'C', null, 'B'], stack_a: ['A', 'C'], stack_b: ['B'],
          size_a: 2, size_b: 1, count: 3, top_a: 1, top_b: 3,
          last_result: null, feedback: 'ok:push_a',
        } },
        { action: 'fill', selector: '#w14_push_b_value', value: 'D' },
        { action: 'click', selector: '#w14_push_b', expected: {
          slots: ['A', 'C', 'D', 'B'], stack_a: ['A', 'C'], stack_b: ['B', 'D'],
          size_a: 2, size_b: 2, count: 4, top_a: 1, top_b: 2,
          last_result: null, feedback: 'ok:push_b',
        } },
        { action: 'click', selector: '#w14_push_a', expected: {
          slots: ['A', 'C', 'D', 'B'], stack_a: ['A', 'C'], stack_b: ['B', 'D'],
          size_a: 2, size_b: 2, count: 4, top_a: 1, top_b: 2,
          last_result: null, feedback: 'rejected:capacity_full',
        } },
        { action: 'click', selector: '#w14_push_b', expected: {
          slots: ['A', 'C', 'D', 'B'], stack_a: ['A', 'C'], stack_b: ['B', 'D'],
          size_a: 2, size_b: 2, count: 4, top_a: 1, top_b: 2,
          last_result: null, feedback: 'rejected:capacity_full',
        } },
        { action: 'click', selector: '#w14_peek_a', expected: {
          slots: ['A', 'C', 'D', 'B'], stack_a: ['A', 'C'], stack_b: ['B', 'D'],
          size_a: 2, size_b: 2, count: 4, top_a: 1, top_b: 2,
          last_result: 'C', feedback: 'ok:peek_a',
        } },
        { action: 'click', selector: '#w14_pop_a', expected: {
          slots: ['A', null, 'D', 'B'], stack_a: ['A'], stack_b: ['B', 'D'],
          size_a: 1, size_b: 2, count: 3, top_a: 0, top_b: 2,
          last_result: 'C', feedback: 'ok:pop_a',
        } },
        { action: 'click', selector: '#w14_push_a', expected: {
          slots: ['A', 'C', 'D', 'B'], stack_a: ['A', 'C'], stack_b: ['B', 'D'],
          size_a: 2, size_b: 2, count: 4, top_a: 1, top_b: 2,
          last_result: 'C', feedback: 'ok:push_a',
        } },
        { action: 'click', selector: '#w14_reset', expected: sharedInitial },
      ],
      expected: sharedInitial,
    },
    {
      name: 'shared_stack_empty_reject_reset',
      steps: [
        { action: 'click', selector: '#w14_pop_a', expected: {
          slots: [null, null, null, 'B'], stack_a: [], stack_b: ['B'],
          size_a: 0, size_b: 1, count: 1, top_a: -1, top_b: 3,
          last_result: 'A', feedback: 'ok:pop_a',
        } },
        { action: 'click', selector: '#w14_pop_b', expected: {
          slots: [null, null, null, null], stack_a: [], stack_b: [],
          size_a: 0, size_b: 0, count: 0, top_a: -1, top_b: 4,
          last_result: 'B', feedback: 'ok:pop_b',
        } },
        { action: 'click', selector: '#w14_pop_a', expected: {
          slots: [null, null, null, null], stack_a: [], stack_b: [],
          size_a: 0, size_b: 0, count: 0, top_a: -1, top_b: 4,
          last_result: 'B', feedback: 'rejected:empty_removal_rejected',
        } },
        { action: 'click', selector: '#w14_peek_b', expected: {
          slots: [null, null, null, null], stack_a: [], stack_b: [],
          size_a: 0, size_b: 0, count: 0, top_a: -1, top_b: 4,
          last_result: 'B', feedback: 'rejected:empty_removal_rejected',
        } },
        { action: 'click', selector: '#w14_reset', expected: sharedInitial },
      ],
      expected: sharedInitial,
    },
  ]
  const rows = runCases('shared-stack', buildSharedStackHtml(), cases)
  for (const item of cases) assertPass(rows, item.name)
})

test('排序真实浏览器交互：连续推进、逐帧状态、稳定性反例、终态拒绝与复位', realRunnerOptions, () => {
  const cases = [
    {
      name: 'sorting_advance_continuous',
      steps: [{ action: 'advance', selector: '#w14_advance' }],
      expected: sortingFinal,
    },
    {
      name: 'sorting_steps_reject_reset',
      steps: [
        { action: 'click', selector: '#w14_advance', expected: {
          keys: [2, 2, 1], labels: ['a', 'b', 'c'], done: false, is_sorted: false,
          compare_count: 1, swap_count: 0, last_action: 'compare',
          pass_index: 0, cursor: 2, min_index: 0, feedback: 'ok:advance',
        } },
        { action: 'click', selector: '#w14_advance', expected: {
          keys: [1, 2, 2], labels: ['c', 'b', 'a'], done: false, is_sorted: true,
          compare_count: 2, swap_count: 1, last_action: 'swap',
          pass_index: 1, cursor: 2, min_index: 1, feedback: 'ok:advance',
        } },
        { action: 'click', selector: '#w14_advance', expected: sortingFinal },
        { action: 'click', selector: '#w14_advance', expected: {
          keys: [1, 2, 2], labels: ['c', 'b', 'a'], done: true, is_sorted: true,
          compare_count: 3, swap_count: 1, last_action: 'commit',
          pass_index: 2, cursor: 3, min_index: 2, feedback: 'rejected:already_finished',
        } },
        { action: 'click', selector: '#w14_reset', expected: sortingInitial },
      ],
      expected: sortingInitial,
    },
  ]
  const rows = runCases('sorting', buildSortingHtml(), cases)
  for (const item of cases) assertPass(rows, item.name)
  const continuous = rowsFor(rows, 'sorting_advance_continuous').find(row => row.width === 960)
  const frames = clickSnapshots(continuous)
  assert.equal(frames.length, 3, '连续推进应记录三次点击帧')
  assert.deepEqual(frames.map(frame => frame.state.compare_count), [1, 2, 3])
  assert.deepEqual(frames.map(frame => frame.state.last_action), ['compare', 'swap', 'commit'])
  assert.deepEqual(frames.map(frame => frame.state.done), [false, false, true])
  assert.deepEqual(frames[1].state.labels, ['c', 'b', 'a'])
})

test('哈希表真实浏览器交互：冲突探测、删除标记继续查找与复用、同键更新、缺失与满表拒绝、复位', realRunnerOptions, () => {
  const cases = [
    {
      name: 'hash_collision_delete_reuse',
      steps: [
        { action: 'fill', selector: '#w14_insert_key', value: '1' },
        { action: 'fill', selector: '#w14_insert_value', value: 'a' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'empty', 'empty', 'empty'],
          keys: [null, 1, null, null, null], values: [null, 'a', null, null, null],
          size: 1, tombstone_count: 0, last_result: 'a', last_action: 'insert',
          probes: [1], probe_count: 1, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '6' },
        { action: 'fill', selector: '#w14_insert_value', value: 'b' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'occupied', 'empty', 'empty'],
          keys: [null, 1, 6, null, null], values: [null, 'a', 'b', null, null],
          size: 2, tombstone_count: 0, last_result: 'b', last_action: 'insert',
          probes: [1, 2], probe_count: 3, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_find_key', value: '6' },
        { action: 'click', selector: '#w14_find', expected: {
          capacity: 5, states: ['empty', 'occupied', 'occupied', 'empty', 'empty'],
          keys: [null, 1, 6, null, null], values: [null, 'a', 'b', null, null],
          size: 2, tombstone_count: 0, last_result: 'b', last_action: 'find',
          probes: [1, 2], probe_count: 5, feedback: 'ok:find',
        } },
        { action: 'fill', selector: '#w14_delete_key', value: '1' },
        { action: 'click', selector: '#w14_delete', expected: {
          capacity: 5, states: ['empty', 'tombstone', 'occupied', 'empty', 'empty'],
          keys: [null, null, 6, null, null], values: [null, null, 'b', null, null],
          size: 1, tombstone_count: 1, last_result: 'a', last_action: 'delete',
          probes: [1], probe_count: 6, feedback: 'ok:delete',
        } },
        { action: 'click', selector: '#w14_find', expected: {
          capacity: 5, states: ['empty', 'tombstone', 'occupied', 'empty', 'empty'],
          keys: [null, null, 6, null, null], values: [null, null, 'b', null, null],
          size: 1, tombstone_count: 1, last_result: 'b', last_action: 'find',
          probes: [1, 2], probe_count: 8, feedback: 'ok:find',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '11' },
        { action: 'fill', selector: '#w14_insert_value', value: 'c' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'occupied', 'empty', 'empty'],
          keys: [null, 11, 6, null, null], values: [null, 'c', 'b', null, null],
          size: 2, tombstone_count: 0, last_result: 'c', last_action: 'insert',
          probes: [1, 2, 3], probe_count: 11, feedback: 'ok:insert',
        } },
      ],
      expected: {
        capacity: 5, states: ['empty', 'occupied', 'occupied', 'empty', 'empty'],
        keys: [null, 11, 6, null, null], values: [null, 'c', 'b', null, null],
        size: 2, tombstone_count: 0, last_result: 'c', last_action: 'insert',
        probes: [1, 2, 3], probe_count: 11, feedback: 'ok:insert',
      },
    },
    {
      name: 'hash_update_missing_reject_reset',
      steps: [
        { action: 'fill', selector: '#w14_insert_key', value: '6' },
        { action: 'fill', selector: '#w14_insert_value', value: 'b' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'empty', 'empty', 'empty'],
          keys: [null, 6, null, null, null], values: [null, 'b', null, null, null],
          size: 1, tombstone_count: 0, last_result: 'b', last_action: 'insert',
          probes: [1], probe_count: 1, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '1' },
        { action: 'fill', selector: '#w14_insert_value', value: 'a' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'occupied', 'empty', 'empty'],
          keys: [null, 6, 1, null, null], values: [null, 'b', 'a', null, null],
          size: 2, tombstone_count: 0, last_result: 'a', last_action: 'insert',
          probes: [1, 2], probe_count: 3, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_delete_key', value: '1' },
        { action: 'click', selector: '#w14_delete', expected: {
          capacity: 5, states: ['empty', 'occupied', 'tombstone', 'empty', 'empty'],
          keys: [null, 6, null, null, null], values: [null, 'b', null, null, null],
          size: 1, tombstone_count: 1, last_result: 'a', last_action: 'delete',
          probes: [1, 2], probe_count: 5, feedback: 'ok:delete',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '6' },
        { action: 'fill', selector: '#w14_insert_value', value: 'B' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['empty', 'occupied', 'tombstone', 'empty', 'empty'],
          keys: [null, 6, null, null, null], values: [null, 'B', null, null, null],
          size: 1, tombstone_count: 1, last_result: 'B', last_action: 'update',
          probes: [1], probe_count: 6, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_find_key', value: '99' },
        { action: 'click', selector: '#w14_find', expected: {
          capacity: 5, states: ['empty', 'occupied', 'tombstone', 'empty', 'empty'],
          keys: [null, 6, null, null, null], values: [null, 'B', null, null, null],
          size: 1, tombstone_count: 1, last_result: 'B', last_action: 'update',
          probes: [1], probe_count: 6, feedback: 'rejected:key_not_found',
        } },
        { action: 'click', selector: '#w14_reset', expected: hashInitial },
      ],
      expected: hashInitial,
    },
    {
      name: 'hash_capacity_full_reject',
      steps: [
        { action: 'fill', selector: '#w14_insert_key', value: '0' },
        { action: 'fill', selector: '#w14_insert_value', value: 'x' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'empty', 'empty', 'empty', 'empty'],
          keys: [0, null, null, null, null], values: ['x', null, null, null, null],
          size: 1, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [0], probe_count: 1, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '1' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'occupied', 'empty', 'empty', 'empty'],
          keys: [0, 1, null, null, null], values: ['x', 'x', null, null, null],
          size: 2, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [1], probe_count: 2, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '2' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'occupied', 'occupied', 'empty', 'empty'],
          keys: [0, 1, 2, null, null], values: ['x', 'x', 'x', null, null],
          size: 3, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [2], probe_count: 3, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '3' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'occupied', 'occupied', 'occupied', 'empty'],
          keys: [0, 1, 2, 3, null], values: ['x', 'x', 'x', 'x', null],
          size: 4, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [3], probe_count: 4, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '4' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'occupied', 'occupied', 'occupied', 'occupied'],
          keys: [0, 1, 2, 3, 4], values: ['x', 'x', 'x', 'x', 'x'],
          size: 5, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [4], probe_count: 5, feedback: 'ok:insert',
        } },
        { action: 'fill', selector: '#w14_insert_key', value: '5' },
        { action: 'click', selector: '#w14_insert', expected: {
          capacity: 5, states: ['occupied', 'occupied', 'occupied', 'occupied', 'occupied'],
          keys: [0, 1, 2, 3, 4], values: ['x', 'x', 'x', 'x', 'x'],
          size: 5, tombstone_count: 0, last_result: 'x', last_action: 'insert',
          probes: [4], probe_count: 5, feedback: 'rejected:capacity_full',
        } },
      ],
      expected: {
        capacity: 5, states: ['occupied', 'occupied', 'occupied', 'occupied', 'occupied'],
        keys: [0, 1, 2, 3, 4], values: ['x', 'x', 'x', 'x', 'x'],
        size: 5, tombstone_count: 0, last_result: 'x', last_action: 'insert',
        probes: [4], probe_count: 5, feedback: 'rejected:capacity_full',
      },
    },
  ]
  const rows = runCases('hash-table', buildHashHtml(), cases)
  for (const item of cases) assertPass(rows, item.name)
})

function graphInitial(traversal) {
  return {
    adjacency: GRAPH_ADJACENCY, traversal, start: 'A', directed: false,
    frontier: ['A'], visited: [], last_visited: null, step_count: 0, done: false, feedback: 'ready',
  }
}

test('图 BFS 真实浏览器交互：连续推进、逐帧访问序列、终态拒绝与复位', realRunnerOptions, () => {
  const doneState = {
    adjacency: GRAPH_ADJACENCY, traversal: 'bfs', start: 'A', directed: false,
    frontier: [], visited: ['A', 'B', 'C', 'D', 'E', 'F'],
    last_visited: 'F', step_count: 6, done: true, feedback: 'ok:advance',
  }
  const cases = [
    {
      name: 'bfs_advance_continuous',
      steps: [{ action: 'advance', selector: '#w14_advance', expected: doneState }],
      expected: doneState,
    },
    {
      name: 'bfs_done_reject_reset',
      steps: [
        { action: 'advance', selector: '#w14_advance', expected: doneState },
        { action: 'click', selector: '#w14_advance', expected: { ...doneState, feedback: 'rejected:already_finished' } },
        { action: 'click', selector: '#w14_reset', expected: graphInitial('bfs') },
      ],
      expected: graphInitial('bfs'),
    },
  ]
  const rows = runCases('graph-bfs', buildGraphHtml('bfs'), cases)
  for (const item of cases) assertPass(rows, item.name)
  const continuous = rowsFor(rows, 'bfs_advance_continuous').find(row => row.width === 960)
  const frames = clickSnapshots(continuous)
  assert.equal(frames.length, 6, 'BFS 连续推进应记录六次点击帧')
  assert.deepEqual(frames.map(frame => frame.state.visited), [
    ['A'],
    ['A', 'B'],
    ['A', 'B', 'C'],
    ['A', 'B', 'C', 'D'],
    ['A', 'B', 'C', 'D', 'E'],
    ['A', 'B', 'C', 'D', 'E', 'F'],
  ])
  assert.deepEqual(frames.map(frame => frame.state.frontier), [
    ['B', 'C'], ['C', 'D'], ['D', 'E'], ['E', 'F'], ['F'], [],
  ])
  assert.deepEqual(frames.map(frame => frame.state.last_visited), ['A', 'B', 'C', 'D', 'E', 'F'])
  assert.deepEqual(frames.map(frame => frame.state.step_count), [1, 2, 3, 4, 5, 6])
  assert.deepEqual(frames.map(frame => frame.state.done), [false, false, false, false, false, true])
})

test('图 DFS 真实浏览器交互：连续推进、逐帧访问序列、终态拒绝与复位', realRunnerOptions, () => {
  const doneState = {
    adjacency: GRAPH_ADJACENCY, traversal: 'dfs', start: 'A', directed: false,
    frontier: [], visited: ['A', 'B', 'D', 'F', 'C', 'E'],
    last_visited: 'E', step_count: 6, done: true, feedback: 'ok:advance',
  }
  const cases = [
    {
      name: 'dfs_advance_continuous',
      steps: [{ action: 'advance', selector: '#w14_advance', expected: doneState }],
      expected: doneState,
    },
    {
      name: 'dfs_done_reject_reset',
      steps: [
        { action: 'advance', selector: '#w14_advance', expected: doneState },
        { action: 'click', selector: '#w14_advance', expected: { ...doneState, feedback: 'rejected:already_finished' } },
        { action: 'click', selector: '#w14_reset', expected: graphInitial('dfs') },
      ],
      expected: graphInitial('dfs'),
    },
  ]
  const rows = runCases('graph-dfs', buildGraphHtml('dfs'), cases)
  for (const item of cases) assertPass(rows, item.name)
  const continuous = rowsFor(rows, 'dfs_advance_continuous').find(row => row.width === 960)
  const frames = clickSnapshots(continuous)
  assert.equal(frames.length, 6, 'DFS 连续推进应记录六次点击帧')
  assert.deepEqual(frames.map(frame => frame.state.visited), [
    ['A'],
    ['A', 'B'],
    ['A', 'B', 'D'],
    ['A', 'B', 'D', 'F'],
    ['A', 'B', 'D', 'F', 'C'],
    ['A', 'B', 'D', 'F', 'C', 'E'],
  ])
  assert.deepEqual(frames.map(frame => frame.state.frontier), [
    ['C', 'B'], ['C', 'D'], ['C', 'F'], ['C'], ['E'], [],
  ])
  assert.deepEqual(frames.map(frame => frame.state.last_visited), ['A', 'B', 'D', 'F', 'C', 'E'])
  assert.deepEqual(frames.map(frame => frame.state.step_count), [1, 2, 3, 4, 5, 6])
  assert.deepEqual(frames.map(frame => frame.state.done), [false, false, false, false, false, true])
})

test('异常场景真实浏览器识别：按钮缺失、按钮禁用、布局溢出', realRunnerOptions, () => {
  const anomalyCases = [
    {
      name: 'missing_button',
      steps: [
        { action: 'click', selector: '#w14_advance', expected: { n: 1, feedback: 'ok:advance' } },
        { action: 'click', selector: '#w14_absent', expected: { n: 1, feedback: 'ok:advance' } },
      ],
      expected: { n: 1, feedback: 'ok:advance' },
    },
    {
      name: 'disabled_button',
      steps: [
        { action: 'click', selector: '#w14_advance', expected: { n: 1, feedback: 'ok:advance' } },
        { action: 'click', selector: '#w14_disabled', expected: { n: 1, feedback: 'ok:advance' } },
      ],
      expected: { n: 1, feedback: 'ok:advance' },
    },
  ]
  const anomalyRows = runCases('anomaly-buttons', buildAnomalyHtml(), anomalyCases)
  for (const row of rowsFor(anomalyRows, 'missing_button')) {
    assert.equal(row.ok, false, `missing_button@${row.width} 应失败`)
    assert.equal(row.matched, false)
    assert.ok(codesOf(row).includes('control_missing'), `missing_button@${row.width} 应识别控件缺失：${JSON.stringify(row.diagnostics)}`)
    assert.ok(row.mismatches.some(item => item.error === '控件不可用'))
  }
  for (const row of rowsFor(anomalyRows, 'disabled_button')) {
    assert.equal(row.ok, false, `disabled_button@${row.width} 应失败`)
    assert.equal(row.matched, false)
    assert.ok(codesOf(row).includes('control_disabled'), `disabled_button@${row.width} 应识别控件禁用：${JSON.stringify(row.diagnostics)}`)
    assert.ok(row.mismatches.some(item => item.error === '控件不可用'))
  }

  const overflowCases = [
    {
      name: 'layout_overflow',
      steps: [{ action: 'click', selector: '#w14_advance', expected: { n: 1, feedback: 'ok:advance' } }],
      expected: { n: 1, feedback: 'ok:advance' },
    },
  ]
  const overflowRows = runCases('layout-overflow', buildOverflowHtml(), overflowCases)
  for (const row of rowsFor(overflowRows, 'layout_overflow')) {
    assert.equal(row.ok, false, `layout_overflow@${row.width} 应失败`)
    assert.equal(row.layout.overflow, true, `layout_overflow@${row.width} 应检测到溢出`)
    assert.ok(codesOf(row).includes('layout_overflow'), `layout_overflow@${row.width} 应输出布局溢出诊断：${JSON.stringify(row.diagnostics)}`)
  }
})

test('统计分离：真实浏览器行与模拟行分别计数，四视口与语义族均覆盖', realRunnerOptions, () => {
  const real = SUMMARY.real_browser
  const simulated = SUMMARY.simulated
  assert.ok(real.engine && real.engine.includes('chrome'), `应记录真实浏览器引擎：${real.engine}`)
  assert.equal(real.rows, 72, '真实浏览器结果行总数应为 18 个用例 × 4 视口')
  assert.equal(real.passed_rows, 56, '正例 14 个 × 4 视口应全部通过')
  assert.equal(real.failed_rows, 16, '反例 4 个 × 4 视口应按预期失败')
  for (const width of VIEWPORTS) {
    const item = real.by_viewport[width]
    assert.equal(item.rows, 18, `视口 ${width} 应执行 18 行`)
    assert.equal(item.passed, 14, `视口 ${width} 应有 14 行正例通过`)
    assert.equal(item.failed, 4, `视口 ${width} 应有 4 行反例按预期失败`)
  }
  assert.equal(simulated.rows, 0, '本测试文件不使用模拟浏览器行')
  assert.equal(simulated.passed_rows, 0)
  assert.equal(simulated.failed_rows, 0)
  const fixtures = real.by_fixture
  for (const name of ['ring', 'shared-stack', 'sorting', 'hash-table', 'graph-bfs', 'graph-dfs', 'anomaly-buttons', 'ring-buggy', 'layout-overflow']) {
    assert.ok(fixtures[name], `缺少夹具统计 ${name}`)
    assert.equal(fixtures[name].rows, fixtures[name].cases.length * 4, `${name} 行数应为用例数×4`)
  }
})
