import { ref, type Ref } from 'vue'
import type { Router } from 'vue-router'
import { learningRunsApi, type SectionDiagnosis, type SectionTutoringTurn } from '@/api/learningRuns'
import type { useAuthStore } from '@/stores/auth'

/** 小节完整辅导的状态与请求；只依赖小节诊断和当前课程，不持有任务执行权。 */
export function useSectionTutoring(
  courseId: Ref<number | null>,
  diagnosisSectionUid: Ref<string>,
  sectionDiagnosis: Ref<SectionDiagnosis | null>,
  auth: ReturnType<typeof useAuthStore>,
  router: Router,
) {
  const sectionTutorTurns = ref<SectionTutoringTurn[]>([])
  const sectionTutorQuestion = ref('')
  const sectionTutorLoading = ref(false)
  const sectionTutorHistoryLoading = ref(false)
  const sectionTutorError = ref('')
  const sectionTutorRemaining = ref<number | null>(null)
  let sectionTutorEpoch = 0

  function resetSectionTutor() {
    sectionTutorEpoch++
    sectionTutorTurns.value = []
    sectionTutorQuestion.value = ''
    sectionTutorLoading.value = false
    sectionTutorHistoryLoading.value = false
    sectionTutorError.value = ''
    sectionTutorRemaining.value = null
  }

  async function loadSectionTutoring(uid: string) {
    const course = courseId.value
    if (!course) return
    const started = ++sectionTutorEpoch
    const token = auth.token
    sectionTutorLoading.value = false
    sectionTutorHistoryLoading.value = true
    try {
      const history = await learningRunsApi.sectionTutoringHistory(course, uid)
      if (started !== sectionTutorEpoch || token !== auth.token || diagnosisSectionUid.value !== uid) return
      sectionTutorTurns.value = history.turns
      sectionTutorRemaining.value = history.remaining
    } catch {
      // 历史读取失败不阻断本节诊断；用户仍可开始新的辅导。
    } finally {
      if (started === sectionTutorEpoch) sectionTutorHistoryLoading.value = false
    }
  }

  function askRequestId() {
    return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `ask-${Date.now()}-${Math.random().toString(16).slice(2)}`
  }

  async function tutorSection(intent: 'question' | 'errors' = 'question') {
    const diagnosis = sectionDiagnosis.value
    const course = courseId.value
    const question = sectionTutorQuestion.value.trim()
    if (!diagnosis || !course || !question || sectionTutorLoading.value) return
    const started = ++sectionTutorEpoch
    const token = auth.token
    const sectionUid = diagnosis.section_uid
    const lastTurn = sectionTutorTurns.value.length
      ? sectionTutorTurns.value[sectionTutorTurns.value.length - 1]
      : null
    sectionTutorHistoryLoading.value = false
    sectionTutorLoading.value = true
    sectionTutorError.value = ''
    try {
      const result = await learningRunsApi.tutorSection({
        request_id: askRequestId(), course_id: course, section_uid: sectionUid,
        question, intent, reply_to_id: lastTurn?.id ?? null,
      })
      if (started !== sectionTutorEpoch || token !== auth.token || diagnosisSectionUid.value !== sectionUid) return
      sectionTutorRemaining.value = result.remaining
      if (result.status !== 'completed') {
        sectionTutorError.value = result.message || '本节辅导暂不可用，请稍后重试。'
        return
      }
      const turn: SectionTutoringTurn = {
        id: result.id, question: result.question, intent: result.intent,
        answer: result.answer, focus: result.focus, check_question: result.check_question,
        error_analysis: result.error_analysis, error_refs: result.error_refs,
        uncertainty: result.uncertainty, followup: result.followup,
        citations: result.citations, created_at: result.created_at,
      }
      sectionTutorTurns.value = [...sectionTutorTurns.value.filter(item => item.id !== turn.id), turn]
      sectionTutorQuestion.value = ''
    } catch (failure: any) {
      if (started !== sectionTutorEpoch) return
      sectionTutorError.value = typeof failure.response?.data?.detail === 'string'
        ? failure.response.data.detail
        : '本节辅导暂不可用，请稍后重试。'
    } finally {
      if (started === sectionTutorEpoch) sectionTutorLoading.value = false
    }
  }

  function askSectionErrors() {
    if (sectionTutorLoading.value) return
    sectionTutorQuestion.value = '请结合我最近的错题，分析我可能卡在哪里，并给我一个可核对的学习步骤。'
    void tutorSection('errors')
  }

  function restartSectionTutoring() {
    sectionTutorEpoch++
    sectionTutorTurns.value = []
    sectionTutorQuestion.value = ''
    sectionTutorError.value = ''
    sectionTutorLoading.value = false
    sectionTutorHistoryLoading.value = false
  }

  function askSectionInChat() {
    const diagnosis = sectionDiagnosis.value
    if (!diagnosis) return
    const error = diagnosis.recent_errors[0]
    const question = error
      ? `请解释 ${diagnosis.section_name} 的这道错题：${error.question_description}（我选了 ${error.student_answer}，正确答案是 ${error.correct_answer}）`
      : `请解释 ${diagnosis.section_name} 的核心规则和常见易错点`
    void router.push({ path: '/student/chat', query: { q: question.slice(0, 500) } })
  }

  return {
    sectionTutorTurns, sectionTutorQuestion, sectionTutorLoading, sectionTutorHistoryLoading,
    sectionTutorError, sectionTutorRemaining,
    resetSectionTutor, loadSectionTutoring, tutorSection, askSectionErrors,
    restartSectionTutoring, askSectionInChat,
  }
}
