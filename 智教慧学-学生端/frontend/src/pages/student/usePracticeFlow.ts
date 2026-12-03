import { computed, ref, type Ref } from 'vue'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchNextQuestion, skipQuestion, type Question } from '@/api/practice'
import { parseRound, rememberQuestion, roundKey, type PracticeRound } from '@/utils/practiceRound'

interface PracticeFlowOptions {
  route: RouteLocationNormalizedLoaded
  userId: () => number
  skillGoal: () => boolean
  questions: Ref<Question[]>
  currentIndex: Ref<number>
  currentQuestion: () => Question | null
  submitting: Ref<boolean>
  captureAskForStuck: () => void
  resetAnswer: () => void
}

/**
 * 刷题流：按章节/试卷范围抽未做、错题和跳过题。
 *
 * 轮次只存在 sessionStorage；抽题、跳过沉底和相似题都走原练习 API，
 * 不改变判分、掌握度或复习账本。
 */
export function usePracticeFlow(options: PracticeFlowOptions) {
  const isFlowMode = computed(() => options.route.query.mode === 'flow')
  const flowNames = ref<string[]>([])
  const flowPaperId = ref<number | undefined>(undefined)
  const flowStats = ref<{
    total: number
    untouched: number
    wrong: number
    skipped: number
    done_right: number
    served_tier: string
  } | null>(null)
  const flowLoading = ref(false)
  const flowExhausted = ref(false)
  const flowLoadError = ref(false)
  const flowRound = ref<PracticeRound>({ seen: [], skipped: [] })
  const showKnowledge = ref(false)
  let loadedRoundKey = ''

  const activeRoundKey = () => roundKey(
    options.userId(),
    Number(options.route.query.module),
    flowNames.value,
    flowPaperId.value,
  )

  function saveRound() {
    try {
      sessionStorage.setItem(activeRoundKey(), JSON.stringify(flowRound.value))
    } catch {
      /* 当前页面仍保留状态 */
    }
  }

  function restoreRound() {
    const key = activeRoundKey()
    if (key === loadedRoundKey) return
    loadedRoundKey = key
    try {
      flowRound.value = parseRound(sessionStorage.getItem(key))
    } catch {
      flowRound.value = parseRound(null)
    }
  }

  const flowScopeLabel = computed(() =>
    flowPaperId.value != null ? '试卷模块' : (flowNames.value.length ? '章节模块' : '全课程')
  )

  function setFlowScope() {
    flowNames.value = (options.route.query.names as string || '')
      .split(',').map(s => s.trim()).filter(Boolean)
    const paperStr = options.route.query.paper as string | undefined
    flowPaperId.value = paperStr ? parseInt(paperStr, 10) : undefined
    flowLoadError.value = false
  }

  async function loadFlowQuestion(excludeId?: number) {
    if (flowLoading.value || options.submitting.value) return
    const courseId = Number(options.route.query.module)
    if (!courseId) return
    restoreRound()
    const requestRoundKey = activeRoundKey()
    flowLoading.value = true
    try {
      if (flowRound.value.seen.length >= 1000) {
        options.questions.value = []
        flowExhausted.value = true
        ElMessage.info('本轮已达到1000题，可主动重新开始本轮')
        return
      }
      const resp = await fetchNextQuestion(
        courseId,
        flowNames.value,
        excludeId,
        flowPaperId.value,
        flowRound.value.seen,
        options.skillGoal(),
      )
      if (requestRoundKey !== activeRoundKey()) return
      flowStats.value = resp.stats
      if (!resp.question) {
        flowExhausted.value = true
        flowLoadError.value = false
        options.questions.value = []
        ElMessage.info(resp.reason_code === 'session_exhausted' ? '本轮题目已看完，跳过题可稍后回看' : '本范围没有可抽题')
        return
      }
      flowExhausted.value = false
      flowLoadError.value = false
      // 换题前提炼卡点候选：快照必须使用旧题身份，随后 resetAnswer 清空会话。
      options.captureAskForStuck()
      options.questions.value = [resp.question]
      flowRound.value = rememberQuestion(flowRound.value, resp.question.question_id)
      saveRound()
      options.currentIndex.value = 0
      options.resetAnswer()
      showKnowledge.value = false
      if (resp.stats.served_tier === 'wrong' && resp.stats.untouched === 0) {
        ElMessage.info('新题已抽完，正在重现错题——重做答对即退出错题池')
      } else if (resp.stats.served_tier === 'skipped') {
        ElMessage.info('新题与错题已抽完，本题是你之前跳过的')
      }
    } catch (e) {
      console.error('抽题失败:', e)
      if (requestRoundKey !== activeRoundKey()) return
      ElMessage.error('抽题失败，请重试')
      options.questions.value = []
      flowLoadError.value = true
    } finally {
      flowLoading.value = false
    }
  }

  async function skipFlowQuestion() {
    const question = options.currentQuestion()
    if (!question || flowLoading.value || options.submitting.value) return
    flowRound.value = rememberQuestion(flowRound.value, question.question_id, true)
    saveRound()
    const skipId = question.question_id
    try {
      await skipQuestion(skipId)
    } catch (e) {
      console.error('跳过落痕失败（不影响换题）:', e)
    }
    await loadFlowQuestion(skipId)
  }

  async function restartRound() {
    if (flowLoading.value) return
    flowRound.value = { seen: [], skipped: [] }
    saveRound()
    await loadFlowQuestion()
  }

  async function resumeSkipped() {
    if (flowLoading.value) return
    flowRound.value = {
      seen: flowRound.value.seen.filter(id => !flowRound.value.skipped.includes(id)),
      skipped: [],
    }
    saveRound()
    await loadFlowQuestion()
  }

  async function flowSimilar() {
    if (flowLoading.value || options.submitting.value) return
    const node = options.currentQuestion()?.kg_node_name
    if (!node) {
      ElMessage.warning('该题未挂接知识点，无法找相似题')
      return
    }
    const requestRoundKey = activeRoundKey()
    try {
      flowLoading.value = true
      const resp = await fetchNextQuestion(
        Number(options.route.query.module),
        [node],
        options.currentQuestion()?.question_id,
        flowPaperId.value,
        flowRound.value.seen,
        options.skillGoal(),
      )
      if (requestRoundKey !== activeRoundKey()) return
      if (!resp.question) {
        ElMessage.info(`「${node}」暂无本轮未看过的待做题`)
        return
      }
      options.captureAskForStuck()
      options.questions.value = [resp.question]
      flowRound.value = rememberQuestion(flowRound.value, resp.question.question_id)
      saveRound()
      options.currentIndex.value = 0
      options.resetAnswer()
      showKnowledge.value = true
      ElMessage.success(`已切换至「${node}」的另一道题`)
    } catch (e) {
      console.error('找相似题失败:', e)
      if (requestRoundKey !== activeRoundKey()) return
      ElMessage.error('找相似题失败')
    } finally {
      flowLoading.value = false
    }
  }

  async function refreshFlowStats() {
    const courseId = Number(options.route.query.module)
    if (!courseId) return
    try {
      const resp = await fetchNextQuestion(
        courseId,
        flowNames.value,
        options.currentQuestion()?.question_id,
        flowPaperId.value,
      )
      flowStats.value = resp.stats
    } catch {
      // 统计刷新失败不影响做题
    }
  }

  return {
    isFlowMode,
    flowNames,
    flowPaperId,
    flowStats,
    flowLoading,
    flowExhausted,
    flowLoadError,
    flowRound,
    showKnowledge,
    flowScopeLabel,
    setFlowScope,
    loadFlowQuestion,
    skipFlowQuestion,
    restartRound,
    resumeSkipped,
    flowSimilar,
    refreshFlowStats,
  }
}
