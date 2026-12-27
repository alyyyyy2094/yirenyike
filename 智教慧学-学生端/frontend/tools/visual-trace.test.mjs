import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { playTrace } from './visual-trace.mjs'

// 手写教学片段，特意复用可变数组，检验回退时的历史隔离。
function* findRoot() {
  const parent = [1, 2, 3, 3, 4]
  let node = 0
  const path = []
  yield { parent, node }
  while (parent[node] !== node) {
    path.push(node)
    node = parent[node]
    yield { parent, node }
  }
  for (const child of path.reverse()) {
    if (parent[child] === node) continue
    parent[child] = node
    yield { parent, node }
  }
}

function* stack() {
  const items = []
  yield { items }
  items.push(7)
  yield { items }
  items.pop()
  yield { items }
}

function check(lesson, draw, cases, controls = '') {
  const html = `${controls}<div id="view"></div><p id="step"></p>
    <button id="back">上一步</button> <button id="next">下一步</button> <button id="reset">复位</button>
    <script>
      const view = document.querySelector('#view')
      ;(${playTrace})((${lesson})(), state => {
        document.querySelector('#step').textContent = '第 ' + state.index + ' 步'
        ;(${draw})(state)
      })
    </script>`
  const script = fileURLToPath(new URL('./visual-check.mjs', import.meta.url))
  const rows = JSON.parse(execFileSync(process.execPath, ['--experimental-strip-types', script], {
    input: JSON.stringify({ html, cases }), timeout: 115000, windowsHide: true, maxBuffer: 8 << 20,
  }))
  for (const item of cases) {
    const results = rows.filter(row => row.name === item.name)
    assert.deepEqual(results.map(row => row.width).sort(), [360, 390, 768, 960])
    for (const row of results) {
      const label = item.name + '@' + row.width
      if (item.name === '漏压缩反例') {
        assert.equal(row.ok, false, label)
        assert.deepEqual(row.mismatches.map(m => m.key), ['parent'], label)
      } else {
        assert.equal(row.ok && row.matched && row.domChanged && row.stateChanged, true, label)
      }
    }
  }
}

const click = (id, expected) => ({ action: 'click', selector: '#' + id, expected })
const next = expected => click('next', expected)

test('并查集查找与路径压缩，保留孤立节点', () => {
  const root = { index: 3, node: 3, parent: [1, 2, 3, 3, 4] }
  const partial = { index: 4, node: 3, parent: [1, 3, 3, 3, 4] }
  const end = { index: 5, node: 3, parent: [3, 3, 3, 3, 4] }
  const path = [next({ node: 1 }), next({ node: 2 }), next(root), next(partial), next(end)]
  check(findRoot, ({ parent, node }) => {
    LearningUI.array(view, parent.map((p, i) => i + '→' + p), node)
  }, [
    { name: '恢复并继续压缩', steps: [...path, click('back', partial), next()], restoreAfter: 4, expected: end },
    { name: '复位', steps: [...path, click('reset')], expected: { ...root, index: 0, node: 0 } },
    { name: '漏压缩反例', steps: path, expected: { ...end, parent: [3, 2, 3, 3, 4] } },
  ])
})

test('同一运行时回放栈的入栈和出栈', () => {
  check(stack, ({ items }) => { view.textContent = '栈顶 ' + (items.at(-1) ?? '空') }, [
    { name: '栈恢复', steps: [next({ items: [7] }), next({ items: [] }), click('back')],
      restoreAfter: 1, expected: { items: [7], index: 1 } },
  ])
})

test('异常恢复不能驱动无界迭代或替换历史状态', t => {
  const controls = {}
  let restore, snapshot, count = 0
  globalThis.document = { querySelector: id => controls[id] = {} }
  globalThis.LearningUI = {
    on: (_, handler) => { restore = handler },
    stateChanged: value => { snapshot = value },
  }
  t.after(() => {
    delete globalThis.document
    delete globalThis.LearningUI
  })
  function* steps() {
    while (true) {
      assert.ok(count < 256)
      yield { value: count++ }
    }
  }
  playTrace(steps(), state => { state.value = -1 })
  restore({ index: Number.MAX_SAFE_INTEGER, value: 1 })
  assert.equal(count, 1)
  restore({ index: 2, value: -1 })
  assert.deepEqual(snapshot, { index: 0, value: 0 })
  controls['#next'].onclick()
  assert.deepEqual(snapshot, { index: 1, value: 1 })
})

// 位置从 1 开始。无效操作不会写入历史。
function insertion() {
  return {
    initial: { items: [3, 5, 8] },
    read: () => document.querySelector('#command').value,
    applyInput({ items }, input) {
      if (!/^[1-9] -?\d{1,3}$/.test(input)) return
      const [position, value] = input.split(' ').map(Number)
      if (position > items.length + 1 || items.length >= 5) return
      items.splice(position - 1, 0, value)
      return { items }
    },
  }
}

const enter = (value, expected) => [{ action: 'fill', selector: '#command', value }, next(expected)]

test('顺序表按位插入，回退后换输入并跨重载继续', () => {
  const first = { items: [3, 4, 5, 8], index: 1 }
  const branch = { items: [3, 4, 5, 8, 9], index: 2, inputs: ['2 4', '5 9'] }
  check(insertion, ({ items }) => LearningUI.array(view, items), [
    { name: '替换旧分支', steps: [
      ...enter('2 4', first), ...enter('1 0', { items: [0, 3, 4, 5, 8] }),
      click('back', first), ...enter('5 9', branch), click('back', first), ...enter('5 9'),
    ], restoreAfter: 7, expected: branch },
    { name: '越界与满表不改历史', steps: [
      ...enter('2 4', first), ...enter('6 1', first), ...enter('5 9', branch), ...enter('1 7'),
    ], expected: branch },
    { name: '清空历史后重建', steps: [
      ...enter('1 -1'), click('reset', { index: 0, inputs: [], items: [3, 5, 8] }), ...enter('2 4'),
    ], expected: first },
  ], '<label>位置和值 <input id="command" placeholder="例如 2 4"></label>')
})

function compareOrders() {
  return {
    initial: { queue: [], stack: [], fifo: [], lifo: [] },
    read: () => document.querySelector('#command').value,
    applyInput(state, input) {
      if (/^\d$/.test(input)) {
        state.queue.push(Number(input))
        state.stack.push(Number(input))
      } else if (input === '取' && state.queue.length) {
        state.fifo.push(state.queue.shift())
        state.lifo.push(state.stack.pop())
      } else return
      return state
    },
  }
}

test('相同输入同步驱动队列和栈，回退后两侧都走新分支', () => {
  check(compareOrders, ({ queue, stack, fifo, lifo }) => {
    view.textContent = '队列 ' + queue + ' 出队 ' + fifo + ' ｜ 栈 ' + stack + ' 出栈 ' + lifo
  }, [
    { name: '两种次序', steps: [
      ...enter('1'), ...enter('2'), ...enter('3'), ...enter('取', { fifo: [1], lifo: [3] }),
      ...enter('取'), ...enter('取'),
    ], restoreAfter: 8, expected: { queue: [], stack: [], fifo: [1, 2, 3], lifo: [3, 2, 1] } },
    { name: '同步回退', steps: [
      ...enter('1'), ...enter('2'), ...enter('取'), click('back'), ...enter('9'), ...enter('取'),
    ], expected: { queue: [2, 9], stack: [1, 2], fifo: [1], lifo: [9] } },
  ], '<label>数字或取 <input id="command"></label>')
})

test('交互恢复拒绝伪造结果、非法操作与索引冲突，原分支仍可继续', t => {
  const controls = {}
  let restore, count = 0, snapshot
  globalThis.document = { querySelector: id => controls[id] ??= {} }
  globalThis.LearningUI = {
    on: (_, handler) => { restore = handler },
    stateChanged: value => { count++; snapshot = value },
  }
  t.after(() => {
    delete globalThis.document
    delete globalThis.LearningUI
  })
  playTrace(insertion(), () => {})
  const saved = { index: 1, inputs: ['2 4'], items: [3, 4, 5, 8] }
  restore(saved)
  assert.deepEqual(snapshot, saved)
  restore({ ...saved, index: 2 })
  restore({ ...saved, items: [4, 3, 5, 8] })
  restore({ ...saved, inputs: ['9 4'] })
  restore({ ...saved, inputs: [42] })
  assert.equal(count, 2)
  snapshot.inputs.length = 0
  document.querySelector('#command').value = '5 9'
  controls['#next'].onclick()
  assert.deepEqual(snapshot, { index: 2, inputs: ['2 4', '5 9'], items: [3, 4, 5, 8, 9] })
})

test('固定输入只恢复原序列前缀，终态由序列长度决定', t => {
  const buttons = {}
  let restore, snapshot, count = 0
  globalThis.document = { querySelector: id => buttons[id] ??= {} }
  globalThis.LearningUI = {
    on: (_, fn) => { restore = fn },
    stateChanged: s => { count++; snapshot = s },
  }
  t.after(() => {
    delete globalThis.document
    delete globalThis.LearningUI
  })
  const spec = {
    initial: { result: 0 },
    fixedInputs: ['+2', '+3'],
    applyInput: (s, input) => ({ result: s.result + Number(input) }),
  }
  for (const fixedInputs of [[], null, ['x'.repeat(65)], [1], Array(256).fill('a'), Array(1)]) {
    assert.throws(() => playTrace({ ...spec, fixedInputs }, () => {}))
  }
  assert.throws(() => playTrace({ ...spec, read: () => '0' }, () => {}))
  playTrace(spec, () => {})
  spec.fixedInputs[0] = '+9'
  buttons['#runAll'].onclick()
  assert.deepEqual(snapshot, { result: 5, inputs: ['+2', '+3'], index: 2, done: true })
  assert.equal(buttons['#next'].disabled, true)
  buttons['#next'].onclick()
  assert.equal(count, 2)
  buttons['#back'].onclick()
  assert.equal(buttons['#next'].disabled, false)
  const saved = snapshot
  buttons['#reset'].onclick()
  restore({ ...saved, inputs: ['2'] })
  restore({ ...saved, done: true })
  assert.equal(count, 4)
  restore(saved)
  assert.equal(count, 5)
  buttons['#next'].onclick()
  assert.equal(snapshot.result, 5)
  assert.equal(snapshot.done, true)
})

test('区分步号误传、终止字段缺失和固定指令重放', t => {
  const buttons = {}
  let snapshot
  globalThis.document = { querySelector: id => buttons[id] ??= {} }
  globalThis.LearningUI = { on() {}, stateChanged: s => { snapshot = s } }
  t.after(() => {
    delete globalThis.document
    delete globalThis.LearningUI
  })
  const lesson = {
    initial: { result: 0 },
    applyInput: (s, input) => ({ result: s.result + (input === 'add(1,3)' ? 3 : 0) }),
  }
  function run(mode) {
    playTrace({ ...lesson, ...mode }, () => {})
    buttons['#next'].onclick()
    return snapshot
  }
  assert.deepEqual(run({ read: () => '0' }), { result: 0, inputs: ['0'], index: 1 })
  const command = 'add(1,3)'
  assert.deepEqual(run({ read: () => command }), { result: 3, inputs: [command], index: 1 })
  assert.deepEqual(run({ fixedInputs: [command] }), { result: 3, inputs: [command], index: 1, done: true })
})

test('批量推进只提交一次，非法输入或越界不覆盖断点', t => {
  const buttons = {}
  let restore, snapshot, count = 0, renders = 0, calls = 0, end = 256
  globalThis.document = { querySelector: id => buttons[id] ??= {} }
  globalThis.LearningUI = { on: (_, fn) => { restore = fn }, stateChanged(s) { count++; snapshot = s } }
  t.after(() => { delete globalThis.document; delete globalThis.LearningUI })
  playTrace({
    batch: true, initial: { n: 0, done: false },
    read: s => end === 0 && s.n === 3 ? null : String(s.n),
    applyInput(s, input) {
      calls++
      assert.equal(input, String(s.n))
      return { n: s.n + 1, done: s.n + 1 === end }
    },
  }, () => renders++)
  buttons['#next'].onclick()
  buttons['#runAll'].onclick()
  end = 0
  buttons['#runAll'].onclick()
  assert.equal(count, 2)
  assert.equal(snapshot.n, 1)
  end = 255
  calls = 0
  buttons['#runAll'].onclick()
  assert.equal(calls, 255)
  assert.equal(snapshot.inputs.length, 255)
  assert.equal(count, 3)
  assert.equal(renders, 3)
  const saved = snapshot
  buttons['#back'].onclick()
  assert.equal(snapshot.n, 254)
  restore({ ...saved, done: false })
  assert.equal(snapshot.n, 254)
  restore(saved)
  assert.equal(snapshot.done, true)
})

test('按完整快照的 UTF-8 字节保护提交，保留断点并允许缩短输入续做', async t => {
  const { validSnapshot } = await import('../src/features/visual-apps/runtime.ts')
  const controls = {}
  let snapshot, restore, notice, renders = 0, reports = 0, input = 'a'
  globalThis.document = {
    querySelector: id => controls[id] ??= {},
    createElement: () => ({ setAttribute() {}, remove() { notice = null } }),
    body: { append(node) { notice = node } },
  }
  globalThis.LearningUI = {
    on: (_, fn) => { restore = fn },
    stateChanged(s) { reports++; snapshot = s },
  }
  t.after(() => { delete globalThis.document; delete globalThis.LearningUI })
  const initial = { data: Array(16).fill('x'.repeat(1000)), n: 0 }
  const base = { ...initial, n: 1, inputs: ['a'], index: 1 }
  initial.data.push('x'.repeat(16384 - Buffer.byteLength(JSON.stringify(base)) - 3))
  playTrace({ initial, read: () => input, applyInput: s => ({ ...s, n:s.n+1 }) }, () => renders++)
  controls['#next'].onclick()
  const saved = snapshot
  assert.equal(Buffer.byteLength(JSON.stringify(saved)), 16384)
  assert.equal(validSnapshot(saved), true)
  controls['#next'].onclick()
  assert.equal(snapshot, saved)
  assert.equal(reports, 2)
  assert.equal(renders, 2)
  assert.match(notice.textContent, /16 KiB/)
  controls['#back'].onclick()
  assert.equal(snapshot.index, 0)
  assert.equal(notice, null)
  input = 'ab'
  controls['#next'].onclick()
  assert.equal(snapshot.index, 0)
  input = '中'
  controls['#next'].onclick()
  assert.equal(snapshot.index, 0)
  restore(saved)
  assert.deepEqual(snapshot, saved)
  assert.equal(notice, null)
})

test('自由输入入口互斥，非法标记不留下半绑定，旧 next 仍无参读取', t => {
  const buttons = { '#back': {}, '#reset': {} }
  const actions = []
  globalThis.document = { querySelector: id => buttons[id], querySelectorAll: () => actions }
  globalThis.LearningUI = { on() {}, stateChanged() {} }
  t.after(() => { delete globalThis.document; delete globalThis.LearningUI })
  const seen = []
  const steps = { initial: {}, read(...args) { seen.push(args); return '操作' }, applyInput: s => s }
  const mount = () => playTrace(steps, () => {})
  assert.throws(mount, /缺少操作按钮/)
  actions.push({id:'a',dataset:{trace:'左'}}, {id:'reset',dataset:{trace:'右'}})
  assert.throws(mount, /操作按钮无效/)
  assert.equal(actions[0].onclick, undefined)
  actions[1] = {id:'b',dataset:{trace:' '}}
  assert.throws(mount, /操作按钮无效/)
  buttons['#next'] = {}
  mount()
  buttons['#next'].onclick()
  assert.deepEqual(seen, [[]])
  assert.equal(actions[0].onclick, undefined)
})
