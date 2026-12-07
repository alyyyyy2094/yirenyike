import { nextTick, onMounted, onScopeDispose, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { Question } from '@/api/practice'
import {
  fetchQuestionAnalysis,
  type QuestionAnalysisResult,
} from '@/api/questionAnalysis'
import {
  sendGuidedHint,
  sendQuickMessage,
  type ChatHistoryItem,
  type GuidedHintMeta,
} from '@/api/ai'
import { fetchPreferences } from '@/api/consolidation'
import { useAuthStore } from '@/stores/auth'

export interface PracticeAskSnapshot {
  kgId?: number
  nodeName: string
  questionContext: string
  history: { role: 'user' | 'assistant'; content: string }[]
}

interface PracticeAskOptions {
  question: () => Question | null
  submitted: () => boolean
  hasRecord: () => boolean
  submittedAnswer: () => string
}

interface AskMsg extends ChatHistoryItem {
  streaming?: boolean
  meta?: GuidedHintMeta
}

/**
 * 练习页的题目问答、提示阶梯和 AI 剖析。
 *
 * 所有题目上下文、判分状态和答案注入都由后端按 question_id 判定；
 * 前端只维护会话展示、引导级别和“是否看过讲解”的过程信号。
 */
export function usePracticeAsk(options: PracticeAskOptions) {
  const authStore = useAuthStore()
  const askMessages = ref<AskMsg[]>([])
  const askInput = ref('')
  const askRunning = ref(false)
  const askLogEl = ref<HTMLElement | null>(null)
  const guidedOn = ref(false)
  let guidedManuallySet = false
  const guidedLevel = ref(0)
  const usedLecture = ref(false)
  const aiAnalysis = ref<QuestionAnalysisResult | null>(null)
  const aiLoading = ref(false)
  const showAiAnalysis = ref(false)
  let questionVersion = 0
  onScopeDispose(() => { questionVersion += 1 })

  function askContextPrefix(): string {
    const q = options.question()
    if (!q) return ''
    const opts = ['single_choice', 'choice', 'multiple_choice'].includes(q.question_type)
      && typeof q.question_options === 'object' && q.question_options
      ? Object.entries(q.question_options as Record<string, string>).map(([k, v]) => `${k}. ${v}`).join(' ')
      : ''
    const parts = [`【题目】${q.question_description}`]
    if (opts) parts.push(`【选项】${opts}`)
    if (options.submitted() && options.hasRecord()) {
      parts.push(`【我的作答】${options.submittedAnswer() || '（空）'}（已提交判分）`)
    }
    return parts.join('\n')
  }

  function scrollAskLog() {
    void nextTick(() => {
      const log = askLogEl.value
      const panel = log?.parentElement
      const last = log?.lastElementChild
      if (panel && last) {
        panel.scrollTop += last.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom + 12
      }
    })
  }

  async function sendAsk() {
    const text = askInput.value.trim()
    if (!text || askRunning.value || !options.question()) return
    const version = questionVersion
    const questionId = options.question()!.question_id
    askInput.value = ''
    askRunning.value = true
    askMessages.value.push({ role: 'user', content: text })
    const reply = reactive<AskMsg>({ role: 'assistant', content: '', streaming: true })
    askMessages.value.push(reply)
    await nextTick()
    if (version !== questionVersion) return
    scrollAskLog()
    const message = `${askContextPrefix()}\n【我的问题】${text}`
    const history: ChatHistoryItem[] = askMessages.value
      .filter(m => !m.streaming)
      .slice(-8)
      .map(m => ({ role: m.role, content: m.content }))
    try {
      await sendQuickMessage(
        message,
        history.slice(0, -1),
        (chunk) => {
          if (version !== questionVersion) return
          reply.content += chunk.content || ''
          scrollAskLog()
        },
        () => {
          if (version !== questionVersion) return
          reply.streaming = false
          askRunning.value = false
        },
        (err) => {
          if (version !== questionVersion) return
          reply.streaming = false
          if (!reply.content) reply.content = `（AI 暂时不可用：${err.message}）`
          askRunning.value = false
        },
        { questionId },
      )
    } catch {
      if (version !== questionVersion) return
      reply.streaming = false
      askRunning.value = false
    }
  }

  function setGuidedMode(value: boolean) {
    guidedManuallySet = true
    guidedOn.value = value
  }

  async function requestGuided(level: number, unveil = false) {
    if (!options.question() || askRunning.value) return
    const version = questionVersion
    const repeat = !unveil && guidedLevel.value >= level
    guidedLevel.value = unveil ? guidedLevel.value : Math.max(guidedLevel.value, level)
    if (unveil) usedLecture.value = true
    askRunning.value = true
    const label = unveil ? '看讲解' : `提示 ${level}/3${repeat ? '（换个角度）' : ''}`
    askMessages.value.push({ role: 'user', content: `【${label}】` })
    const reply = reactive<AskMsg>({ role: 'assistant', content: '', streaming: true })
    askMessages.value.push(reply)
    await nextTick()
    if (version !== questionVersion) return
    scrollAskLog()
    try {
      await sendGuidedHint(
        options.question()!.question_id,
        { level, unveil, repeat, studentAnswer: options.submittedAnswer() || undefined },
        (meta) => { if (version === questionVersion) reply.meta = meta },
        (chunk) => {
          if (version !== questionVersion) return
          reply.content += chunk.content || ''
          scrollAskLog()
        },
        () => {
          if (version !== questionVersion) return
          reply.streaming = false
          askRunning.value = false
        },
        (err) => {
          if (version !== questionVersion) return
          reply.streaming = false
          reply.content += `${reply.content ? '\n' : ''}（${err.message}）`
          askRunning.value = false
        },
      )
    } catch {
      if (version !== questionVersion) return
      reply.streaming = false
      askRunning.value = false
    }
  }

  async function triggerAiAnalysis() {
    const question = options.question()
    if (!question || aiLoading.value) return
    const version = questionVersion
    aiLoading.value = true
    showAiAnalysis.value = true
    aiAnalysis.value = null
    try {
      const stuId = authStore.user?.id
      const result = await fetchQuestionAnalysis(
        question.question_id,
        options.submittedAnswer() || undefined,
        stuId,
      )
      if (version !== questionVersion) return
      aiAnalysis.value = result
      if (result.status === 'db_error') {
        ElMessage.error(result.error_message || 'AI 分析服务异常，请稍后重试')
      } else if (result.status === 'no_data') {
        ElMessage.warning(result.error_message || '题目数据不存在，无法分析')
      }
    } catch (error) {
      if (version !== questionVersion) return
      console.error('获取 AI 分析失败:', error)
      aiAnalysis.value = null
      ElMessage.error('获取 AI 分析失败，请稍后重试')
    } finally {
      if (version === questionVersion) aiLoading.value = false
    }
  }

  function captureAskSnapshot(): PracticeAskSnapshot | null {
    const msgs = askMessages.value
    if (!msgs.some(m => m.role === 'user' && m.content.trim())) return null
    if (msgs.some(m => m.streaming)) return null
    const q = options.question()
    if (!q) return null
    return {
      kgId: q.kg_id ?? undefined,
      nodeName: q.kg_node_name || '',
      questionContext: askContextPrefix(),
      history: msgs.map(m => ({ role: m.role, content: m.content })),
    }
  }

  function resetAsk() {
    questionVersion += 1
    askMessages.value = []
    askInput.value = ''
    askRunning.value = false
    guidedLevel.value = 0
    usedLecture.value = false
    aiAnalysis.value = null
    aiLoading.value = false
    showAiAnalysis.value = false
  }

  onMounted(() => {
    const preferenceToken = authStore.token
    fetchPreferences()
      .then(pref => {
        if (!guidedManuallySet && preferenceToken === authStore.token) {
          guidedOn.value = pref.personalization && pref.strictness === 'socratic'
        }
      })
      .catch(() => { /* 读取失败保留普通初值或学生手动选择 */ })
  })

  return {
    askMessages,
    askInput,
    askRunning,
    askLogEl,
    guidedOn,
    guidedLevel,
    usedLecture,
    aiAnalysis,
    aiLoading,
    showAiAnalysis,
    askContextPrefix,
    scrollAskLog,
    sendAsk,
    setGuidedMode,
    requestGuided,
    triggerAiAnalysis,
    captureAskSnapshot,
    resetAsk,
  }
}
