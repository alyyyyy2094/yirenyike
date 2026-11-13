import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, reactive, ref, type EffectScope } from 'vue'
import { useLearningGoal } from '../useLearningGoal'

const context = vi.hoisted(() => ({
  auth: { token: 'A' }, understand: vi.fn(), resolve: vi.fn(), resolveTarget: vi.fn(),
  startGoalSession: vi.fn(), messageGoalSession: vi.fn(), readGoalSession: vi.fn(),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/utils/accountSession', () => ({
  accountStorageKey: (prefix: string) => context.auth.token ? `${prefix}:student:${context.auth.token === 'A' ? 1 : 2}` : null,
}))
vi.mock('@/api/learningRuns', () => ({ goalRequestId: () => crypto.randomUUID(), learningRunsApi: {
  understand: context.understand, resolve: context.resolve, resolveTarget: context.resolveTarget,
  startGoalSession: context.startGoalSession, messageGoalSession: context.messageGoalSession,
  readGoalSession: context.readGoalSession,
} }))
let scope: EffectScope
const memoryStorage = new Map<string, string>()
beforeEach(() => {
  memoryStorage.clear()
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => memoryStorage.get(key) ?? null,
    setItem: (key: string, value: string) => { memoryStorage.set(key, value) },
    removeItem: (key: string) => { memoryStorage.delete(key) },
    clear: () => memoryStorage.clear(),
  })
  context.understand.mockReset()
  context.resolve.mockReset()
  context.resolveTarget.mockReset()
  context.startGoalSession.mockReset()
  context.messageGoalSession.mockReset()
  context.readGoalSession.mockReset()
  sessionStorage.clear()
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

it('首次目标请求超时后刷新，重试复用请求标识和原话', async () => {
  const first = setup()
  context.startGoalSession.mockRejectedValue(new Error('timeout'))
  await first.state.startSession()
  const request = context.startGoalSession.mock.calls[0][0]
  scope.stop()
  scope = effectScope()
  const second = setup()
  second.goal.value = ''
  await second.state.restoreSession()
  expect(second.goal.value).toBe(first.goal.value)
  await second.state.startSession()
  expect(context.startGoalSession.mock.calls[1][0]).toEqual(request)
})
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

it('动作不具体时保留唯一审核动作候选并自动选中，仍需确认', async () => {
  const { state } = setup()
  const binaryTarget = {
    ...generalTarget,
    status: 'needs_clarification',
    message: '请补充具体动作；当前审核动作：判断折半查找失败时 low/high 的退出边界。',
    reasons: ['action_required'],
    candidates: [{
      ...generalTarget.candidates[0],
      capability_id: 'search.binary_exit',
      node_uid: 'uid-binary',
      node_name: '折半查找',
      section_uid: 'section-72',
      section_name: '7.2 线性表上的查找',
      action: '判断折半查找失败时 low/high 的退出边界',
      method: '闭区间 low<=high 循环，退出时 low>high',
    }],
  }
  context.understand.mockResolvedValue({ ...understood, object: '折半查找', action: '复习' })
  context.resolveTarget.mockResolvedValue(binaryTarget)
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification', choices: [] })
  await state.resolve()
  expect(state.targetResolution.value?.status).toBe('needs_clarification')
  expect(state.targetCandidates.value.map(item => item.node_uid)).toEqual(['uid-binary'])
  expect(state.selectedTargetUid.value).toBe('uid-binary')
  expect(state.selectedTarget.value?.action).toContain('low/high')
  expect(state.targetConfirmed.value).toBe(false)
})

it('歧义目标展示小节选项，选择后重新解析为具体目标', async () => {
  const { state } = setup()
  const ambiguous = {
    status: 'needs_clarification', message: '该知识点在多个小节出现，请确认要学习的小节。',
    candidates: [], section_options: [
      { section_uid: 'u-31', section_name: '3.1 栈的定义与实现' },
      { section_uid: 'u-34', section_name: '3.4 栈与队列的比较' },
      { section_uid: 'u-35', section_name: '3.5 队列与栈的综合应用' },
    ], reasons: ['section_ambiguous'], near_miss: [],
  }
  context.understand.mockResolvedValue({ ...understood, object: '栈', action: '学习' })
  context.resolveTarget.mockResolvedValueOnce(ambiguous)
  context.resolve.mockResolvedValue({ ...result, status: 'needs_clarification', choices: [] })
  await state.resolve()
  expect(state.sectionOptions.value.map(item => item.section_uid)).toEqual(['u-31', 'u-34', 'u-35'])
  expect(state.targetResolution.value?.status).toBe('needs_clarification')

  context.resolveTarget.mockResolvedValueOnce({
    ...generalTarget,
    candidates: [{ ...generalTarget.candidates[0], node_uid: 'u-31', node_name: '3.1 栈的定义与实现', section_name: '3.1 栈的定义与实现' }],
  })
  await state.selectSection('u-31')
  expect(state.targetResolution.value?.status).toBe('resolved')
  expect(state.selectedTargetUid.value).toBe('u-31')
  expect(state.sectionOptions.value).toEqual([])
  expect(context.resolveTarget).toHaveBeenLastCalledWith(expect.objectContaining({ node_uid: 'u-31', goal: '栈的入栈出栈' }))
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

const clarifySession = {
  id: 'session-1', status: 'clarify', original_goal: '栈的入栈出栈', object: '栈', action: '',
  constraints: [], uncovered: [], question: '你是要学习栈的定义，还是练习入栈出栈顺序？',
  turns: [], remaining_turns: 5,
  audit: { request_id: 'session-1', guard: 'passed', fallback: 'none', model: 'fixture', inventory_ok: true,
    inventory: [], original_summary: null, original_uncovered: [], added: [] },
  model: 'fixture', message: '需要再确认一次学习范围。',
}

it('目标澄清会话在 clarify 时不解析目标，回答后进入解析', async () => {
  const { state } = setup()
  context.startGoalSession.mockResolvedValue(clarifySession)
  context.messageGoalSession.mockResolvedValue({
    ...clarifySession, status: 'intent', object: '栈的入栈出栈', action: '手推入栈出栈', question: '',
  })
  context.resolve.mockResolvedValue(result)
  await state.startSession()
  expect(state.goalSession.value?.status).toBe('clarify')
  expect(state.understanding.value?.status).toBe('clarify')
  expect(context.resolve).not.toHaveBeenCalled()
  expect(context.resolveTarget).not.toHaveBeenCalled()
  state.clarificationAnswer.value = '先手推入栈出栈'
  await state.clarify()
  expect(state.goalSession.value?.status).toBe('intent')
  expect(context.resolve).toHaveBeenCalledTimes(1)
})

const chapterScope = {
  status: 'resolved', kind: 'chapter', section_uid: null, section_name: null,
  chapter_uid: 'u-6', chapter_name: '第6章 图', options: [], reason: 'chapter_marker',
  message: '已识别为整章目标。',
}
const courseScope = {
  status: 'resolved', kind: 'course', section_uid: null, section_name: null,
  chapter_uid: null, chapter_name: null, options: [], reason: 'course_marker',
  message: '已识别为整门课目标。',
}

it('章节目标不再落到单个知识点，直接暴露路线范围', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, object: '图', action: '复习', scope: chapterScope })
  await state.resolve()
  expect(state.goalScope.value?.kind).toBe('chapter')
  expect(state.targetResolution.value).toBeNull()
  expect(state.resolution.value).toBeNull()
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(context.resolve).not.toHaveBeenCalled()
})

it('整门课目标不调用目标解析，保留课程范围', async () => {
  const { state } = setup()
  context.understand.mockResolvedValue({ ...understood, object: '数据结构', action: '复习', scope: courseScope })
  await state.resolve()
  expect(state.goalScope.value?.kind).toBe('course')
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(context.resolve).not.toHaveBeenCalled()
  expect(state.understanding.value?.scope?.reason).toBe('course_marker')
})

it('多章目标保留章节集合并跳过单节解析', async () => {
  const { state } = setup()
  const multiScope = {
    ...chapterScope, kind: 'chapters', chapter_uid: null, chapter_name: null,
    options: [
      { kind: 'chapter', uid: 'u-3', name: '第3章 栈和队列' },
      { kind: 'chapter', uid: 'u-6', name: '第6章 图' },
    ],
    message: '已识别为多章目标。',
  }
  context.understand.mockResolvedValue({ ...understood, object: '栈和图', action: '复习', scope: multiScope })
  await state.resolve()
  expect(state.goalScope.value?.kind).toBe('chapters')
  expect(state.goalScope.value?.options.map(item => item.uid)).toEqual(['u-3', 'u-6'])
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(context.resolve).not.toHaveBeenCalled()
})

it('顺序小节目标保留步骤并跳过单节解析', async () => {
  const { state } = setup()
  const sectionScope = {
    ...chapterScope, kind: 'sections', chapter_uid: null, chapter_name: null,
    options: [
      { kind: 'section', uid: 'u-6.2', name: '6.2 图的存储结构' },
      { kind: 'section', uid: 'u-6.1', name: '6.1 图的定义与基本术语' },
    ],
    message: '已识别为顺序小节目标。',
  }
  context.understand.mockResolvedValue({ ...understood, object: '图的存储与定义', action: '学习', scope: sectionScope })
  await state.resolve()
  expect(state.goalScope.value?.kind).toBe('sections')
  expect(state.goalScope.value?.options.map(item => item.uid)).toEqual(['u-6.2', 'u-6.1'])
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(context.resolve).not.toHaveBeenCalled()
})

it('修改目标清掉草案并回填原话', () => {
  const { state, goal } = setup()
  state.goalSession.value = { id: 'session', original_goal: '栈的入栈出栈' } as never
  state.understanding.value = understood as never
  state.editGoal('栈的入栈出栈')
  expect(state.goalSession.value).toBeNull()
  expect(state.understanding.value).toBeNull()
  expect(goal.value).toBe('栈的入栈出栈')
})

it('刷新恢复会话时保留范围并跳过单节解析', async () => {
  sessionStorage.setItem('goal-session:A:1', JSON.stringify({
    id: 'session-course', goal: '复习完整本数据结构', course_id: 1,
  }))
  context.readGoalSession.mockResolvedValue({
    ...clarifySession, id: 'session-course', status: 'intent', object: '数据结构',
    action: '复习', scope: courseScope, question: '',
  })
  const { state, goal } = setup()
  goal.value = '复习完整本数据结构'
  await state.restoreSession()
  expect(state.goalScope.value?.kind).toBe('course')
  expect(context.resolveTarget).not.toHaveBeenCalled()
  expect(context.resolve).not.toHaveBeenCalled()
})

it('刷新后按本人课程会话恢复追问', async () => {
  sessionStorage.setItem('goal-session:A:1', JSON.stringify({
    id: 'session-1', goal: '栈的入栈出栈', course_id: 1,
  }))
  context.readGoalSession.mockResolvedValue(clarifySession)
  const { state, goal } = setup()
  await state.restoreSession()
  expect(goal.value).toBe('')
  expect(state.goalSession.value?.original_goal).toBe('栈的入栈出栈')
  expect(state.goalSession.value?.id).toBe('session-1')
  expect(state.understanding.value?.status).toBe('clarify')
})

it('账号资料未加载时仍可恢复旧版按账号 ID 保存的会话', async () => {
  sessionStorage.setItem('goal-session:1:1', JSON.stringify({ id: 'session-1', goal: '栈的入栈出栈' }))
  context.readGoalSession.mockResolvedValue(clarifySession)
  const { state } = setup()
  await state.restoreSession()
  expect(state.goalSession.value?.id).toBe('session-1')
  expect(sessionStorage.getItem('goal-session:1:student:1')).toContain('session-1')
})

it.each(['改目标', '换课程', '切号', '离页'])('恢复旧会话时%s，迟到的追问不回填', async change => {
  sessionStorage.setItem('goal-session:A:1', JSON.stringify({ id: 'session-1', goal: '栈的入栈出栈' }))
  let finish!: (session: typeof clarifySession) => void
  context.readGoalSession.mockImplementation(() => new Promise(resolve => { finish = resolve }))
  const { state, goal, course } = setup()
  const pending = state.restoreSession()
  if (change === '改目标') goal.value = '二叉树遍历'
  if (change === '换课程') course.value = 2
  if (change === '切号') context.auth.token = 'B'
  if (change === '离页') scope.stop()
  finish(clarifySession)
  await pending
  expect(state.goalSession.value).toBeNull()
  expect(state.understanding.value).toBeNull()
  if (change === '改目标') expect(goal.value).toBe('二叉树遍历')
})
