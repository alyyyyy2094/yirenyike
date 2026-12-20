import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  SAMPLE_RATIOS, samplePoints, isControlActionable, evaluateControl, evaluateLayout, evaluateInteraction
} from './visual-check-layout.mjs'

const rect = { left: 10, top: 10, width: 120, height: 40 }
const viewport = { width: 360, height: 720 }

function control(overrides = {}) {
  const samples = samplePoints(rect, viewport).map(point => ({ ...point, hit: 'self' }))
  return {
    id: 'target', tag: 'BUTTON', rect, visible: true, pointerEvents: 'auto',
    disabled: false, ariaDisabled: false, inert: false,
    samples, center: { inside: true, x: 70, y: 30, hit: 'self' },
    ...overrides,
  }
}

test('采样点落在视口内并避开边界', () => {
  const points = samplePoints({ left: -20, top: 700, width: 120, height: 60 }, viewport)
  assert.ok(points.length > 0)
  for (const point of points) {
    assert.ok(point.x > 0 && point.x < viewport.width)
    assert.ok(point.y > 0 && point.y < viewport.height)
  }
  assert.deepEqual(samplePoints(rect, viewport).length, SAMPLE_RATIOS.length)
  assert.deepEqual(samplePoints({ left: 0, top: 0, width: 0, height: 0 }, viewport), [])
})

test('部分遮挡命中和完整透明覆盖都判为遮挡', () => {
  const partial = control({
    samples: samplePoints(rect, viewport).map((point, index) => ({
      ...point, hit: index === 2 || index === 5 || index === 8 ? 'foreign' : 'self'
    })),
  })
  const verdict = evaluateControl(partial)
  assert.equal(verdict.actionable, true)
  assert.equal(verdict.obscured, true)
  assert.equal(verdict.blocked, false)

  const covered = control({
    samples: samplePoints(rect, viewport).map(point => ({ ...point, hit: 'foreign' })),
    center: { inside: true, x: 70, y: 30, hit: 'foreign' },
  })
  assert.equal(evaluateControl(covered).obscured, true)
  assert.equal(evaluateControl(covered).blocked, true)
  assert.deepEqual(evaluateLayout({ viewport, rootScrollWidth: 360, controls: [covered] }).obscured, ['target'])
})

test('禁用、不可见和 inert 控件不按遮挡处理', () => {
  for (const flags of [
    { disabled: true }, { ariaDisabled: true }, { inert: true }, { visible: false }, { pointerEvents: 'none' },
  ]) {
    const raw = control({
      ...flags,
      samples: samplePoints(rect, viewport).map(point => ({ ...point, hit: 'foreign' })),
      center: { inside: true, x: 70, y: 30, hit: 'foreign' },
    })
    assert.equal(isControlActionable(raw), false)
    const verdict = evaluateControl(raw)
    assert.equal(verdict.actionable, false)
    assert.equal(verdict.obscured, false)
    assert.equal(verdict.blocked, false)
    assert.deepEqual(evaluateLayout({ viewport, rootScrollWidth: 360, controls: [raw] }).obscured, [])
  }
  assert.equal(evaluateControl({}).found, false)
  assert.equal(evaluateControl({}).actionable, false)
})

test('滚动后可达的控件不在视口内时不误报遮挡', () => {
  const below = control({ samples: [], center: { inside: false, hit: 'none' } })
  const verdict = evaluateControl(below)
  assert.equal(verdict.obscured, false)
  assert.equal(verdict.blocked, true)
  assert.deepEqual(evaluateLayout({ viewport, rootScrollWidth: 360, controls: [below] }).obscured, [])
})

test('内容横向裁切被识别，正常内部滚动不误报', () => {
  const clip = evaluateLayout({
    viewport: { width: 360, height: 720 },
    rootScrollWidth: 360,
    controls: [control()],
    clipCandidates: [
      { id: 'clipped', tag: 'DIV', scrollWidth: 400, clientWidth: 120, overflowX: 'hidden', visible: true },
      { id: 'auto', tag: 'DIV', scrollWidth: 500, clientWidth: 160, overflowX: 'auto', visible: true },
      { id: 'normal', tag: 'DIV', scrollWidth: 120, clientWidth: 120, overflowX: 'clip', visible: true },
    ],
  })
  assert.equal(clip.overflow, true)
  assert.equal(clip.rootOverflow, false)
  assert.deepEqual(clip.clipped, ['clipped'])
  assert.equal(clip.obscured.length, 0)

  const scrollable = evaluateLayout({
    viewport: { width: 360, height: 720 },
    rootScrollWidth: 360,
    controls: [control()],
    clipCandidates: [
      { id: 'inner', tag: 'DIV', scrollWidth: 500, clientWidth: 160, overflowX: 'auto', visible: true },
      { id: 'hidden-y', tag: 'DIV', scrollWidth: 160, clientWidth: 160, overflowX: 'scroll', visible: true },
    ],
  })
  assert.equal(scrollable.overflow, false)
  assert.deepEqual(scrollable.clipped, [])

  const root = evaluateLayout({
    viewport: { width: 360, height: 720 },
    rootScrollWidth: 420,
    controls: [control()],
  })
  assert.equal(root.overflow, true)
  assert.equal(root.rootOverflow, true)
})

test('重叠命中只输出控件标识，不携带页面原文', () => {
  const raw = control({
    id: 'btn-1',
    text: '不可输出的原文',
    samples: samplePoints(rect, viewport).map(point => ({ ...point, hit: 'foreign' })),
  })
  const layout = evaluateLayout({ viewport, rootScrollWidth: 360, controls: [raw] })
  assert.deepEqual(layout.obscured, ['btn-1'])
  assert.ok(!JSON.stringify(layout).includes('不可输出的原文'))
})

test('焦点或滚动造成的截图差异不算交互成功', () => {
  const focusOnly = evaluateInteraction({
    steps: 1, expectedKeys: 1, before: 'a', intermediate: null, after: 'b',
    domChanged: false, stateChanged: false,
  })
  assert.equal(focusOnly.visibleChange, true)
  assert.equal(focusOnly.mutation, false)
  assert.equal(focusOnly.ok, false)

  const scrollOnly = evaluateInteraction({
    steps: 1, expectedKeys: 1, before: 'a', intermediate: null, after: 'b',
    domChanged: false, stateChanged: false,
  })
  assert.equal(scrollOnly.ok, false)

  const hiddenDom = evaluateInteraction({
    steps: 1, expectedKeys: 1, before: 'a', intermediate: null, after: 'a',
    domChanged: true, stateChanged: true,
  })
  assert.equal(hiddenDom.visibleChange, false)
  assert.equal(hiddenDom.ok, false)

  const canvasState = evaluateInteraction({
    steps: 1, expectedKeys: 1, before: 'a', intermediate: null, after: 'b',
    domChanged: false, stateChanged: true,
  })
  assert.equal(canvasState.ok, true)
})

test('真实点击变化、复位中间帧和无预期用例', () => {
  const normal = evaluateInteraction({
    steps: 1, expectedKeys: 1, before: 'a', intermediate: null, after: 'b',
    domChanged: true, stateChanged: true,
  })
  assert.equal(normal.ok, true)

  const reset = evaluateInteraction({
    steps: 2, expectedKeys: 1, before: 'a', intermediate: 'b', after: 'a',
    domChanged: true, stateChanged: true,
  })
  assert.equal(reset.ok, true)

  const noChange = evaluateInteraction({
    steps: 2, expectedKeys: 1, before: 'a', intermediate: null, after: 'a',
    domChanged: true, stateChanged: true,
  })
  assert.equal(noChange.ok, false)

  const noExpected = evaluateInteraction({
    steps: 1, expectedKeys: 0, before: 'a', intermediate: null, after: 'b',
    domChanged: true, stateChanged: true,
  })
  assert.equal(noExpected.ok, false)

  const still = evaluateInteraction({
    steps: 0, expectedKeys: 0, before: 'a', intermediate: null, after: 'a',
    domChanged: false, stateChanged: false,
  })
  assert.equal(still.ok, true)
})
