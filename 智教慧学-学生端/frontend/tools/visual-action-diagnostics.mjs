// W14-C 浏览器动作诊断与脱敏修复反馈纯函数。
// 只输出共享契约 visual_browser_diagnostic.v1 的固定字段与固定枚举，
// 不把原始错误消息、DOM、快照值、选择器或页面文本带入结果。
export const DIAGNOSTIC_SCHEMA = 'visual_browser_diagnostic.v1'
export const FEEDBACK_SCHEMA = 'visual_agent_feedback.v1'

export const BROWSER_ERROR_CODES = Object.freeze([
  'control_missing',
  'control_duplicate',
  'control_disabled',
  'control_obscured',
  'node_detached',
  'fill_failed',
  'option_missing',
  'action_timeout',
  'script_error',
  'state_missing',
  'observe_timeout',
  'restore_failed',
  'layout_overflow',
  'layout_obscured',
  'clipped',
  'no_visible_change',
  'unknown_error',
])

export const BROWSER_STAGES = Object.freeze(['discover', 'action', 'compare', 'restore', 'layout', 'review'])
export const BROWSER_ACTIONS = Object.freeze(['click', 'fill', 'select', 'advance'])
export const FEEDBACK_REASON_CODES = Object.freeze([
  'continue',
  'budget_exhausted',
  'unknown_evidence',
  'fingerprint_unchanged',
  'repeated_diagnostic',
  'repair_limit',
  'no_effective_change',
])

const DEFAULT_STAGE = Object.freeze({
  control_missing: 'action',
  control_duplicate: 'action',
  control_disabled: 'action',
  control_obscured: 'action',
  node_detached: 'action',
  fill_failed: 'action',
  option_missing: 'action',
  action_timeout: 'action',
  script_error: 'action',
  state_missing: 'compare',
  observe_timeout: 'compare',
  restore_failed: 'restore',
  layout_overflow: 'layout',
  layout_obscured: 'layout',
  clipped: 'layout',
  no_visible_change: 'compare',
  unknown_error: 'review',
})

// 证据不足或环境/协议类故障不承诺可重试，保持保守。
const RETRYABLE = Object.freeze({
  control_missing: true,
  control_duplicate: true,
  control_disabled: true,
  control_obscured: true,
  node_detached: true,
  fill_failed: true,
  option_missing: true,
  action_timeout: true,
  script_error: false,
  state_missing: true,
  observe_timeout: false,
  restore_failed: false,
  layout_overflow: true,
  layout_obscured: true,
  clipped: true,
  no_visible_change: true,
  unknown_error: false,
})

const MAX_DIAGNOSTICS = 16

function isObject(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function intOrNull(value) {
  return Number.isInteger(value) && value >= 0 && value <= 2 ** 31 - 1 ? value : null
}

function boolOrNull(value) {
  return typeof value === 'boolean' ? value : null
}

// 内部读取原始错误仅用于固定分类，不进入返回值。
function errorText(source) {
  const raw = source.raw_error ?? source.error
  if (typeof raw === 'string') return raw.slice(0, 512)
  if (isObject(raw) && typeof raw.message === 'string') return raw.message.slice(0, 512)
  return ''
}

function errorKind(source) {
  const raw = source.raw_error ?? source.error
  const name = isObject(raw) && typeof raw.name === 'string' ? raw.name : ''
  const message = errorText(source)
  if (/strict mode violation|resolved to \d+ elements?/i.test(message)) return 'duplicate'
  if (/not attached|detached/i.test(message)) return 'detached'
  if (/not enabled|disabled/i.test(message)) return 'disabled'
  if (/intercepts pointer events|another element/i.test(message)) return 'obscured'
  if (/did not find some options|no option/i.test(message)) return 'option'
  if (/waiting for locator|no element matches/i.test(message)) return 'missing'
  if (name === 'TimeoutError' || /timeout|exceeded/i.test(message)) return 'timeout'
  if (/^(TypeError|ReferenceError|SyntaxError|RangeError)$/.test(name)) return 'script'
  return ''
}

function classifyFromEvidence(source, control, layout, kind, action) {
  if (source.restore_failed === true) return 'restore_failed'
  if (source.script_error === true || kind === 'script') return 'script_error'
  if (source.state_missing === true || source.snapshot_missing === true || source.snapshot === 'missing') {
    return 'state_missing'
  }
  if (isObject(layout)) {
    if (Array.isArray(layout.obscured) && layout.obscured.length) return 'layout_obscured'
    if (Array.isArray(layout.clipped) && layout.clipped.length) return 'clipped'
    if (layout.overflow === true) return 'layout_overflow'
  }
  if (source.no_visible_change === true) return 'no_visible_change'
  if (isObject(source.interaction)) {
    if (source.interaction.visibleChange === true && source.interaction.mutation === false) {
      return 'no_visible_change'
    }
  }
  if (isObject(control)) {
    if (control.present === false || control.found === false) return 'control_missing'
    if (control.detached === true || control.node_detached === true) return 'node_detached'
    if (control.disabled === true || control.ariaDisabled === true || control.inert === true) {
      return 'control_disabled'
    }
    if (control.visible === false || control.pointerEvents === 'none') return 'control_disabled'
    if (control.obscured === true || control.blocked === true) return 'control_obscured'
  }
  if (action === 'advance' && source.done === false) return 'action_timeout'
  if (kind === 'duplicate') return 'control_duplicate'
  if (kind === 'detached') return 'node_detached'
  if (kind === 'disabled') return 'control_disabled'
  if (kind === 'obscured') return 'control_obscured'
  if (kind === 'option') return 'option_missing'
  if (kind === 'missing') return 'control_missing'
  if (kind === 'timeout') return 'action_timeout'
  if (source.selector_invalid === true || source.found === false) return 'control_missing'
  if (action === 'fill') return 'fill_failed'
  if (action === 'select') return 'option_missing'
  return 'unknown_error'
}

/**
 * 把一次浏览器失败映射为固定字段的脱敏诊断。
 * 非法或证据不足的输入返回 unknown_error，不抛异常、不回显输入。
 */
export function classifyBrowserFailure(input) {
  const source = isObject(input) ? input : {}
  const control = isObject(source.control) ? source.control : null
  const layout = isObject(source.layout) ? source.layout : null
  const action = BROWSER_ACTIONS.includes(source.action) ? source.action : null
  const kind = errorKind(source)
  const code = BROWSER_ERROR_CODES.includes(source.code)
    ? source.code
    : classifyFromEvidence(source, control, layout, kind, action)
  const stage = BROWSER_STAGES.includes(source.stage) ? source.stage : DEFAULT_STAGE[code]
  const stepIndex = intOrNull(source.step_index)
  const controlIndex = intOrNull(source.control_index)
  const divergenceIndex = intOrNull(source.divergence_index)
  let firstDivergence = true
  if (typeof source.first_divergence === 'boolean') firstDivergence = source.first_divergence
  else if (typeof source.first === 'boolean') firstDivergence = source.first
  else if (divergenceIndex !== null && stepIndex !== null) firstDivergence = stepIndex === divergenceIndex
  let snapshotConsistent = boolOrNull(source.snapshot_consistent)
  if (snapshotConsistent === null && isObject(source.snapshot)) {
    snapshotConsistent = boolOrNull(source.snapshot.consistent)
  }
  if (snapshotConsistent === null && code === 'state_missing') snapshotConsistent = false
  return {
    schema: DIAGNOSTIC_SCHEMA,
    code,
    stage,
    step_index: stepIndex,
    control_index: controlIndex,
    action,
    first_divergence: firstDivergence,
    snapshot_consistent: snapshotConsistent,
    retryable: RETRYABLE[code],
  }
}

function sanitizeDiagnostic(diagnostic) {
  if (!isObject(diagnostic)) return null
  if (diagnostic.schema !== DIAGNOSTIC_SCHEMA) return null
  if (!BROWSER_ERROR_CODES.includes(diagnostic.code)) return null
  if (!BROWSER_STAGES.includes(diagnostic.stage)) return null
  if (typeof diagnostic.first_divergence !== 'boolean') return null
  if (typeof diagnostic.retryable !== 'boolean') return null
  if (diagnostic.snapshot_consistent !== null && typeof diagnostic.snapshot_consistent !== 'boolean') return null
  if (diagnostic.action !== null && !BROWSER_ACTIONS.includes(diagnostic.action)) return null
  const clean = {
    step_index: intOrNull(diagnostic.step_index),
    control_index: intOrNull(diagnostic.control_index),
    action: diagnostic.action === null ? null : diagnostic.action,
    code: diagnostic.code,
    stage: diagnostic.stage,
    first_divergence: diagnostic.first_divergence,
    snapshot_consistent: diagnostic.snapshot_consistent,
    retryable: diagnostic.retryable,
  }
  return clean
}

function compareItems(left, right) {
  const width = (left.width ?? -1) - (right.width ?? -1)
  if (width) return width
  const step = (left.step_index ?? -1) - (right.step_index ?? -1)
  if (step) return step
  const control = (left.control_index ?? -1) - (right.control_index ?? -1)
  if (control) return control
  return left.code < right.code ? -1 : left.code > right.code ? 1 : 0
}

/**
 * 汇总多个结果行的诊断，固定排序并封顶 16 条，只保留固定字段。
 */
export function summarizeBrowserDiagnostics(results) {
  const rows = Array.isArray(results) ? results : []
  const items = []
  const seen = new Set()
  const push = (diagnostic, width) => {
    const clean = sanitizeDiagnostic(diagnostic)
    if (!clean) return
    const item = { width: intOrNull(width), ...clean }
    const key = JSON.stringify(item)
    if (seen.has(key)) return
    seen.add(key)
    items.push(item)
  }
  for (const row of rows) {
    if (!isObject(row)) continue
    if (row.diagnostic) push(row.diagnostic, row.width)
    if (Array.isArray(row.diagnostics)) {
      for (const diagnostic of row.diagnostics) push(diagnostic, row.width)
    }
  }
  items.sort(compareItems)
  return items.slice(0, MAX_DIAGNOSTICS)
}

function normalizeRemaining(remaining) {
  const source = isObject(remaining) ? remaining : {}
  const pick = (primary, legacy) => {
    const value = source[primary] ?? source[legacy]
    return Number.isInteger(value) && value >= 0 && value <= 2 ** 53 - 1 ? value : null
  }
  return {
    calls: pick('calls', 'calls_left'),
    tokens: pick('tokens', 'tokens_left'),
    repairs: pick('repairs', 'repairs_left'),
  }
}

function decideStop(attempts, diagnostic, remaining) {
  const last = attempts.length ? attempts[attempts.length - 1] : null
  if (remaining.calls === 0 || remaining.tokens === 0 || remaining.repairs === 0) {
    return { stop: true, reason_code: 'budget_exhausted' }
  }
  if (diagnostic.code === 'unknown_error') {
    return { stop: true, reason_code: 'unknown_evidence' }
  }
  if (last && last.fingerprint_changed === false) {
    return { stop: true, reason_code: 'fingerprint_unchanged' }
  }
  if (last && last.patch_effect === 'none') {
    return { stop: true, reason_code: 'no_effective_change' }
  }
  if (last && last.diagnostic_code === diagnostic.code &&
      (last.first_divergence ?? true) === diagnostic.first_divergence) {
    return { stop: true, reason_code: 'repeated_diagnostic' }
  }
  if (attempts.filter(entry => entry.patch_effect === 'repair').length >= 2) {
    return { stop: true, reason_code: 'repair_limit' }
  }
  return { stop: false, reason_code: 'continue' }
}

/**
 * 组织最新一轮脱敏修复反馈；只复制固定键，输入不被修改。
 */
export function projectRepairFeedback(attempts, diagnostic, remaining) {
  const source = Array.isArray(attempts) ? attempts.filter(isObject) : []
  const clean = sanitizeDiagnostic(diagnostic) ?? {
    step_index: null,
    control_index: null,
    action: null,
    code: 'unknown_error',
    stage: DEFAULT_STAGE.unknown_error,
    first_divergence: true,
    snapshot_consistent: null,
    retryable: false,
  }
  const calls = normalizeRemaining(remaining)
  const last = source.length ? source[source.length - 1] : null
  const decision = decideStop(source, clean, calls)
  return {
    schema: FEEDBACK_SCHEMA,
    step_index: clean.step_index,
    code: clean.code,
    stage: clean.stage,
    first_divergence: clean.first_divergence,
    snapshot_consistent: clean.snapshot_consistent,
    previous_fingerprint_changed: last && typeof last.fingerprint_changed === 'boolean'
      ? last.fingerprint_changed
      : null,
    remaining: calls,
    stop: decision.stop,
    reason_code: decision.reason_code,
  }
}
