import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { learningRunsApi } from '@/api/learningRuns'
import {
  studyPlanApi, type CourseStatus, type StudyPlanRead,
} from '@/api/studyPlan'
import { navigationLocation, sectionNavigationLocation } from './model'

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
  const courses = ref<Array<{ course_id: number; course_name: string }>>([])
  const courseId = ref<number | null>(null)
  const status = ref<CourseStatus | null>(null)
  const currentPlan = ref<StudyPlanRead | null>(null)
  const draftPlan = ref<StudyPlanRead | null>(null)
  const loading = ref(false)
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
    try {
      const rows = await learningRunsApi.catalogs()
      courses.value = rows.map(row => ({ course_id: row.course_id, course_name: row.course_name }))
      if (!courseId.value || !courses.value.some(row => row.course_id === courseId.value)) {
        courseId.value = courses.value[0]?.course_id ?? null
      }
    } catch (error) {
      planError.value = messageOf(error, '课程目录读取失败，请稍后重试。')
    }
  }

  async function loadStatus() {
    if (!courseId.value) return
    const course = courseId.value
    loading.value = true
    statusError.value = ''
    try {
      const result = await studyPlanApi.courseStatus(course)
      if (courseId.value !== course) return
      status.value = result
    } catch (error) {
      if (courseId.value === course) statusError.value = messageOf(error, '课程学情读取失败，请稍后重试。')
    } finally {
      if (courseId.value === course) loading.value = false
    }
  }

  async function loadPlan() {
    if (!courseId.value) return
    const course = courseId.value
    planError.value = ''
    try {
      const result = await studyPlanApi.current(course)
      if (courseId.value !== course) return
      currentPlan.value = result.current
      draftPlan.value = result.draft
    } catch (error) {
      if (courseId.value === course) planError.value = messageOf(error, '学习路线读取失败，请稍后重试。')
    }
  }

  async function loadAll() {
    loaded.value = false
    await Promise.allSettled([loadStatus(), loadPlan()])
    loaded.value = true
  }

  async function generateDraft(goal: string, weeklyMinutes: number, deadline: string | null = null) {
    if (!courseId.value || generating.value) return null
    const course = courseId.value
    generating.value = true
    planError.value = ''
    try {
      const result = await studyPlanApi.draft({
        course_id: course,
        goal: goal.trim(),
        weekly_minutes: weeklyMinutes,
        deadline: deadline || null,
      })
      if (courseId.value !== course) return null
      draftPlan.value = result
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

  function openPlanStep(plan: StudyPlanRead, stepId: number) {
    const step = plan.steps.find(item => item.id === stepId) ?? plan.next_step
    if (!step) return
    void router.push(navigationLocation(plan, step))
  }

  function openSection(section: {
    section_uid: string
    chapter_uid: string
    capability_id?: string | null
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
    currentPlan.value = null
    draftPlan.value = null
  })

  return {
    router, courses, courseId, status, currentPlan, draftPlan, activePlan, visiblePlan,
    hasPlan, nextStep, capturedAt, loading, statusError, planError, generating,
    confirming, loaded, canGenerate,
    loadCourses, loadStatus, loadPlan, loadAll,
    generateDraft, confirmPlan, archiveDraft, openPlanStep, openSection, openChapter,
  }
}
