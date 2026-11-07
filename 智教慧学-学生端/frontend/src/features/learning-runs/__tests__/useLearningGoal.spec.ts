import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, reactive, ref, type EffectScope } from 'vue'
import { useLearningGoal } from '../useLearningGoal'

const context = vi.hoisted(() => ({ auth: { token: 'A' }, understand: vi.fn(), resolve: vi.fn() }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: { understand: context.understand, resolve: context.resolve } }))
let scope: EffectScope
beforeEach(() => {
  context.understand.mockReset()
  context.resolve.mockReset()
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
  expect(state.confirmedScope.value).toBe(false)
  await state.resolve()
  state.confirmedScope.value = true
  course.value = 2
  expect(state.confirmedScope.value).toBe(false)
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
})

it('理解拒绝时不调用范围匹配', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, status: 'reject', object: '', action: '' })
  await state.resolve()
  expect(state.understanding.value?.status).toBe('reject')
  expect(state.resolution.value).toBeNull()
  expect(context.resolve).not.toHaveBeenCalled()
})

it('理解服务失败时退回有限目录匹配', async () => {
  const { state, error } = setup()
  context.understand.mockRejectedValue(new Error('Agent 离线'))
  context.resolve.mockResolvedValue(result)
  await state.resolve()
  expect(state.understanding.value).toBeNull()
  expect(state.resolution.value?.status).toBe('resolved')
  expect(state.selectedScope.value).toBe('stack.lifo')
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
