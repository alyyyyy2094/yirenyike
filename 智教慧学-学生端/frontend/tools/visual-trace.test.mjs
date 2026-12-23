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

function check(lesson, draw, cases) {
  const html = `<div id="view"></div><p id="step"></p>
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
