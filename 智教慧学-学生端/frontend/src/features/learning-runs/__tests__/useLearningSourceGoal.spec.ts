import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, ref, type EffectScope } from 'vue'
import { useLearningSourceGoal } from '../useLearningSourceGoal'

const mocks = vi.hoisted(() => ({
  route: { query: {} as Record<string, unknown> }, auth: { token: 'A' },
  read: vi.fn(), stuck: vi.fn(), review: vi.fn(), operation: vi.fn(), replace: vi.fn(),
}))
vi.mock('vue-router', () => ({ useRoute: () => mocks.route, useRouter: () => ({ replace: mocks.replace }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => mocks.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: {
  skillSource: (params: unknown) => mocks.read(params), stuckSource: mocks.stuck,
  reviewSource: mocks.review, operationSource: mocks.operation } }))
const query = () => ({ from_skill: '1', module: '7', graphId: '6', skillTargetUid: 'target:uid', skillNodeUid: 'station:uid' })
const source = { source: { kind: 'skill_tree', graph_id: 6, target_uid: 'target:uid', node_uid: 'station:uid', version: 'sha256:'+'a'.repeat(64) },
  course_id: 7, scope: 'stack.lifo', node_name: '栈', target_name: '原目标', target_id: 'target', goal: '我想学会栈。' }
let scope: EffectScope
beforeEach(() => {
  mocks.route = reactive({ query: query() }); mocks.auth = reactive({ token: 'A' })
  mocks.read.mockReset().mockResolvedValue(source); mocks.stuck.mockReset()
  mocks.review.mockReset(); mocks.operation.mockReset()
  mocks.replace.mockReset().mockImplementation(async value => { mocks.route.query = value.query })
  scope = effectScope()
})
afterEach(() => scope.stop())
function start() { const goal = ref('输入'); const course = ref<number | null>(null); return { goal, course, ...scope.run(() => useLearningSourceGoal(goal, course))! } }
async function settle() { await Promise.resolve(); await nextTick() }

it('只填服务端核对的当前站草稿与来源，保留不同的原目标', async () => {
  const state = start(); await settle()
  expect(mocks.read).toHaveBeenCalledWith({ course_id: 7, graph_id: 6, target_uid: 'target:uid', node_uid: 'station:uid' })
  expect(state.source.value).toEqual(source)
  expect(state.goal.value).toBe('我想学会栈。')
  expect(state.course.value).toBe(7)
  expect(mocks.stuck).not.toHaveBeenCalled()
})
it('任务优先，重复参数、混合来源、缺失UID及无效课程不发读取', async () => {
  mocks.route.query = { ...query(), task: 'existing' }; const state = start(); await settle()
  expect(mocks.read).not.toHaveBeenCalled()
  for (const bad of [{ skillTargetUid: ['x', 'y'] }, { graphId: '-1' }, { module: '0' }, { skillNodeUid: '' }, { from_stuck: '12' }]) {
    mocks.route.query = { ...query(), ...bad }; await settle()
    expect(state.sourceError.value).toContain('无效')
  }
  expect(mocks.read).not.toHaveBeenCalled()
})
it('未支持站显示服务端原因，明确解除保留编辑文字', async () => {
  mocks.read.mockRejectedValue({ response: { data: { detail: '当前站尚未接入，请继续原练习' } } })
  const state = start(); await settle(); state.goal.value = '自己的目标'
  expect(state.sourceError.value).toContain('尚未接入')
  await state.detachSource(); await settle()
  expect(state.goal.value).toBe('自己的目标')
  expect(state.sourceRequested.value).toBe(false)
  expect(state.source.value).toBeNull()
})
it('切号与变更目标后迟到来源不得回填，离页不回填', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start()
  mocks.read.mockRejectedValue(new Error('不可访问')); mocks.auth.token = 'B'; await settle()
  done(source); await settle()
  expect(state.sourceReady.value).toBe(false)
  expect(state.goal.value).toBe('输入')
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const request = state.readSource(); scope.stop(); done(source); await request
  expect(state.source.value).toBeNull()
})
it('复习来源按参数读取，草稿与返回保留原入口', async () => {
  const reviewDraft = { source: { kind: 'review_item', id: 41, version: 'sha256:'+'b'.repeat(64) },
    course_id: 7, scope: 'binary_tree.inorder', node_name: '中序遍历', goal: '我想学会中序遍历。' }
  mocks.review.mockResolvedValue(reviewDraft)
  mocks.route.query = { from_review: '41' }
  const state = start(); await settle()
  expect(mocks.review).toHaveBeenCalledWith(41)
  expect(state.sourceKind.value).toBe('review_item')
  expect(state.goal.value).toBe('我想学会中序遍历。')
  expect(state.course.value).toBe(7)
})
it('复习来源缺id、id非法或与其他来源混用时拒绝读取', async () => {
  const state = start()
  for (const bad of [{ from_review: '0' }, { from_review: 'x' },
    { from_stuck: '3', from_review: '1' }]) {
    mocks.route.query = bad; await settle()
    expect(state.sourceError.value, JSON.stringify(bad)).toContain('无效')
  }
  expect(mocks.review).not.toHaveBeenCalled()
})
it('操作记录来源按参数读取，草稿保留原入口', async () => {
  const operationDraft = { source: { kind: 'operation_record', id: 901, version: 'sha256:'+'c'.repeat(64) },
    course_id: 7, scope: 'stack.lifo', node_name: '栈', goal: '我想学会栈。' }
  mocks.operation.mockResolvedValue(operationDraft)
  mocks.route.query = { from_operation: '901' }
  const state = start(); await settle()
  expect(mocks.operation).toHaveBeenCalledWith(901)
  expect(state.sourceKind.value).toBe('operation_record')
  expect(state.source.value).toEqual(operationDraft)
  expect(state.goal.value).toBe('我想学会栈。')
  expect(state.course.value).toBe(7)
})
it('操作记录来源缺id、id非法或与其他来源混用时拒绝读取', async () => {
  const state = start()
  for (const bad of [{ from_operation: '0' }, { from_operation: 'x' },
    { from_operation: '1', from_review: '2' }]) {
    mocks.route.query = bad; await settle()
    expect(state.sourceError.value, JSON.stringify(bad)).toContain('无效')
  }
  expect(mocks.operation).not.toHaveBeenCalled()
})
it('编辑文字或改变UID时，旧响应不得覆盖当前输入/来源', async () => {
  let done!: (value: unknown) => void
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const state = start(); state.goal.value = '编辑后的文字'; done(source); await settle()
  expect(state.sourceError.value).toContain('未覆盖')
  expect(state.goal.value).toBe('编辑后的文字')
  mocks.read.mockImplementationOnce(() => new Promise(resolve => { done = resolve }))
  const request = state.readSource()
  mocks.read.mockRejectedValue(new Error('新来源不可访问')); mocks.route.query.skillTargetUid = 'other'; await settle()
  done(source); await request
  expect(state.source.value).toBeNull()
})
