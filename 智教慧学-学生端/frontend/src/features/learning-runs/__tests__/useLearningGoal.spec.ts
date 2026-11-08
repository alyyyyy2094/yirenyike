import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, reactive, ref, type EffectScope } from 'vue'
import { useLearningGoal } from '../useLearningGoal'

const context = vi.hoisted(() => ({ auth: { token: 'A' }, understand: vi.fn(), resolve: vi.fn(), resolveTarget: vi.fn() }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: {
  understand: context.understand, resolve: context.resolve, resolveTarget: context.resolveTarget,
} }))
let scope: EffectScope
beforeEach(() => {
  context.understand.mockReset()
  context.resolve.mockReset()
  context.resolveTarget.mockReset()
  context.resolveTarget.mockResolvedValue({ status: 'unsupported_capability', message: '', candidates: [], section_options: [], reasons: [], near_miss: [] })
  context.auth = reactive({ token: 'A' })
  scope = effectScope()
})
afterEach(() => scope.stop())
function setup() {
  const goal = ref('栈的入栈出栈'), course = ref<number | null>(1), error = ref('')
  const state = scope.run(() => useLearningGoal(goal, course, error))!
  return { goal, course, error, state }
}
const result = { status: 'resolved', choices: [{ course_id: 1, scope: 'stack.lifo', scope_label: '栈顺序' }], message: '请确认' }
const understood = {
  status: 'intent', object: '栈的入栈出栈', action: '手推入栈出栈', constraints: [], uncovered: [], question: '',
  request_id: 'goal-1', audit: { request_id: 'goal-1', guard: 'passed', fallback: 'none', model: 'fixture', inventory_ok: true,
    inventory: [], original_summary: null, original_uncovered: [], added: [] },
}
const generalTarget = {
  status: 'resolved', message: '', section_options: [], reasons: [], near_miss: [],
  candidates: [{
    capability_id: 'queue.circular_counter', capability_version: 'v1', node_uid: 'uid-queue', node_name: '循环队列',
    node_type: 'DataStructure', section_uid: 'section-33', section_name: '3.3 队列的定义与实现',
    action: '推演入队出队', method: '计数器方案',
    readiness: { can_study: true, can_practice: false, can_verify: true, textbook_chunks: 8, textbook_total: 8,
      bank_questions: 4, bank_total: 6, practice_questions: 0, practice_total: 0, verification_rule: null,
      planned_verification_rule: 'queue.circular_counter.v1', gaps: [] },
  }],
}

it('识别结果仍需确认，改变目标或课程撤销确认', async () => {
  const { state, goal, course } = setup()
  context.understand.mockResolvedValue(understood)
  context.resolve.mockResolvedValue(result)
  await state.resolve()
  expect(state.selectedScope.value).toBe('stack.lifo')
  expect(state.confirmedScope.value).toBe(false)
  state.confirmedScope.value = true
  goal.value = '中序遍历'
  expect(state.understanding.value).toBeNull()
  expect(state.resolution.value).toBeNull()
  expect(state.targetResolution.value).toBeNull()
  expect(state.confirmedScope.value).toBe(false)
  expect(state.targetConfirmed.value).toBe(false)
  await state.resolve()
  state.confirmedScope.value = true
  course.value = 2
  expect(state.confirmedScope.value).toBe(false)
})

it('通用目标解析成功后自动选中并需确认，切换目标撤销确认', async () => {
  const { state, goal } = setup()
  context.understand.mockResolvedValue({ ...understood, object: '循环队列', action: '用计数器方案推演入队出队' })
  context.resolveTarget.mockResolvedValue(generalTarget)
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification', choices: [] })
  await state.resolve()
  expect(state.targetResolution.value?.status).toBe('resolved')
  expect(state.selectedTargetUid.value).toBe('uid-queue')
  expect(state.selectedTarget.value?.node_name).toBe('循环队列')
  expect(state.selectedScope.value).toBe('')
  expect(state.targetConfirmed.value).toBe(false)
  state.targetConfirmed.value = true
  goal.value = '计算哈夫曼树的 WPL'
  expect(state.targetResolution.value).toBeNull()
  expect(state.selectedTargetUid.value).toBe('')
  expect(state.targetConfirmed.value).toBe(false)
})

it('过期目标和切号的延迟识别结果均不能回填', async () => {
  const { state, goal } = setup()
  let finish!: (value: unknown) => void
  context.understand.mockImplementation(() => new Promise(resolve => { finish = resolve }))
  const first = state.resolve()
  goal.value = '换目标'
  finish(understood)
  await first
  expect(state.understanding.value).toBeNull()
  expect(state.resolution.value).toBeNull()
  const second = state.resolve()
  context.auth.token = 'B'
  finish(understood)
  await second
  expect(state.understanding.value).toBeNull()
  expect(state.resolution.value).toBeNull()
  expect(state.resolving.value).toBe(false)
})

it('含糊目标不自动替用户选专题，范围改变后需重新确认', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, status: 'clarify', object: 'B 树删除',
    action: '', question: '你想解释借/并条件，还是手推具体删除？' })
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification' })
  await state.resolve()
  expect(state.understanding.value?.status).toBe('clarify')
  expect(state.resolution.value?.status).toBe('needs_clarification')
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(state.selectedScope.value).toBe('')
  state.selectedScope.value = 'stack.lifo'
  state.confirmedScope.value = true
  state.selectedScope.value = ''
  expect(state.confirmedScope.value).toBe(false)
})

it('理解成功但专题未接入时保留理解结果且不自动选择', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, object: '循环队列', action: '复习循环队列', constraints: [] })
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification', choices: result.choices })
  await state.resolve()
  expect(state.understanding.value?.object).toBe('循环队列')
  expect(state.resolution.value?.status).toBe('needs_clarification')
  expect(state.selectedScope.value).toBe('')
  expect(state.selectedTargetUid.value).toBe('')
})

it('理解拒绝时不调用范围匹配', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, status: 'reject', object: '', action: '' })
  await state.resolve()
  expect(state.understanding.value?.status).toBe('reject')
  expect(state.resolution.value).toBeNull()
  expect(context.resolve).not.toHaveBeenCalled()
  expect(context.resolveTarget).not.toHaveBeenCalled()
})

it('理解服务失败时退回有限目录匹配', async () => {
  const { state, error } = setup()
  context.understand.mockRejectedValue(new Error('Agent 离线'))
  context.resolve.mockResolvedValue(result)
  await state.resolve()
  expect(state.understanding.value).toBeNull()
  expect(state.resolution.value?.status).toBe('resolved')
  expect(state.selectedScope.value).toBe('stack.lifo')
  expect(context.resolveTarget).toHaveBeenCalledTimes(1)
  expect(error.value).toBe('')
})

it('读取失败不自动重试或生成任务', async () => {
  const { state, error } = setup()
  context.understand.mockRejectedValue(new Error('离线'))
  context.resolve.mockRejectedValue(new Error('离线'))
  await state.resolve()
  expect(context.understand).toHaveBeenCalledTimes(1)
  expect(context.resolve).toHaveBeenCalledTimes(1)
  expect(state.resolution.value).toBeNull()
  expect(error.value).toContain('失败')
})
