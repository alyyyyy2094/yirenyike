// 检查器布局与交互证据的纯函数判定，供浏览器测量结果和独立测试共用。
export const SAMPLE_RATIOS = [
  [0.2, 0.2], [0.5, 0.2], [0.8, 0.2],
  [0.2, 0.5], [0.5, 0.5], [0.8, 0.5],
  [0.2, 0.8], [0.5, 0.8], [0.8, 0.8],
]

export function samplePoints(rect, viewport, ratios = SAMPLE_RATIOS) {
  if (!rect || !viewport) return []
  const left = Number(rect.left), top = Number(rect.top)
  const width = Number(rect.width), height = Number(rect.height)
  if (![left, top, width, height].every(Number.isFinite) || width <= 0 || height <= 0) return []
  const points = []
  for (const [rx, ry] of ratios) {
    const x = left + width * rx
    const y = top + height * ry
    if (x <= 0 || x >= viewport.width || y <= 0 || y >= viewport.height) continue
    const key = `${Math.round(x * 100)},${Math.round(y * 100)}`
    if (points.some(point => point.key === key)) continue
    points.push({ key, x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 })
  }
  return points.map(({ x, y }) => ({ x, y }))
}

export function isControlActionable(control) {
  if (!control || typeof control !== 'object') return false
  const rect = control.rect
  if (!rect || !(Number(rect.width) > 0) || !(Number(rect.height) > 0)) return false
  return control.disabled !== true && control.ariaDisabled !== true && control.inert !== true &&
    control.visible !== false && control.pointerEvents !== 'none'
}

export function evaluateControl(control) {
  if (!control || typeof control !== 'object' || !control.rect) {
    return { found: false, actionable: false, obscured: false, blocked: false }
  }
  const actionable = isControlActionable(control)
  const samples = Array.isArray(control.samples) ? control.samples : []
  const center = control.center
  const centerHit = center && center.inside === true ? center.hit : 'none'
  return {
    found: true,
    actionable,
    obscured: actionable && samples.length > 0 && samples.some(sample => sample.hit !== 'self'),
    blocked: actionable && (samples.length === 0 || centerHit !== 'self'),
  }
}

function uniqueLabels(values) {
  const labels = []
  for (const value of values) {
    if (typeof value !== 'string' || !value) continue
    if (!labels.includes(value)) labels.push(value)
  }
  return labels
}

export function evaluateLayout(measurement) {
  const viewport = measurement?.viewport || { width: 0, height: 0 }
  const rootWidth = Number(measurement?.rootScrollWidth)
  const rootOverflow = Number.isFinite(rootWidth) && rootWidth > Number(viewport.width) + 2
  const clipped = []
  for (const candidate of measurement?.clipCandidates || []) {
    if (!candidate || candidate.visible === false) continue
    if (candidate.overflowX !== 'hidden' && candidate.overflowX !== 'clip') continue
    if (!(Number(candidate.clientWidth) > 0)) continue
    if (!(Number(candidate.scrollWidth) > Number(candidate.clientWidth) + 2)) continue
    clipped.push(candidate.id || candidate.tag)
  }
  const obscured = []
  for (const control of measurement?.controls || []) {
    const verdict = evaluateControl(control)
    if (verdict.obscured) obscured.push(control.id || control.tag)
  }
  const clippedLabels = uniqueLabels(clipped)
  return {
    overflow: rootOverflow || clippedLabels.length > 0,
    rootOverflow,
    obscured: uniqueLabels(obscured).slice(0, 8),
    clipped: clippedLabels.slice(0, 8),
  }
}

export function evaluateInteraction({ steps, expectedKeys, before, intermediate, after, domChanged, stateChanged }) {
  if (!steps) return { ok: true, visibleChange: false, mutation: false }
  const visibleChange = before !== after || (intermediate !== null && intermediate !== undefined && intermediate !== before)
  const mutation = domChanged === true || stateChanged === true
  return {
    ok: expectedKeys > 0 && visibleChange && mutation,
    visibleChange,
    mutation,
  }
}
