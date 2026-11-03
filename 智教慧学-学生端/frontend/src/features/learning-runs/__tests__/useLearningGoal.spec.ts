import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, reactive, ref, type EffectScope } from 'vue'
import { useLearningGoal } from '../useLearningGoal'

const context = vi.hoisted(() => ({ auth: { token: 'A' }, resolve: vi.fn() }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: { resolve: context.resolve } }))
let scope: EffectScope
beforeEach(() => { vi.clearAllMocks(); context.auth = reactive({ token: 'A' }); scope = effectScope() })
afterEach(() => scope.stop())
function setup() {
  const goal = ref('栈的入栈出栈'), course = ref<number | null>(1), error = ref('')
  const state = scope.run(() => useLearningGoal(goal, course, error))!
  return { goal, course, error, state }
}
const result = { status: 'resolved', choices: [{ course_id: 1, scope: 'stack.lifo', scope_label: '栈顺序' }], message: '请确认' }

it('识别结果仍需确认，改变目标或课程撤销确认', async () => {
  const { state, goal, course } = setup()
  context.resolve.mockResolvedValue(result)
  await state.resolve()
  expect(state.selectedScope.value).toBe('stack.lifo')
  expect(state.confirmedScope.value).toBe(false)
  state.confirmedScope.value = true
  goal.value = '中序遍历'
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
  context.resolve.mockImplementation(() => new Promise(resolve => { finish = resolve }))
  const first = state.resolve()
  goal.value = '换目标'
  finish(result)
  await first
  expect(state.resolution.value).toBeNull()
  const second = state.resolve()
  context.auth.token = 'B'
  finish(result)
  await second
  expect(state.resolution.value).toBeNull()
  expect(state.resolving.value).toBe(false)
})

it('含糊目标不自动替用户选专题，范围改变后需重新确认', async () => {
  const { state } = setup()
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification' })
  await state.resolve()
  expect(state.selectedScope.value).toBe('')
  state.selectedScope.value = 'stack.lifo'
  state.confirmedScope.value = true
  state.selectedScope.value = ''
  expect(state.confirmedScope.value).toBe(false)
})

it('读取失败不自动重试或生成任务', async () => {
  const { state, error } = setup()
  context.resolve.mockRejectedValue(new Error('离线'))
  await state.resolve()
  expect(context.resolve).toHaveBeenCalledTimes(1)
  expect(state.resolution.value).toBeNull()
  expect(error.value).toContain('失败')
})
