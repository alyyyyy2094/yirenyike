import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, type EffectScope } from 'vue'
import { useLearningRuns } from '../useLearningRuns'
import type { LearningRun } from '@/api/learningRuns'

const context = vi.hoisted(() => ({
  auth: { token: 'A' }, route: { query: {} as Record<string, string> }, push: vi.fn(),
  api: { catalogs: vi.fn(), list: vi.fn(), read: vi.fn(), mutate: vi.fn(), result: vi.fn(), deleteRun: vi.fn() },
}))
vi.mock('vue-router', () => ({ useRoute: () => context.route, useRouter: () => ({ push: context.push }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/api/learningRuns', () => ({ learningRunsApi: context.api }))
vi.mock('@/utils/accountSession', () => ({ accountStorageKey: (prefix: string) => `${prefix}:${context.auth.token}` }))
let scopes: EffectScope[]
let data: Map<string, string>
const run = { id: '12345678-1234-1234-1234-123456789012', version: 7, status: 'active', activities: [], current_activity_id: null } as unknown as LearningRun
function start() {
  const scope = effectScope()
  scopes.push(scope)
  return scope.run(() => useLearningRuns())!
}
beforeEach(() => {
  scopes = []
  data = new Map()
  context.auth = reactive({ token: 'A' })
  context.route = reactive({ query: {} })
  Object.values(context.api).forEach(mock => mock.mockReset())
  context.api.catalogs.mockResolvedValue([])
  context.api.list.mockResolvedValue([])
  context.api.read.mockResolvedValue(run)
  context.push.mockReset().mockResolvedValue(undefined)
  vi.stubGlobal('localStorage', { getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value), removeItem: (key: string) => data.delete(key) })
})
afterEach(() => { scopes.forEach(s => s.stop()); vi.unstubAllGlobals() })

it('创建任务持久保留来源版本，未确认请求重试不丢来源', async () => {
  const state = start()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce(run)
  const source = { kind: 'stuck_point' as const, id: 12, version: 'sha256:' + 'a'.repeat(64) }
  await state.create('栈', 1, true, 'stack.lifo', source)
  const original = context.api.mutate.mock.calls[0]
  expect(original[1].source).toEqual(source)
  const restored = start()
  expect(restored.pending.value?.body.source).toEqual(source)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
})

it('阅读确认后自动进入下一活动，减少一次点击', async () => {
  context.route.query.task = run.id
  const reading = { id: '11111111-1111-1111-1111-111111111111', position: 0, mode: 'learn', status: 'in_progress', title: '教材', resource_version: 1, attempt: null }
  const practice = { id: '22222222-2222-2222-2222-222222222222', position: 1, mode: 'practice', status: 'pending', title: '练习', resource_version: 1, attempt: null }
  const initial = { ...run, activities: [reading, practice], current_activity_id: reading.id } as unknown as LearningRun
  const acknowledged = { ...initial, version: 8, activities: [{ ...reading, status: 'completed' }, practice], current_activity_id: practice.id } as unknown as LearningRun
  const entered = { ...acknowledged, version: 9 } as unknown as LearningRun
  context.api.read.mockResolvedValue(initial)
  context.api.mutate.mockResolvedValueOnce(acknowledged).mockResolvedValueOnce(entered)
  const state = start()
  await state.load()
  await state.acknowledgeAndEnter()
  expect(context.api.mutate.mock.calls[0][0]).toContain(`/activities/${reading.id}/acknowledge`)
  expect(context.api.mutate.mock.calls[1][0]).toContain(`/activities/${practice.id}/enter`)
})

it('彻底删除历史后从列表移除并清空当前任务', async () => {
  context.route.query.task = run.id
  context.api.list.mockResolvedValue([run])
  context.api.deleteRun.mockResolvedValue({ deleted: true, run_id: run.id })
  const state = start()
  await state.load()
  expect(state.runs.value).toHaveLength(1)
  await state.remove(run)
  expect(context.api.deleteRun).toHaveBeenCalledWith(run.id)
  expect(state.runs.value).toHaveLength(0)
  expect(state.currentRun.value).toBeNull()
  expect(context.push).toHaveBeenCalledWith({ path: '/student/plan' })
})

it('删除失败时保留任务并显示原因', async () => {
  context.api.list.mockResolvedValue([run])
  context.api.deleteRun.mockRejectedValue({ response: { data: { detail: '进行中的任务请先结束' } } })
  const state = start()
  await state.load()
  expect(await state.remove(run)).toBe(false)
  expect(state.runs.value).toHaveLength(1)
  expect(state.deleteError.value).toBe('进行中的任务请先结束')
})

it('历史分页独立于续学推荐，前二十条已结束也能推荐更早的任务', async () => {
  const firstPage = Array.from({ length: 20 }, (_, index) => ({
    ...run, status: 'ended', id: `00000000-0000-0000-0000-${String(index).padStart(12, '0')}`,
  })) as LearningRun[]
  const secondPage = [{ ...run, id: '00000000-0000-0000-0000-000000000020' }] as LearningRun[]
  context.api.list.mockResolvedValueOnce(firstPage).mockResolvedValueOnce(secondPage).mockResolvedValueOnce(secondPage)
  const state = start()
  await state.load()
  expect(context.api.list.mock.calls[0][0]).toEqual({ limit: 20, offset: 0 })
  expect(context.api.list.mock.calls[1][0]).toEqual({ limit: 1, resumable: true })
  expect(state.resumeSuggestion.value?.id).toBe(secondPage[0].id)
  expect(state.runs.value).toHaveLength(20)
  expect(state.runsHasMore.value).toBe(true)
  await state.loadMore()
  expect(context.api.list.mock.calls[2][0]).toEqual({ limit: 20, offset: 20 })
  expect(state.runs.value).toHaveLength(21)
  expect(state.runsHasMore.value).toBe(false)
})

it('从历史重新打开当前任务时保留已展开的教材', async () => {
  context.route.query = { view: 'conversation', task: run.id }
  const reading = { id: '11111111-1111-1111-1111-111111111111', mode: 'learn', status: 'in_progress', attempt: null }
  const active = { ...run, activities: [reading], current_activity_id: reading.id } as LearningRun
  context.api.read.mockResolvedValue(active)
  context.api.mutate.mockResolvedValue({ run: active, content: { body: '教材正文' } })
  const state = start()
  await state.readCurrent()
  await state.enter()

  await state.open(active)

  expect(state.view.value?.content.body).toBe('教材正文')
  expect(context.api.read).toHaveBeenCalledTimes(2)
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  expect(context.push).not.toHaveBeenCalled()
})

it('完成后的明确解决命令可恢复重试，刷新不自动解决卡点', async () => {
  context.route.query.task = run.id
  const completed = { ...run, status: 'completed', source: { kind: 'stuck_point', can_resolve: true } } as LearningRun
  context.api.read.mockResolvedValue(completed)
  const state = start(); await state.load()
  expect(context.api.mutate).not.toHaveBeenCalled()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce(completed)
  await state.resolveSource()
  const original = context.api.mutate.mock.calls[0]
  expect(original[0]).toBe(`/learning/runs/${run.id}/source/resolve`)
  expect(original[1]).toMatchObject({ confirmed: true, expected_version: 7 })
  const restored = start(); await restored.load()
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
})

it('追问只发送父记录标识，刷新与同命令重试保留前文且不自动发送', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce({ run })
  await state.tutor(run.id, 'attempts', 'hint', '  上一步为什么？  ', true, 'saved-parent')
  const original = context.api.mutate.mock.calls[0]
  expect(original[1]).toMatchObject({ reply_to_id: 'saved-parent', student_question: '上一步为什么？', knowledge_scope: 'current_material' })
  expect(original[1]).not.toHaveProperty('conversation')
  const restored = start()
  expect(restored.pending.value?.body).toEqual(original[1])
  await restored.load()
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
})

it('能力核验独立提交且响应丢失时沿用同一请求，不改成普通作答', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce({ run: { ...run, version: 8 } })
  await state.checkSkills(run.id, { stack_top: 'A', state_tracking: 'C' })
  const original = context.api.mutate.mock.calls[0]
  expect(original[0]).toBe(`/learning/diagnoses/${run.id}/checks`)
  expect(original[1]).toMatchObject({ expected_version: 7, answers: { stack_top: 'A', state_tracking: 'C' } })
  await state.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
  expect(state.currentRun.value?.version).toBe(8)
  expect(state.pending.value).toBeNull()
})

it('能力核验迟到时不覆盖已打开的另一个任务', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  let resolve!: (value: unknown) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const operation = state.checkSkills(run.id, { stack_top: 'A', state_tracking: 'C' })
  const other = { ...run, id: '87654321-1234-1234-1234-123456789012' }
  context.api.read.mockResolvedValue(other)
  context.route.query.task = other.id
  await nextTick()
  resolve({ run: { ...run, version: 8 } })
  await operation
  expect(state.currentRun.value?.id).toBe(other.id)
  expect(context.push).not.toHaveBeenCalled()
})

it('普通活动的迟到回执不会把已返回列表的页面拉回旧任务', async () => {
  context.route.query.task = run.id
  const active = { ...run, current_activity_id: run.id, activities: [{ id: run.id, status: 'pending', attempt: null }] } as LearningRun
  context.api.read.mockResolvedValue(active)
  const state = start()
  await state.load()
  let resolve!: (value: unknown) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const request = state.enter()
  delete context.route.query.task
  await nextTick()
  resolve({ run: active, content: { question_description: '旧题' }, hint: '旧提示' })
  await request
  expect(state.currentRun.value).toBeNull()
  expect(state.view.value).toBeNull()
  expect(state.hint.value).toBe('')
  expect(context.push).not.toHaveBeenCalled()
  expect(state.pending.value).toBeNull()
})

it('旧任务读取失败不会清空已经打开的新任务', async () => {
  context.route.query.task = run.id
  const state = start()
  let reject!: (error: unknown) => void
  context.api.read.mockImplementationOnce(() => new Promise((_done, fail) => { reject = fail }))
  const first = state.readCurrent()
  const other = { ...run, id: '22345678-1234-1234-1234-123456789012' }
  context.api.read.mockResolvedValue(other)
  context.route.query.task = other.id
  await nextTick()
  reject(new Error('旧请求失败'))
  await first
  expect(state.currentRun.value?.id).toBe(other.id)
  expect(state.error.value).toBe('')
})

it('同一任务的旧读取不能覆盖后返回的新版本', async () => {
  context.route.query.task = run.id
  const state = start()
  let resolve!: (value: LearningRun) => void
  context.api.read.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const first = state.readCurrent()
  context.api.read.mockResolvedValueOnce({ ...run, version: 9 })
  await state.readCurrent()
  resolve(run)
  await first
  expect(state.currentRun.value?.version).toBe(9)
})

it('组件卸载后迟到的创建结果不能触发导航，未确认请求仍可恢复', async () => {
  const state = start()
  let resolve!: (value: LearningRun) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const request = state.create('中序遍历', 1, true)
  scopes[0]!.stop()
  resolve(run)
  await request
  expect(context.push).not.toHaveBeenCalled()
  expect(state.currentRun.value).toBeNull()
  expect(data.has('learning-pending:v1:A')).toBe(true)
})

it('切换任务立即清空旧题、提示和错误，不等待新任务返回', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  state.hint.value = '旧题提示'
  state.error.value = '旧题错误'
  context.api.read.mockImplementationOnce(() => new Promise(() => {}))
  context.route.query.task = '22345678-1234-1234-1234-123456789012'
  expect(state.currentRun.value).toBeNull()
  expect(state.hint.value).toBe('')
  expect(state.error.value).toBe('')
})

it('辅导刷新只读持久结果，疑问和权限不混入普通提交', async () => {
  context.route.query.task = run.id
  const saved = { ...run, tutorings: [{ id: 'saved', status: 'completed', result: { text: '保存的提示' } }] } as unknown as LearningRun
  context.api.read.mockResolvedValue(saved)
  const state = start()
  await state.load()
  expect(state.currentRun.value?.tutorings?.[0]?.result?.text).toBe('保存的提示')
  expect(context.api.mutate).not.toHaveBeenCalled()
  context.api.mutate.mockResolvedValue({ run: saved })
  await state.tutor(run.id, 'attempts', 'hint', '  这一步如何思考？  ')
  expect(context.api.mutate.mock.calls[0][0]).toBe(`/learning/attempts/${run.id}/tutor`)
  expect(context.api.mutate.mock.calls[0][1]).toMatchObject({ request_kind: 'hint', student_question: '这一步如何思考？', expected_version: 7 })
})

it('辅导响应丢失沿用同一请求重试，不增加新交互', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce({ run })
  await state.tutor(run.id, 'activities', 'explanation', '解释规则')
  const original = context.api.mutate.mock.calls[0]
  await state.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
  expect(state.pending.value).toBeNull()
})

it('辅导迟到结果在切任务后不覆盖新活动', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  let resolve!: (value: unknown) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const operation = state.tutor(run.id, 'attempts', 'hint', '给一个方向')
  const other = { ...run, id: '87654321-1234-1234-1234-123456789012' }
  context.api.read.mockResolvedValue(other)
  context.route.query.task = other.id
  await nextTick()
  await state.readCurrent()
  resolve({ run })
  await operation
  expect(state.currentRun.value?.id).toBe(other.id)
})

it('刷新仅读取状态，不进入活动、不重放提交', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  expect(state.currentRun.value?.version).toBe(7)
  expect(context.api.mutate).not.toHaveBeenCalled()
  expect(state.view.value).toBeNull()
})

it('专题目录失败不阻断读取本人已有任务和列表', async () => {
  context.route.query.task = run.id
  context.api.catalogs.mockRejectedValueOnce(new Error('目录故障'))
  context.api.list.mockResolvedValueOnce([run])
  const state = start()
  await state.load()
  expect(state.currentRun.value?.id).toBe(run.id)
  expect(state.runs.value).toEqual([run])
  expect(state.catalogError.value).not.toBe('')
  expect(state.error.value).toBe('')
})

it('列表失败不阻断目录和指定任务，也不伪装为空列表成功', async () => {
  context.route.query.task = run.id
  context.api.list.mockRejectedValueOnce(new Error('列表故障'))
  const state = start()
  await state.load()
  expect(state.currentRun.value?.id).toBe(run.id)
  expect(state.listError.value).not.toBe('')
  expect(state.catalogError.value).toBe('')
})

it('目录仍在加载时已经读到的任务可以继续操作', async () => {
  context.route.query.task = run.id
  let resolve!: (value: unknown[]) => void
  context.api.catalogs.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  context.api.mutate.mockResolvedValueOnce({ ...run, version: 8, status: 'paused' })
  const state = start()
  const loading = state.load()
  await state.readCurrent()
  await state.control('pause')
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  resolve([])
  await loading
  expect(state.currentRun.value?.version).toBe(8)
})

it('刷新后可以只读查看已保存作答和解析，不进入活动或重新判分', async () => {
  context.route.query.task = run.id
  const saved = { ...run, activities: [{ id: run.id, attempt: { id: run.id, answer_saved: true } }] } as LearningRun
  context.api.read.mockResolvedValue(saved)
  const receipt = { id: run.id, answer_saved: true, correct: false, effects: { mastery: 'pending' } }
  context.api.result.mockResolvedValue({ run: saved, receipt, explanation: '已保存的解析' })
  const state = start()
  await state.load()
  await state.readResult(run.id)
  expect(context.api.result).toHaveBeenCalledWith(run.id)
  expect(context.api.mutate).not.toHaveBeenCalled()
  expect(state.lastResult.value).toEqual({ receipt, explanation: '已保存的解析' })
})

it('查看解析期间切换任务，旧解析不能出现在新任务中', async () => {
  context.route.query.task = run.id
  const saved = { ...run, activities: [{ id: run.id, attempt: { id: run.id, answer_saved: true } }] } as LearningRun
  context.api.read.mockResolvedValue(saved)
  const state = start()
  await state.load()
  let resolve!: (value: unknown) => void
  context.api.result.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const request = state.readResult(run.id)
  context.api.read.mockResolvedValue({ ...run, id: '22345678-1234-1234-1234-123456789012' })
  context.route.query.task = '22345678-1234-1234-1234-123456789012'
  expect(state.resultLoading.value).toBe(false)
  resolve({ run: saved, receipt: { id: run.id }, explanation: '旧任务解析' })
  await request
  expect(state.lastResult.value).toBeNull()
  expect(context.push).not.toHaveBeenCalled()
})

it('未提交或不属于当前任务的尝试不请求解析', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  await state.readResult(run.id)
  expect(context.api.result).not.toHaveBeenCalled()
})

it('丢失回执后保留同一请求，刷新需手动重试', async () => {
  context.api.mutate.mockRejectedValueOnce(new Error('网络中断')).mockResolvedValueOnce(run)
  const state = start()
  await state.create('中序遍历', 1, true)
  const original = context.api.mutate.mock.calls[0]
  expect(state.pending.value).not.toBeNull()
  const restored = start()
  await restored.load()
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
  expect(restored.pending.value).toBeNull()
})

it('版本冲突丢弃未执行请求并读回服务端', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockRejectedValueOnce({ response: { status: 409, data: { detail: '任务已有更新' } } })
  await state.control('pause')
  expect(state.pending.value).toBeNull()
  expect(state.currentRun.value?.version).toBe(7)
  expect(context.api.read).toHaveBeenCalledTimes(2)
})

it('切号后旧请求即使返回也不能覆盖新账号', async () => {
  let resolve!: (value: LearningRun) => void
  context.api.mutate.mockImplementationOnce(() => new Promise<LearningRun>(done => { resolve = done }))
  const state = start()
  const pending = state.create('中序遍历', 1, true)
  context.auth.token = 'B'
  await nextTick()
  resolve(run)
  await pending
  expect(state.currentRun.value).toBeNull()
  expect(state.runs.value).toEqual([])
  expect(state.pending.value).toBeNull()
})

it('恢复仅请求已保存尝试的效果，不提交答案', async () => {
  const state = start()
  context.api.mutate.mockResolvedValue({ run, receipt: { status: 'synced', effects: {} } })
  await state.recover(run.id)
  expect(context.api.mutate).toHaveBeenCalledWith(`/learning/attempts/${run.id}/recover`, {})
})

it('篡改本机重试地址不能触发外部请求', async () => {
  data.set('learning-pending:v1:A', JSON.stringify({ path: 'https://other.invalid/learning/runs', body: {} }))
  const state = start()
  await state.retry()
  expect(state.pending.value).toBeNull()
  expect(context.api.mutate).not.toHaveBeenCalled()
})

it.each(['diagnose', 'tutor'] as const)('%s回执丢失沿用同一请求，刷新只读保存结果', async (kind) => {
  context.route.query.task = run.id
  const field = kind === 'diagnose' ? 'diagnoses' : 'tutorings'
  const saved = { ...run, [field]: [{ id: kind, attempt_id: run.id, status: 'completed' }] }
  context.api.read.mockResolvedValue(saved)
  context.api.mutate.mockRejectedValueOnce(new Error('回执丢失')).mockResolvedValueOnce({ run: saved })
  const state = start()
  await state.load()
  expect(state.currentRun.value?.[field]).toEqual(saved[field])
  expect(context.api.mutate).not.toHaveBeenCalled()
  await (kind === 'diagnose' ? state.diagnose(run.id) : state.tutor(run.id, 'attempts', 'hint', '请提示'))
  const first = context.api.mutate.mock.calls[0]
  const restored = start()
  await restored.load()
  expect(context.api.mutate).toHaveBeenCalledTimes(1)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(first)
  expect(restored.currentRun.value?.[field]).toEqual(saved[field])
})

it.each(['diagnose', 'tutor'] as const)('%s过程中切换任务不回跳旧任务', async (kind) => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  let resolve!: (value: { run: LearningRun }) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const request = (kind === 'diagnose' ? state.diagnose(run.id) : state.tutor(run.id, 'attempts', 'hint', '请提示'))
  const other = { ...run, id: '22345678-1234-1234-1234-123456789012' }
  context.api.read.mockResolvedValue(other)
  context.route.query.task = other.id
  await nextTick()
  resolve({ run })
  await request
  expect(state.currentRun.value?.id).toBe(other.id)
  expect(context.push).not.toHaveBeenCalled()
})

it('辅导生成中切账号丢弃旧结果及原账号重试状态', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  let resolve!: (value: { run: LearningRun }) => void
  context.api.mutate.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  const request = state.tutor(run.id, 'attempts', 'hint', '请提示')
  context.api.read.mockResolvedValue({ ...run, id: '22345678-1234-1234-1234-123456789012' })
  context.auth.token = 'B'
  await nextTick()
  resolve({ run })
  await request
  expect(state.currentRun.value?.id).not.toBe(run.id)
  expect(state.pending.value).toBeNull()
  expect(context.push).not.toHaveBeenCalled()
})

it.each(['diagnose', 'tutor'] as const)('%s旧任务延迟错误不覆盖新任务', async (kind) => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  let reject!: (error: unknown) => void
  context.api.mutate.mockImplementationOnce(() => new Promise((_done, fail) => { reject = fail }))
  const request = (kind === 'diagnose' ? state.diagnose(run.id) : state.tutor(run.id, 'attempts', 'hint', '请提示'))
  const other = { ...run, id: '22345678-1234-1234-1234-123456789012' }
  context.api.read.mockResolvedValue(other)
  context.route.query.task = other.id
  await nextTick()
  reject({ response: { status: 409, data: { detail: '旧任务诊断证据已变化' } } })
  await request
  expect(state.error.value).toBe('')
  expect(state.pending.value).toBeNull()
  expect(state.currentRun.value?.id).toBe(other.id)
})


it('补习确认的响应丢失后沿用同一个请求重试', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockRejectedValueOnce(new Error('响应丢失')).mockResolvedValueOnce(run)
  await state.adjust(run.id, 'fixture:proposal', 'confirm')
  const operation = state.pending.value
  expect(operation?.path).toContain('/adjustments/')
  await state.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(context.api.mutate.mock.calls[0])
  expect(state.pending.value).toBeNull()
})

it('只读轮询已保存的受阻待办，终态后停止', async () => {
  vi.useFakeTimers()
  try {
    context.route.query.task = run.id
    context.api.read.mockResolvedValue({ ...run, decisions: [{ id: run.id, status: 'queued' }] })
    const state = start()
    await state.load()
    context.api.read.mockResolvedValue({ ...run, decisions: [{ id: run.id, status: 'completed' }] })
    await vi.advanceTimersByTimeAsync(2500)
    expect(context.api.read).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(10000)
    expect(context.api.read).toHaveBeenCalledTimes(2)
    expect(context.api.mutate).not.toHaveBeenCalled()
  } finally { vi.useRealTimers() }
})

it('补充来源只随讲解请求启用，提示保持原权限', async () => {
  context.route.query.task = run.id
  const state = start()
  await state.load()
  context.api.mutate.mockResolvedValue(run)
  await state.tutor(run.id, 'activities', 'explanation', '还有其他判据吗？', true)
  expect(context.api.mutate.mock.calls[0]?.[1]).toMatchObject({ knowledge_scope: 'related_sources' })
  await state.tutor(run.id, 'attempts', 'hint', '请提示', true)
  expect(context.api.mutate.mock.calls[1]?.[1]).toMatchObject({ knowledge_scope: 'current_material' })
})

it('离页时等待中的轮询读取不能复活定时器', async () => {
  vi.useFakeTimers()
  try {
    context.route.query.task = run.id
    const queued = { ...run, decisions: [{ id: run.id, status: 'queued' }] }
    context.api.read.mockResolvedValue(queued)
    const state = start()
    await state.load()
    let resolve!: (value: unknown) => void
    context.api.read.mockImplementationOnce(() => new Promise(done => { resolve = done }))
    await vi.advanceTimersByTimeAsync(2500)
    scopes[0].stop()
    resolve(queued)
    await vi.advanceTimersByTimeAsync(10000)
    expect(context.api.read).toHaveBeenCalledTimes(2)
    expect(vi.getTimerCount()).toBe(0)
  } finally { vi.useRealTimers() }
})


it('技能树来源的未确认创建完整恢复重放，完成后不会调用卡点解决', async () => {
  const state = start()
  const source = { kind: 'skill_tree' as const, graph_id: 6, target_uid: 'goal-uid', node_uid: 'node-uid', version: 'sha256:' + 'b'.repeat(64) }
  context.api.mutate.mockRejectedValueOnce(new Error('响应未知')).mockResolvedValueOnce(run)
  await state.create('栈', 1, true, 'stack.lifo', source)
  const original = context.api.mutate.mock.calls[0]
  const restored = start()
  expect(restored.pending.value?.body.source).toEqual(source)
  await restored.retry()
  expect(context.api.mutate.mock.calls[1]).toEqual(original)
  restored.currentRun.value = { ...run, status: 'completed', source: { ...source, can_resolve: true } } as LearningRun
  await restored.resolveSource()
  expect(context.api.mutate).toHaveBeenCalledTimes(2)
})
