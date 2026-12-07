import { effectScope, ref } from 'vue'
import { beforeEach, expect, it, vi } from 'vitest'
import { sendQuickMessage } from '@/api/ai'
import type { Question } from '@/api/practice'
import { fetchQuestionAnalysis, type QuestionAnalysisResult } from '@/api/questionAnalysis'
import { usePracticeAsk } from '../usePracticeAsk'

vi.mock('vue', async (importOriginal) => ({
  ...await importOriginal<typeof import('vue')>(),
  onMounted: vi.fn(),
}))
vi.mock('element-plus', () => ({ ElMessage: { error: vi.fn(), warning: vi.fn() } }))
vi.mock('@/api/ai', () => ({ sendQuickMessage: vi.fn(), sendGuidedHint: vi.fn() }))
vi.mock('@/api/consolidation', () => ({ fetchPreferences: vi.fn() }))
vi.mock('@/api/questionAnalysis', () => ({ fetchQuestionAnalysis: vi.fn() }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: null }) }))

beforeEach(() => vi.resetAllMocks())

function setup() {
  const scope = effectScope()
  const questionId = ref(1)
  const ask = scope.run(() => usePracticeAsk({
    question: () => ({ question_id: questionId.value, question_description: '题干' } as Question),
    submitted: () => true,
    hasRecord: () => true,
    submittedAnswer: () => 'A',
  }))!
  return { scope, questionId, ask }
}

function analysis(questionId: number): QuestionAnalysisResult {
  return {
    question_id: questionId, course_id: null, course_name: null, kg_node_name: null,
    status: 'ok', error: null, error_message: null, analysis: null,
  }
}

it('切题后上一题晚到的 AI 分析不覆盖新题', async () => {
  const { scope, questionId, ask } = setup()
  let finishOld!: (result: QuestionAnalysisResult) => void
  vi.mocked(fetchQuestionAnalysis)
    .mockReturnValueOnce(new Promise(resolve => { finishOld = resolve }))
    .mockResolvedValueOnce(analysis(2))

  try {
    const oldRequest = ask.triggerAiAnalysis()
    questionId.value = 2
    ask.resetAsk()
    await ask.triggerAiAnalysis()
    finishOld(analysis(1))
    await oldRequest

    expect(ask.aiAnalysis.value?.question_id).toBe(2)
  } finally {
    scope.stop()
  }
})

it('上一题的流结束时，新题的问答仍保持加载', async () => {
  const { scope, questionId, ask } = setup()
  const finish: Array<() => void> = []
  vi.mocked(sendQuickMessage).mockImplementation((_message, _history, _chunk, onDone) =>
    new Promise(resolve => finish.push(() => { onDone(); resolve() })),
  )

  try {
    ask.askInput.value = '第一题的提问'
    const oldRequest = ask.sendAsk()
    await vi.waitFor(() => expect(finish).toHaveLength(1))

    questionId.value = 2
    ask.resetAsk()
    ask.askInput.value = '第二题的提问'
    const currentRequest = ask.sendAsk()
    await vi.waitFor(() => expect(finish).toHaveLength(2))

    finish[0]()
    await oldRequest
    expect(ask.askRunning.value).toBe(true)
    finish[1]()
    await currentRequest
    expect(ask.askRunning.value).toBe(false)
  } finally {
    scope.stop()
  }
})
