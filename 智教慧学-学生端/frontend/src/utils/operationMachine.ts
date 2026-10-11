/**
 * 结构操作状态机 — backend/app/services/operation_service.py 的同逻辑 TS 移植。
 *
 * 序列槽位模型：栈 = 槽位 + top（-1 为空），队列 = 槽位 + front/rear
 * （front 指向下一个出队位、rear 指向下一个入队位，front === rear 为空），
 * 链表 = 节点值序列（head 隐含首位）；树遍历 = 静态树按序点选（无状态转移）。
 * 前端跑它做逐步即时反馈，提交后仍以后端全量复算为准；
 * 两侧共用 operationFixtures.json 回归锚定，错误文案与 Python 逐字一致。
 */

export interface OpAction {
  op: string
  value?: string | null
  pos?: number | null
}

export interface OperationState {
  type: 'stack' | 'queue' | 'linked_list' | 'tree_traversal'
  slots?: (string | null)[]
  top?: number
  front?: number
  rear?: number
  traversal?: 'preorder' | 'inorder' | 'postorder'
  tree?: TreeNode | null
}

export interface TreeNode {
  value: string
  left: TreeNode | null
  right: TreeNode | null
}

export interface StepResult {
  step_idx: number
  expected: OpAction
  ok: boolean
  attempts: number
  error: string | null
}

export interface ReplayResult {
  steps: StepResult[]
  is_correct: boolean
  first_wrong_idx: number | null
  overflow_actions: string[]
  final_state: OperationState
}

const INSERT_OPS = ['push', 'enqueue', 'insert_at']
const POS_OPS = ['insert_at', 'delete_at']
const VALUE_MATCH_OPS = ['push', 'enqueue', 'insert_at', 'delete_value', 'pick']

/** 文案常量：与 operation_service.py 逐字一致（fixture 回归同时断言文案） */
export const MSG = {
  STACK_FULL: '栈满，无法再 push',
  POP_EMPTY: '对空栈执行 pop',
  QUEUE_FULL: '队满，无法再 enqueue',
  DEQUEUE_EMPTY: '对空队执行 dequeue',
} as const

function unknownOpMsg(stype: string, op: string): string {
  const label = stype === 'stack' ? '栈'
    : stype === 'queue' ? '队列'
      : stype === 'linked_list' ? '链表'
        : stype === 'tree_traversal' ? '遍历' : stype
  return `${label}不支持操作「${op}」`
}

export function coercePos(raw: unknown): number | null {
  if (typeof raw === 'number' && Number.isInteger(raw)) return raw
  if (typeof raw === 'string' && /^\s*\d+\s*$/.test(raw)) return parseInt(raw.trim(), 10)
  return null
}

export function normalizeAction(raw: unknown): OpAction | null {
  if (typeof raw !== 'object' || raw === null) return null
  const rec = raw as Record<string, unknown>
  const op = typeof rec.op === 'string' ? rec.op.trim() : ''
  if (!op) return null
  const value = rec.value
  const str = value === null || value === undefined ? '' : String(value).trim()
  return { op, value: str === '' ? null : str, pos: coercePos(rec.pos) }
}

export function describeAction(action: OpAction): string {
  const op = action.op
  if (op === 'push' || op === 'enqueue') return `${op}「${action.value}」`
  if (op === 'pop' || op === 'dequeue') return op
  if (op === 'insert_at') {
    if (action.pos === null || action.pos === undefined) return `插入「${action.value}」（位置缺失）`
    return `在第 ${action.pos} 位插入「${action.value}」`
  }
  if (op === 'delete_at') {
    if (action.pos === null || action.pos === undefined) return '删除（位置缺失）'
    return `删除第 ${action.pos} 位`
  }
  if (op === 'delete_value') return `删除值「${action.value}」`
  if (op === 'pick') return `访问「${action.value}」`
  return op
}

function deepClone<T>(v: T): T {
  return JSON.parse(JSON.stringify(v)) as T
}

/** 单步状态转移（纯函数）。返回 { state, error }：error 非空时 state 为 null。树遍历无状态转移。 */
export function applyStep(state: OperationState, action: OpAction): { state: OperationState | null; error: string | null } {
  const slots = state.slots ?? []
  const value = action.value ?? null
  if (state.type === 'stack') {
    const top = state.top ?? -1
    if (action.op === 'push') {
      if (top + 1 >= slots.length) return { state: null, error: MSG.STACK_FULL }
      const nextSlots = slots.slice()
      nextSlots[top + 1] = value
      return { state: { ...state, slots: nextSlots, top: top + 1 }, error: null }
    }
    if (action.op === 'pop') {
      if (top < 0) return { state: null, error: MSG.POP_EMPTY }
      const nextSlots = slots.slice()
      nextSlots[top] = null
      return { state: { ...state, slots: nextSlots, top: top - 1 }, error: null }
    }
    return { state: null, error: unknownOpMsg('stack', action.op) }
  }
  if (state.type === 'queue') {
    const front = state.front ?? 0
    const rear = state.rear ?? 0
    if (action.op === 'enqueue') {
      if (rear >= slots.length) return { state: null, error: MSG.QUEUE_FULL }
      const nextSlots = slots.slice()
      nextSlots[rear] = value
      return { state: { ...state, slots: nextSlots, rear: rear + 1 }, error: null }
    }
    if (action.op === 'dequeue') {
      if (front === rear) return { state: null, error: MSG.DEQUEUE_EMPTY }
      const nextSlots = slots.slice()
      nextSlots[front] = null
      return { state: { ...state, slots: nextSlots, front: front + 1 }, error: null }
    }
    return { state: null, error: unknownOpMsg('queue', action.op) }
  }
  if (state.type === 'linked_list') {
    if (action.op === 'insert_at') {
      const pos = action.pos
      if (pos === null || pos === undefined || pos < 1 || pos > slots.length + 1) {
        return { state: null, error: `插入位置非法（当前长度 ${slots.length}，有效 1~${slots.length + 1}）` }
      }
      const nextSlots = slots.slice()
      nextSlots.splice(pos - 1, 0, value)
      return { state: { ...state, slots: nextSlots }, error: null }
    }
    if (action.op === 'delete_at') {
      const pos = action.pos
      if (pos === null || pos === undefined || pos < 1 || pos > slots.length) {
        return { state: null, error: `删除位置非法（当前长度 ${slots.length}，有效 1~${slots.length}）` }
      }
      const nextSlots = slots.slice()
      nextSlots.splice(pos - 1, 1)
      return { state: { ...state, slots: nextSlots }, error: null }
    }
    if (action.op === 'delete_value') {
      const idx = slots.indexOf(action.value ?? '')
      if (!action.value || idx < 0) {
        return { state: null, error: `链表中不存在值为「${action.value}」的节点` }
      }
      const nextSlots = slots.slice()
      nextSlots.splice(idx, 1)
      return { state: { ...state, slots: nextSlots }, error: null }
    }
    return { state: null, error: unknownOpMsg('linked_list', action.op) }
  }
  if (state.type === 'tree_traversal') {
    if (action.op === 'pick') return { state, error: null } // 无状态转移：点对推进由匹配判定
    return { state: null, error: unknownOpMsg('tree_traversal', action.op) }
  }
  return { state: null, error: `未知结构类型「${state.type}」` }
}

function matches(expected: OpAction, action: OpAction): boolean {
  if (expected.op !== action.op) return false
  if (POS_OPS.includes(expected.op) && (expected.pos ?? null) !== (action.pos ?? null)) return false
  if (VALUE_MATCH_OPS.includes(expected.op) && expected.value !== action.value) return false
  return true
}

function mismatchError(state: OperationState, expected: OpAction, action: OpAction, stepIdx: number): string {
  const expDesc = describeAction(expected)
  const stepNo = stepIdx + 1
  if (action.op === expected.op && (action.op === 'push' || action.op === 'enqueue')) {
    return `第 ${stepNo} 步应执行 ${expDesc}，你入的值是「${action.value}」`
  }
  const { error: stateErr } = applyStep(state, action)
  if (stateErr) return `第 ${stepNo} 步应执行 ${expDesc}，但此刻${stateErr}`
  return `第 ${stepNo} 步应执行 ${expDesc}，你执行的是 ${describeAction(action)}`
}

/** 全序列复算（练习式：错步不推进状态可重试；is_correct = 期望序列最终全部走通）。 */
export function replay(initialState: OperationState, expectedOps: OpAction[], actions: OpAction[]): ReplayResult {
  const normalizedExpected: OpAction[] = []
  for (const e of expectedOps) {
    const n = normalizeAction(e)
    if (!n) throw new Error('题目期望序列含非法操作')
    normalizedExpected.push(n)
  }
  const steps: StepResult[] = normalizedExpected.map((expected, i) => ({
    step_idx: i, expected, ok: false, attempts: 0, error: null,
  }))
  let state = initialState
  let ei = 0
  const overflow: string[] = []
  for (const raw of actions) {
    const action = normalizeAction(raw)
    if (!action) continue
    if (ei >= steps.length) {
      overflow.push(describeAction(action))
      continue
    }
    steps[ei].attempts += 1
    if (matches(steps[ei].expected, action)) {
      const next = applyStep(state, action)
      if (next.state) state = next.state
      steps[ei].ok = true
      ei += 1
    } else if (steps[ei].error === null) {
      steps[ei].error = mismatchError(state, steps[ei].expected, action, ei)
    }
  }
  const firstWrong = steps.find((s) => s.error !== null)
  return {
    steps,
    is_correct: ei === steps.length,
    first_wrong_idx: firstWrong ? firstWrong.step_idx : null,
    overflow_actions: overflow,
    final_state: state,
  }
}

/** 单步即时判定（画布交互用）：该动作是否匹配当前期望步骤；不匹配给出与复算同款的错因文案。 */
export function stepCheck(state: OperationState, expected: OpAction, action: OpAction): { matches: boolean; error: string | null } {
  const exp = normalizeAction(expected)
  const act = normalizeAction(action)
  if (!exp || !act) return { matches: false, error: '操作格式非法' }
  if (matches(exp, act)) return { matches: true, error: null }
  return { matches: false, error: mismatchError(state, exp, act, 0) }
}

/** values_pool 缺省推导：期望序列中全部入值（无干扰项，去重保序）。 */
export function deriveValuesPool(expectedOps: OpAction[]): string[] {
  const pool: string[] = []
  for (const raw of expectedOps) {
    const v = raw?.value
    if (v !== null && v !== undefined && !pool.includes(v)) pool.push(v)
  }
  return pool
}

/** 计算树布局：中序位为横坐标、深度为纵坐标（≤7 节点，画布友好）。 */
export interface TreePlacement {
  value: string
  depth: number
  col: number
}

export function placeTree(tree: TreeNode | null): TreePlacement[] {
  const out: TreePlacement[] = []
  let col = 0
  const walk = (node: TreeNode | null, depth: number) => {
    if (!node) return
    walk(node.left, depth + 1)
    out.push({ value: node.value, depth, col: col++ })
    walk(node.right, depth + 1)
  }
  walk(tree, 0)
  return out
}

/** 树的边集合（父→子，供 SVG 连线）：与 placeTree 同一遍遍历产出。 */
export interface TreeEdge {
  from: TreePlacement
  to: TreePlacement
}

export function treeEdges(tree: TreeNode | null): TreeEdge[] {
  const edges: TreeEdge[] = []
  const byValue = new Map<string, TreePlacement>()
  for (const p of placeTree(tree)) byValue.set(p.value, p)
  const walk = (node: TreeNode | null) => {
    if (!node) return
    const from = byValue.get(node.value)!
    for (const child of [node.left, node.right]) {
      if (child) {
        const to = byValue.get(child.value)!
        edges.push({ from, to })
        walk(child)
      }
    }
  }
  walk(tree)
  return edges
}
