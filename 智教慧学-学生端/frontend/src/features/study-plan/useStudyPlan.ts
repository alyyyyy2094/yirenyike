import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { learningRunsApi } from '@/api/learningRuns'
import {
  studyPlanApi, type CourseStatus, type EvidenceSnapshot, type PlanRevisionProposal,
  type StudyPlanHistoryItem, type StudyPlanRead, type StudyStatusExplanation,
} from '@/api/studyPlan'
import { planStepLocation, sectionNavigationLocation } from './model'

function messageOf(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' ? detail : fallback
}

/**
 * 课程学情与学习路线的页面状态。
 * 计划只负责导航：生成草案、确认、读取；真正开始/继续仍进入对话工作台。
 */
export function useStudyPlan() {
  const router = useRouter()
  const route = useRoute()
  const courses = ref<Array<{ course_id: number; course_name: string }>>([])
  const courseId = ref<number | null>(null)
  const status = ref<CourseStatus | null>(null)
  const evidence = ref<EvidenceSnapshot | null>(null)
  const proposal = ref<PlanRevisionProposal | null>(null)
  const evidenceLoading = ref(false)
  const evidenceError = ref('')
  const proposalLoading = ref(false)
  const proposalError = ref('')
  const currentPlan = ref<StudyPlanRead | null>(null)
  const draftPlan = ref<StudyPlanRead | null>(null)
  const history = ref<StudyPlanHistoryItem[]>([])
  const windowDays = ref(30)
  const explanation = ref<StudyStatusExplanation | null>(null)
  const explaining = ref(false)
  const explainError = ref('')
  const loading = ref(false)
  const coursesLoading = ref(false)
  const planLoading = ref(false)
  const statusError = ref('')
  const planError = ref('')
  const generating = ref(false)
  const confirming = ref(false)
  const loaded = ref(false)
  const activePlan = computed(() => currentPlan.value?.status === 'active' ? currentPlan.value : null)
  // 有未确认草案时优先展示草案；旧 active 版本在确认前仍是首页的当前路线。
  const visiblePlan = computed(() => draftPlan.value ?? activePlan.value)
  const hasPlan = computed(() => Boolean(visiblePlan.value))
  const nextStep = computed(() => activePlan.value?.next_step ?? draftPlan.value?.next_step ?? null)
  const capturedAt = computed(() => status.value?.captured_at ?? null)
  const canGenerate = computed(() => Boolean(courseId.value) && !generating.value && !loading.value)

  async function loadCourses() {
    coursesLoading.value = true
    try {
      const rows = await learningRunsApi.catalogs()
      courses.value = rows.map(row => ({ course_id: row.course_id, course_name: row.course_name }))
      const focusedCourse = Number(route.query.course_id)
      if (courses.value.some(row => row.course_id === focusedCourse)) {
        courseId.value = focusedCourse
      } else if (!courseId.value || !courses.value.some(row => row.course_id === courseId.value)) {
        courseId.value = courses.value[0]?.course_id ?? null
      }
    } catch (error) {
      planError.value = messageOf(error, '课程目录读取失败，请稍后重试。')
    } finally {
      coursesLoading.value = false
    }
  }

  async function loadStatus() {
    if (!courseId.value) return
    const course = courseId.value
    loading.value = true
    statusError.value = ''
    try {
      const result = await studyPlanApi.courseStatus(course, windowDays.value)
      if (courseId.value !== course) return
      status.value = result
      explanation.value = null
      explainError.value = ''
    } catch (error) {
      if (courseId.value === course) statusError.value = messageOf(error, '课程学情读取失败，请稍后重试。')
    } finally {
      if (courseId.value === course) loading.value = false
    }
  }

  async function loadEvidence() {
    if (!courseId.value) return
    const course = courseId.value
    evidenceLoading.value = true
    evidenceError.value = ''
    try {
      const result = await studyPlanApi.evidenceSnapshot(course)
      if (courseId.value !== course) return
      evidence.value = result
    } catch (error) {
      if (courseId.value === course) {
        evidenceError.value = messageOf(error, '证据快照读取失败，请稍后重试。')
      }
    } finally {
      if (courseId.value === course) evidenceLoading.value = false
    }
  }

  async function loadProposal() {
    if (!courseId.value) return
    const course = courseId.value
    proposalLoading.value = true
    proposalError.value = ''
    try {
      const result = await studyPlanApi.revisionProposal(course)
      if (courseId.value !== course) return
      proposal.value = result
    } catch (error) {
      if (courseId.value === course) {
        proposalError.value = messageOf(error, '路线修订建议读取失败，请稍后重试。')
      }
    } finally {
      if (courseId.value === course) proposalLoading.value = false
    }
  }

  async function loadPlan() {
    if (!courseId.value) return
    const course = courseId.value
    planLoading.value = true
    planError.value = ''
    try {
      const result = await studyPlanApi.current(course)
      if (courseId.value !== course) return
      currentPlan.value = result.current
      draftPlan.value = result.draft
    } catch (error) {
      if (courseId.value === course) planError.value = messageOf(error, '学习路线读取失败，请稍后重试。')
    } finally {
      if (courseId.value === course) planLoading.value = false
    }
  }

  async function loadHistory() {
    if (!courseId.value) return
    const course = courseId.value
    try {
      const result = await studyPlanApi.history(course)
      if (courseId.value !== course) return
      history.value = result.items
    } catch {
      if (courseId.value === course) history.value = []
    }
  }

  async function loadAll() {
    loaded.value = false
    await Promise.allSettled([loadStatus(), loadPlan(), loadHistory(), loadEvidence(), loadProposal()])
    loaded.value = true
  }

  function setWindowDays(days: number) {
    if (windowDays.value === days) return
    windowDays.value = days
    explanation.value = null
    explainError.value = ''
  }

  function clearExplanation() {
    explanation.value = null
    explainError.value = ''
  }

  async function explainStatus() {
    if (!courseId.value || explaining.value) return null
    const course = courseId.value
    explaining.value = true
    explainError.value = ''
    try {
      const result = await studyPlanApi.explainStatus(course, windowDays.value)
      if (courseId.value !== course) return null
      explanation.value = result
      return result
    } catch (error) {
      if (courseId.value === course) {
        explainError.value = messageOf(error, 'AI 解释暂不可用，请保留规则结论')
      }
      return null
    } finally {
      if (courseId.value === course) explaining.value = false
    }
  }

  async function generateDraft(goal: string, weeklyMinutes: number, deadline: string | null = null) {
    if (!courseId.value || generating.value) return null
    const course = courseId.value
    generating.value = true
    planError.value = ''
    try {
      const requestId = typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `draft-${Date.now()}-${Math.random().toString(36).slice(2)}`
      const result = await studyPlanApi.draft({
        course_id: course,
        goal: goal.trim(),
        weekly_minutes: weeklyMinutes,
        deadline: deadline || null,
        request_id: requestId,
      })
      if (courseId.value !== course) return null
      draftPlan.value = result
      void loadHistory()
      return result
    } catch (error) {
      if (courseId.value === course) planError.value = messageOf(error, '学习路线草案生成失败，请稍后重试。')
      return null
    } finally {
      if (courseId.value === course) generating.value = false
    }
  }

  async function confirmPlan(plan: StudyPlanRead | null = draftPlan.value) {
    if (!plan || confirming.value) return null
    confirming.value = true
    planError.value = ''
    try {
      const result = await studyPlanApi.confirm(plan.plan_id)
      currentPlan.value = result
      draftPlan.value = null
      void loadHistory()
      return result
    } catch (error) {
      planError.value = messageOf(error, '学习路线确认失败，请稍后重试。')
      return null
    } finally {
      confirming.value = false
    }
  }

  async function archiveDraft(plan: StudyPlanRead | null = draftPlan.value) {
    if (!plan) return null
    planError.value = ''
    try {
      const result = await studyPlanApi.archive(plan.plan_id)
      if (draftPlan.value?.plan_id === plan.plan_id) draftPlan.value = null
      return result
    } catch (error) {
      planError.value = messageOf(error, '草案归档失败，请稍后重试。')
      return null
    }
  }

  async function endPlan(plan: StudyPlanRead | null = currentPlan.value) {
    if (!plan || plan.status !== 'active') return null
    planError.value = ''
    try {
      const result = await studyPlanApi.end(plan.plan_id)
      if (currentPlan.value?.plan_id === plan.plan_id) currentPlan.value = null
      void loadHistory()
      return result
    } catch (error) {
      planError.value = messageOf(error, '结束学习路线失败，请稍后重试')
      return null
    }
  }

  function openPlanStep(plan: StudyPlanRead, stepId: number) {
    const step = plan.steps.find(item => item.id === stepId) ?? plan.next_step
    if (!step) return
    void router.push(planStepLocation(plan, step))
  }

  function openSection(section: {
    section_uid: string
    chapter_uid: string
    capability_id?: string | null
    method?: string | null
  }) {
    if (!courseId.value) return
    void router.push(sectionNavigationLocation(courseId.value, section))
  }

  function openChapter(chapterUid: string) {
    if (!courseId.value) return
    void router.push({
      path: '/student/plan',
      query: { course_id: String(courseId.value), chapter_uid: chapterUid },
    })
  }

  watch(courseId, value => {
    if (!value) return
    status.value = null
    evidence.value = null
    proposal.value = null
    evidenceError.value = ''
    proposalError.value = ''
    currentPlan.value = null
    draftPlan.value = null
    history.value = []
    explanation.value = null
    explainError.value = ''
  })

  watch(windowDays, () => {
    if (courseId.value) void loadStatus()
  })

  return {
    router, courses, courseId, status, evidence, proposal, currentPlan, draftPlan, history, windowDays,
    explanation, explaining, explainError, evidenceLoading, evidenceError, proposalLoading, proposalError,
    activePlan, visiblePlan, hasPlan, nextStep, capturedAt, loading, coursesLoading, planLoading,
    statusError, planError, generating, confirming, loaded, canGenerate,
    loadCourses, loadStatus, loadEvidence, loadProposal, loadPlan, loadHistory, loadAll, setWindowDays,
    clearExplanation, explainStatus,
    generateDraft, confirmPlan, archiveDraft, endPlan,
    openPlanStep, openSection, openChapter,
  }
}
