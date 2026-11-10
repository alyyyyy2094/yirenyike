<script setup lang="ts">
import chickOriginal from '@/assets/ip/chick-original.jpg'
import LearningDecisionHistory from '@/features/learning-runs/LearningDecisionHistory.vue'
import LearningTutoringHistory from '@/features/learning-runs/LearningTutoringHistory.vue'
import { tutoringAvailability, tutoringUnavailable } from '@/features/learning-runs/tutoringFeedback'
import LearningMarkdown from '@/features/learning-runs/LearningMarkdown.vue'
import LearningDiagnosisTeaching from '@/features/learning-runs/LearningDiagnosisTeaching.vue'
import CourseRoutePanel from '@/features/learning-runs/CourseRoutePanel.vue'
import ConfirmedGoalPanel from '@/features/learning-runs/ConfirmedGoalPanel.vue'
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, ArrowUpRight, BookOpen, CheckCircle2, Clock3, Lightbulb, RefreshCw, Target } from 'lucide-vue-next'
import { learningRunsApi, type ChapterSequenceStep, type ChapterSummary, type ConfirmedGoalStep, type CourseRoute, type CourseRouteNextStep, type GoalScopeOption, type LearningRun, type LearningTutoring, type SectionDiagnosis, type SectionTutoringTurn } from '@/api/learningRuns'
import { useLearningGoal } from '@/features/learning-runs/useLearningGoal'
import { useLearningSourceGoal } from '@/features/learning-runs/useLearningSourceGoal'
import { loadSkillSourceReturn } from '@/utils/skillPath'
import { useLearningRuns } from '@/features/learning-runs/useLearningRuns'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const tasks = useLearningRuns()
const { runs, catalogs, catalogError, listError, currentRun, currentActivity, view, busy, loading, reading, resultLoading, requestedTask, pending, pendingEffects, error, notice, hint, lastResult } = tasks
const goal = ref('独立完成二叉树的中序遍历')
const courseId = ref<number | null>(null)
const { sourceLoading, sourceError, sourceReady, source, sourceRequested, sourceKind, readSource, detachSource } = useLearningSourceGoal(goal, courseId)
const returning = ref(false)
const sourceDraftLabel = computed(() => ({
  skill_tree: '技能树目标草稿', stuck_point: '卡点目标草稿',
  review_item: '复习目标草稿', plan_item: '计划目标草稿',
}[sourceKind.value]))
const returnDraftLabel = computed(() => ({
  skill_tree: '返回技能树', stuck_point: '返回卡点本',
  review_item: '返回今日复习', plan_item: '返回学习计划',
}[sourceKind.value]))
const returnRunLabel = computed(() => {
  const kind = currentRun.value?.source?.kind
  if (kind === 'skill_tree') return '返回原目标技能树'
  if (kind === 'review_item') return '返回今日复习'
  if (kind === 'plan_item') return '返回学习计划'
  return '返回原卡点'
})
let returnEpoch = 0
onScopeDispose(() => { returnEpoch++ })
watch(() => [auth.token, currentRun.value?.id, route.fullPath], () => { returnEpoch++; returning.value = false }, { flush: 'sync' })
async function returnToSource() {
  const binding = currentRun.value?.source
  if (!binding || returning.value) return
  if (binding.kind === 'stuck_point') { await router.push({ path: '/student/stuck', query: { focus_stuck: String(binding.id) } }); return }
  if (binding.kind === 'review_item') { await router.push('/student/review'); return }
  if (binding.kind === 'plan_item') { await router.push('/student/plan?view=plans'); return }
  await returnToSkill(binding)
}
async function returnToSkill(binding: { course_id: number; graph_id: number; target_uid: string }) {
  const started = ++returnEpoch, token = auth.token, path = route.fullPath
  returning.value = true
  try {
    const target = await loadSkillSourceReturn(binding)
    if (started === returnEpoch && token === auth.token && path === route.fullPath) await router.push(target)
  } catch (failure) { if (started === returnEpoch) error.value = failure instanceof Error ? failure.message : '原目标暂不可读取' }
  finally { if (started === returnEpoch) returning.value = false }
}
function returnDraft() {
  const draft = source.value
  if (draft?.source.kind === 'review_item') return router.push('/student/review')
  if (draft?.source.kind === 'plan_item') return router.push('/student/plan?view=plans')
  if (draft?.source.kind === 'skill_tree') return returnToSkill({ ...draft.source, course_id: draft.course_id })
  const q = route.query
  if (typeof q.skillTargetUid === 'string' && Number.isSafeInteger(Number(q.module)) && Number(q.module) > 0
    && Number.isSafeInteger(Number(q.graphId)) && Number(q.graphId) > 0) {
    return returnToSkill({ course_id: Number(q.module), graph_id: Number(q.graphId), target_uid: q.skillTargetUid })
  }
  return router.push('/student/knowledge?view=skill')
}
const minutes = ref(20)
const chapterQuery = ref('第6章 图')
const chapterPanel = ref<HTMLElement | null>(null)
const chapterSummary = ref<ChapterSummary | null>(null)
const chapterLoading = ref(false)
const chapterError = ref('')
let chapterRequest = 0
const courseRoute = ref<CourseRoute | null>(null)
const courseRouteLoading = ref(false)
const courseRouteError = ref('')
let courseRouteEpoch = 0
onScopeDispose(() => { chapterRequest++; courseRouteEpoch++ })
const sectionDiagnosis = ref<SectionDiagnosis | null>(null)
const sectionDiagnosisLoading = ref(false)
const sectionDiagnosisError = ref('')
const diagnosisSectionUid = ref('')
const sectionTutorTurns = ref<SectionTutoringTurn[]>([])
const sectionTutorQuestion = ref('')
const sectionTutorLoading = ref(false)
const sectionTutorHistoryLoading = ref(false)
const sectionTutorError = ref('')
const sectionTutorRemaining = ref<number | null>(null)
let sectionTutorEpoch = 0
const choice = ref('')
const resultElement = ref<HTMLElement | null>(null)
const resultActivity = computed(() => currentRun.value?.activities.find(a => a.id === lastResult.value?.receipt.activity_id))
const diagnosisFocusText = computed(() => {
  const focus = lastResult.value?.diagnosis?.focus
  if (focus === 'wrong') return '本题未通过：先对照规则与正确答案，再换新变式练习。'
  if (focus === 'assisted') return '本题使用过帮助：保留练习结果，独立验证会另换新变式。'
  if (focus === 'correct') return '本题规则判断正确，可继续下一个活动。'
  return ''
})
const { understanding, goalSession, clarificationAnswer, resolution, targetResolution, goalScope, selectedScope, selectedTargetUid, selectedSectionUid, selectedTarget, sectionOptions, targetCandidates, resolving, selectedTopic, confirmedScope, targetConfirmed, resolve, startSession, clarify, restoreSession, selectSection, acceptConfirmedSession } = useLearningGoal(goal, courseId, error)
const sourceBlocked = computed(() => sourceRequested.value && (!sourceReady.value || !source.value ||
  courseId.value !== source.value.course_id || (!!selectedScope.value && selectedScope.value !== source.value.scope)))
const sourceConfirm = ref(false)
const courses = computed(() => catalogs.value.filter((c, i, all) => all.findIndex(other => other.course_id === c.course_id) === i))
const scopeChoices = computed(() => resolution.value?.choices ?? courses.value)
const generalTargets = computed(() => (!source.value ? targetCandidates.value : []))
const targetActionHint = computed(() => !source.value && !!targetResolution.value
  && targetResolution.value.status === 'needs_clarification' && generalTargets.value.length > 0)
const gapLabels: Record<string, string> = {
  textbook_missing: '缺少教材片段', textbook_not_visible: '教材当前账号不可见',
  practice_missing: '缺少匹配练习', practice_not_visible: '练习当前账号不可见',
  verification_not_implemented: '独立验证尚未开放', verification_missing: '独立验证规则缺失',
  capability_not_reviewed: '能力尚未审核', section_not_in_outline: '小节不在八章范围',
  source_unavailable: '来源不可用', section_ambiguous: '小节不唯一',
}
function gapText(gaps: string[]) { return gaps.map(gap => gapLabels[gap] ?? gap).join('；') }
const chapterProgressLabels: Record<string, string> = { not_started: '未开始', in_progress: '进行中', completed: '已完成' }
const chapterVerificationLabels: Record<string, string> = {
  not_available: '独立验证未开放', not_started: '尚未独立验证',
  learned: '已学未验证', verified: '独立验证已通过',
}
const chapterActionLabels: Record<string, string> = { continue: '继续本节', start: '开始本节', review: '再练一次' }
const chapterReasonLabels: Record<string, string> = {
  continue_active: '继续上次任务', weak_evidence: '薄弱优先', review_due: '有到期复习项',
  history_without_verification: '有历史作答，未完成验证', verified: '已完成独立验证',
  learned: '已完成学习', not_started: '尚未开始',
}
const prerequisiteLabels: Record<string, string> = { unseen: '未学', weak: '薄弱', developing: '发展中', mastered: '已掌握' }
function sourceKindLabel(kind: string) {
  if (kind === 'textbook_chunk' || kind === 'textbook') return '教材'
  if (kind === 'personal_material' || kind === 'personal') return '我的资料'
  return '规则'
}
const tutoringActionLabels: Record<string, string> = {
  start_task: '先开始本节', review_rule: '对照规则复习', practice_more: '继续练习', verified: '已验证，可复习',
}
const targetReady = computed(() => !source.value && !!selectedTarget.value && targetConfirmed.value)
const legacyReady = computed(() => !!selectedTopic.value && confirmedScope.value)
const scopeChapterOptions = computed(() =>
  goalScope.value?.status === 'needs_clarification' && goalScope.value.kind === 'chapter'
    ? goalScope.value.options : []
)
const scopeSequence = computed(() =>
  goalScope.value?.kind === 'sections' && goalScope.value.status === 'resolved'
    ? goalScope.value.options : []
)
const bigGoal = computed(() => !!goalScope.value && (
  goalScope.value.kind === 'chapter' || goalScope.value.kind === 'chapters'
  || goalScope.value.kind === 'sections' || goalScope.value.kind === 'course'
  || goalScope.value.status === 'unsupported'
))
const bigGoalHint = computed(() => goalScope.value?.status === 'unsupported'
  ? '当前目标不在可安排范围内，请按上方提示补充，或改用明确的小节/章节/整门课范围。'
  : '已按多节/多章/整章/整门课识别，请使用上方路线或下方章节复习开始单节任务。')
const canStart = computed(() => !bigGoal.value && !!courseId.value && !!goal.value.trim() && (targetReady.value || legacyReady.value))
const hasGoalChoices = computed(() => Boolean(understanding.value || resolution.value || targetResolution.value)
  && understanding.value?.status !== 'reject'
  && Boolean(sectionOptions.value.length || generalTargets.value.length || scopeChoices.value.length))
const readingActionLabel = computed(() => {
  const activity = currentActivity.value
  if (!activity) return '完成阅读'
  const next = currentRun.value?.activities.reduce<typeof activity | undefined>((first, item) => {
    if (item.id === activity.id || !['pending', 'in_progress'].includes(item.status)) return first
    return !first || item.position < first.position ? item : first
  }, undefined)
  if (next?.mode === 'independent_check') return '已阅读，进入独立验证'
  if (next?.mode === 'practice') return '已阅读，进入练习'
  if (next?.mode === 'learn') return '已阅读，继续学习'
  return '完成阅读'
})
const activityOptions = computed(() => {
  const options = view.value?.content?.question_options
  if (!options) return []
  if (Array.isArray(options)) return options.map((text, index) => ({ key: 'ABCD'[index] ?? String(index + 1), text }))
  return Object.entries(options).map(([key, text]) => ({ key, text }))
})
function statusLabel(run: LearningRun) {
  if (run.status === 'completed') return run.completion_policy.completion_mode === 'learned' ? '本次学习完成' : '本次验证通过'
  return labels[run.status]
}
const goalMessage = computed(() => {
  const current = understanding.value
  if (!current) {
    if (!source.value && targetResolution.value && targetResolution.value.status !== 'resolved') return targetResolution.value.message
    return resolution.value?.message ?? ''
  }
  if (current.status === 'reject') return '该请求不属于可执行的学习目标，已拒绝。'
  if (current.status === 'clarify') return '目标还需要补充说明，请在下方回答追问。'
  const conditions = current.constraints.map(item => item.text).filter(Boolean)
  const base = `已理解目标：${current.object} · ${current.action}${conditions.length ? `；条件：${conditions.join('；')}` : ''}`
  const scope = goalScope.value
  if (scope?.status === 'unsupported') return `${base}。${scope.message}`
  if (scope?.status === 'needs_clarification') return `${base}。${scope.message}`
  if (scope?.kind === 'chapter' && scope.status === 'resolved') {
    return `${base}。已识别为整章目标：${scope.chapter_name ?? '本章'}；下方章节复习已加载路线。`
  }
  if (scope?.kind === 'chapters' && scope.status === 'resolved') {
    const names = scope.options.map(item => item.name).join('、')
    return `${base}。已识别为多章目标：${names || '多个章节'}；已生成多章路线。`
  }
  if (scope?.kind === 'sections' && scope.status === 'resolved') {
    const names = scope.options.map(item => item.name).join(' → ')
    return `${base}。已识别为顺序小节目标：${names || '多个小节'}；按顺序逐节开始。`
  }
  if (scope?.kind === 'course' && scope.status === 'resolved') {
    return `${base}。已识别为整门课目标，已生成课程路线。`
  }
  if (!source.value && targetResolution.value?.status === 'resolved' && targetResolution.value.candidates.length) {
    return `${base}。已解析到可安排的通用知识点，请选择并确认。`
  }
  if (!source.value && targetResolution.value && targetResolution.value.status !== 'resolved') {
    return `${base}。${targetResolution.value.message}`
  }
  if (resolution.value?.status === 'resolved') return `${base}。${resolution.value.message}`
  const labels = scopeChoices.value.map(item => item.scope_label).join('、')
  return `${base}。当前专题尚未接入审核资源；目前可用：${labels}。你可以先选择其中一个专题继续。`
})
function checkCount(run: LearningRun) { return run.completion_policy.required_distinct_new_variants ?? run.completion_policy.required_distinct_new_trees ?? 2 }
const endConfirm = ref(false)
const finished = ref(false)
const visibleRuns = computed(() => runs.value.filter(r => finished.value === ['completed', 'ended'].includes(r.status)))
const labels: Record<string, string> = { planning: '正在生成安排', awaiting_confirmation: '待确认安排', active: '进行中', paused: '已暂停', completed: '本次验证通过', ended: '已主动结束', blocked: '需要处理' }
const modeLabels: Record<string, string> = { learn: '学习', practice: '练习', independent_check: '独立验证' }
const effectLabels: Record<string, string> = { answer_saved: '答案保存', grading: '判分', mastery: '掌握度', review: '复习队列', plan: '已有计划核对', profile: '学习画像刷新', task_progress: '任务推进' }
const disabled = computed(() => busy.value || reading.value || (!currentRun.value && loading.value) || !!pending.value)
const busyText = computed(() => {
  const path = pending.value?.path ?? ''
  if (path.endsWith('/diagnose')) return '正在分析已提交作答，完成后会保存结果。'
  if (path.endsWith('/tutor')) return '正在生成辅导，帮助记录已保存。完成后可刷新查看。'
  if (path.endsWith('/submit')) return '正在提交作答，结果返回前请勿重复操作。'
  if (path.endsWith('/recover')) return '正在恢复已保存结果的同步状态。'
  if (path.endsWith('/help')) return '正在读取提示并记录帮助使用。'
  if (path.endsWith('/enter')) return '正在读取当前学习活动。'
  if (path === '/learning/runs') return '正在生成学习安排，请等待服务端返回结果。'
  return '正在更新任务状态，请稍候。'
})
const questions = ref<Record<string, string>>({})
const relatedSources = ref(true)
function tutorsFor(activityId: string, submitted = false) { return (currentRun.value?.tutorings ?? []).filter(t => t.activity_id === activityId && (t.target_kind === 'submitted_attempt') === submitted) }
function tutorDisabled(activityId: string) { return disabled.value || tutoringUnavailable(currentRun.value, activityId) }
function askCurrent() {
  const activity = currentActivity.value
  if (!activity) return
  const question = questions.value[activity.id]?.trim() || (activity.attempt ? '这一步应该关注什么？请给一个思考方向。' : '请解释这段资料的核心规则和容易混淆之处。')
  return tasks.tutor(activity.attempt?.id ?? activity.id, activity.attempt ? 'attempts' : 'activities', activity.attempt ? 'hint' : 'explanation', question, relatedSources.value)
}
function explainAttempt(activityId: string, attemptId: string) {
  return tasks.tutor(attemptId, 'attempts', 'explanation', questions.value['submitted:' + activityId]?.trim() || '请结合这一次作答解释解题过程和易错点。', relatedSources.value)
}
function followup(record: LearningTutoring, question: string) {
  return tasks.tutor(record.attempt_id ?? record.activity_id, record.attempt_id ? 'attempts' : 'activities', record.request_kind, question, relatedSources.value, record.id)
}
function retryTutoring(record: LearningTutoring) {
  return tasks.tutor(record.attempt_id ?? record.activity_id, record.attempt_id ? 'attempts' : 'activities', record.request_kind, record.student_question, relatedSources.value, record.reply_to_id ?? null)
}
function diagnosesFor(attemptId: string) { return (currentRun.value?.diagnoses ?? []).filter(d => d.attempt_id === attemptId) }
const diagnosisLabels: Record<string, string> = { pending: '分析中，稍后刷新读取', completed: '分析已保存', deferred: '先处理记录或资源问题', failed: '分析暂未完成，可主动重试', stale: '证据已变化，可重新分析' }
watch(catalogs, list => { if (!list.some(c => c.course_id === courseId.value)) courseId.value = list[0]?.course_id ?? null })
watch(courseId, () => {
  resetChapterSummary()
  resetCourseRoute()
  closeSectionDiagnosis()
})
watch(courseId, async value => { if (value) { await nextTick(); void restoreSession() } })
watch(goalScope, async scope => {
  if (goalSession.value?.plan) { resetCourseRoute(); return }
  if (!scope) { resetCourseRoute(); return }
  if (scope.kind === 'chapter' && scope.status === 'resolved' && scope.chapter_name) {
    resetCourseRoute()
    chapterQuery.value = scope.chapter_name
    await loadChapterSummary(true)
    await nextTick()
    chapterPanel.value?.scrollIntoView({ block: 'start' })
    return
  }
  if (scope.kind === 'chapters' && scope.status === 'resolved' && scope.options.length) {
    void loadCourseRoute(scope.options.map(option => option.uid))
    return
  }
  if (scope.kind === 'course' && scope.status === 'resolved') {
    void loadCourseRoute()
    return
  }
  resetCourseRoute()
})
watch(minutes, () => {
  if (courseRoute.value || courseRouteLoading.value) refreshCourseRoute()
  if ((chapterSummary.value || chapterLoading.value) && chapterQuery.value.trim()) void loadChapterSummary(true)
})
watch(view, () => { choice.value = '' })
watch(lastResult, async value => {
  if (!value) return
  await nextTick()
  resultElement.value?.scrollIntoView({ block: 'nearest' })
})
watch(() => currentRun.value?.id, value => {
  endConfirm.value = false
  sourceConfirm.value = false
  choice.value = ''
  questions.value = {}
  if (value) closeSectionDiagnosis()
  if (!value && chapterSummary.value && !chapterLoading.value) void loadChapterSummary()
  if (!value && courseRoute.value && !courseRouteLoading.value) refreshCourseRoute()
  if (!value) void tasks.load()
})
watch(() => auth.token, () => {
  goal.value = ''
  choice.value = ''
  confirmedScope.value = false
  minutes.value = 20
  endConfirm.value = false
  resetChapterSummary()
  resetCourseRoute()
  closeSectionDiagnosis()
}, { flush: 'sync' })
onMounted(() => { void tasks.load() })
watch([catalogs, () => route.query.chapter, () => route.query.course], async ([list, chapter, course]) => {
  if (typeof chapter !== 'string' || !chapter.trim() || chapter.length > 120 || typeof course !== 'string'
    || route.query.task || sourceRequested.value || !list.some(item => item.course_id === Number(course))) return
  courseId.value = Number(course)
  chapterQuery.value = chapter
  await loadChapterSummary(true)
  await nextTick()
  if (route.query.chapter === chapter && route.query.course === course && !route.query.task) {
    chapterPanel.value?.scrollIntoView({ block: 'start' })
  }
}, { immediate: true })
function start() {
  if (bigGoal.value || sourceLoading.value || sourceBlocked.value || !courseId.value || !goal.value.trim() || !canStart.value) return
  if (targetReady.value && selectedTarget.value) {
    void tasks.create(goal.value, courseId.value, minutes.value, true, `node:${selectedTarget.value.node_uid}`, undefined)
  } else if (selectedTopic.value) {
    void tasks.create(goal.value, courseId.value, minutes.value, confirmedScope.value, selectedScope.value, source.value?.source)
  }
}
function resetChapterSummary() {
  chapterRequest++
  chapterLoading.value = false
  chapterSummary.value = null
  chapterError.value = ''
}
async function loadChapterSummary(replace = false) {
  const course = courseId.value
  const chapter = chapterQuery.value.trim()
  const token = auth.token
  if (!course || !chapter || (chapterLoading.value && !replace)) return
  const request = ++chapterRequest
  const isCurrent = () => request === chapterRequest && courseId.value === course && auth.token === token
  chapterLoading.value = true
  chapterError.value = ''
  chapterSummary.value = null
  closeSectionDiagnosis()
  try {
    const summary = await learningRunsApi.chapterSummary(course, chapter, minutes.value)
    if (isCurrent()) chapterSummary.value = summary
  } catch (failure: any) {
    if (isCurrent()) chapterError.value = typeof failure.response?.data?.detail === 'string'
      ? failure.response.data.detail
      : '章节汇总读取失败，请重试。'
  } finally { if (request === chapterRequest) chapterLoading.value = false }
}
function resetCourseRoute() {
  courseRouteEpoch += 1
  courseRoute.value = null
  courseRouteError.value = ''
  courseRouteLoading.value = false
}
async function loadCourseRoute(chapterUids: string[] = []) {
  if (!courseId.value) return
  const started = ++courseRouteEpoch
  courseRouteLoading.value = true
  courseRouteError.value = ''
  try {
    const result = await learningRunsApi.courseRoute(courseId.value, minutes.value, chapterUids)
    if (started === courseRouteEpoch) courseRoute.value = result
  } catch (failure: any) {
    if (started === courseRouteEpoch) {
      courseRoute.value = null
      courseRouteError.value = typeof failure.response?.data?.detail === 'string'
        ? failure.response.data.detail
        : '整门课路线读取失败，请重试。'
    }
  } finally {
    if (started === courseRouteEpoch) courseRouteLoading.value = false
  }
}
async function selectGoalChapter(name: string) {
  chapterQuery.value = name
  await loadChapterSummary(true)
  await nextTick()
  chapterPanel.value?.scrollIntoView({ block: 'start' })
}
async function viewCourseChapter(name: string) {
  chapterQuery.value = name
  await loadChapterSummary(true)
  await nextTick()
  chapterPanel.value?.scrollIntoView({ block: 'start' })
}
function courseRouteChapterUids() {
  return goalScope.value?.kind === 'chapters'
    ? goalScope.value.options.map(option => option.uid) : []
}
function refreshCourseRoute() {
  void loadCourseRoute(courseRouteChapterUids())
}
function sequenceRun(uid: string) {
  return runs.value.find(run => run.scope === `node:${uid}`)
}
function sequenceStatus(uid: string) {
  const run = sequenceRun(uid)
  if (!run) return '未开始'
  if (run.status === 'completed') {
    return run.completion_policy.completion_mode === 'learned' ? '已完成学习' : '已完成验证'
  }
  if (run.status === 'ended') return '已结束'
  if (run.status === 'awaiting_confirmation') return '待确认'
  return '进行中'
}
async function startSequenceStep(option: GoalScopeOption) {
  if (!courseId.value || disabled.value) return
  const existing = sequenceRun(option.uid)
  if (existing) {
    await router.push({ path: '/student/plan', query: { task: existing.id } })
    return
  }
  await tasks.create(option.name, courseId.value, minutes.value, true, `node:${option.uid}`)
}
async function startCourseStep(step: CourseRouteNextStep) {
  if (!courseId.value || disabled.value) return
  if (step.action === 'continue' && step.progress.run_id) {
    await router.push({ path: '/student/plan', query: { task: step.progress.run_id } })
    return
  }
  await tasks.create(
    `${step.chapter_name} · ${step.section_name}`,
    courseId.value, minutes.value, true, `node:${step.section_uid}`,
  )
}
async function startConfirmedStep(step: ConfirmedGoalStep) {
  const session = goalSession.value
  if (!session?.confirmed || !courseId.value || disabled.value || resolving.value) return
  if (step.run_id) {
    await router.push({ path: '/student/plan', query: { task: step.run_id } })
    return
  }
  await tasks.create(step.title, courseId.value, undefined, true, step.scope, undefined, {
    session_id: session.id, version: session.confirmed.version,
  })
}
function chapterSection(uid: string) {
  return chapterSummary.value?.sections.find(section => section.section_uid === uid)
}
function chapterEvidenceText(uid: string) {
  const section = chapterSection(uid)
  if (!section) return ''
  const { evidence } = section
  return `掌握 ${evidence.mastery_degree} / 5 · 作答 ${evidence.answered}（对 ${evidence.correct}）· 错题 ${evidence.wrong_count} · 卡点 ${evidence.open_stuck} · 复习到期 ${evidence.review_due} · 任务 ${evidence.runs_completed} 完成 / ${evidence.runs_active} 进行中`
}
function chapterReadinessText(uid: string) {
  const section = chapterSection(uid)
  if (!section) return ''
  const gaps = section.readiness.gaps.length ? `；缺口：${gapText(section.readiness.gaps)}` : ''
  return `可学 ${section.readiness.can_study ? '是' : '否'} · 可练 ${section.readiness.can_practice ? '是' : '否'} · 独立验证 ${section.readiness.can_verify ? '是' : '暂未开放'}${gaps}`
}
async function startChapterStep(step: ChapterSequenceStep) {
  if (!chapterSummary.value || !courseId.value || disabled.value) return
  if (step.action === 'continue' && step.progress.run_id) {
    await router.push({ path: '/student/plan', query: { task: step.progress.run_id } })
    return
  }
  const prefix = chapterSummary.value.chapter_name ? `${chapterSummary.value.chapter_name} · ` : ''
  await tasks.create(`${prefix}${step.section_name}`, courseId.value, minutes.value, true, `node:${step.section_uid}`)
}
function startRouteNext() {
  const step = chapterSummary.value?.route?.next_step
  if (step) void startChapterStep(step)
}
async function diagnoseChapterStep(step: ChapterSequenceStep) {
  if (!courseId.value || sectionDiagnosisLoading.value) return
  diagnosisSectionUid.value = step.section_uid
  sectionDiagnosisLoading.value = true
  sectionDiagnosisError.value = ''
  resetSectionTutor()
  try {
    sectionDiagnosis.value = await learningRunsApi.diagnoseSection(courseId.value, step.section_uid)
    if (sectionDiagnosis.value?.status === 'resolved') void loadSectionTutoring(step.section_uid)
  } catch (failure: any) {
    sectionDiagnosis.value = null
    sectionDiagnosisError.value = typeof failure.response?.data?.detail === 'string'
      ? failure.response.data.detail
      : '本节诊断读取失败，请重试。'
  } finally {
    sectionDiagnosisLoading.value = false
  }
}
function closeSectionDiagnosis() {
  sectionDiagnosis.value = null
  sectionDiagnosisError.value = ''
  diagnosisSectionUid.value = ''
  resetSectionTutor()
}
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
function overview() { void router.push('/student/plan') }
async function end() { await tasks.control('end'); endConfirm.value = false }
</script>

<template>
  <div class="learning-tasks">
    <header class="page-heading">
      <h1>学习目标</h1>
      <div class="actions"><button @click="tasks.load" :disabled="busy || loading || reading"><RefreshCw :size="14" />刷新</button>
        <button @click="router.push('/student/practice')">去练习<ArrowUpRight :size="14" /></button></div>
    </header>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <div v-if="catalogError || listError" class="message" role="alert">
      <p v-if="catalogError">{{ catalogError }}</p><p v-if="listError">{{ listError }}</p>
      <button :disabled="busy || loading || reading" @click="tasks.load">重新读取目录和列表</button>
    </div>
    <p v-if="notice" class="message" role="status">{{ notice }}</p>
    <section v-if="sourceLoading || sourceError || sourceReady" class="message" :aria-label="sourceDraftLabel">
      <p v-if="sourceLoading" role="status">正在读取学习来源…</p>
      <p v-else-if="sourceError" role="alert">{{ sourceError }}</p>
      <p v-else-if="source?.source.kind === 'skill_tree'">已核对技能树来源和课程。本次学习当前站，完成后返回原目标，路径仍按最新掌握度计算。</p>
      <p v-else-if="source?.source.kind === 'review_item'">已核对复习来源和课程。本次学习验证与复习自评分别记录，不会替你评分或删除复习项。</p>
      <p v-else-if="source?.source.kind === 'plan_item'">已核对计划来源和课程。作答会更新掌握度，达到原计划项的目标后，计划项会按原规则标为完成。</p>
      <p v-else>已核对卡点来源和课程。请确认学习范围；任务会保留原卡点，完成后由你决定是否标记解决。</p>
      <p v-if="source && 'target_name' in source">原目标：{{ source.target_name }} · 当前站：{{ source.node_name }}</p>
      <p v-if="sourceReady && sourceBlocked">课程或专题与原来源不一致，请重新核对；也可按普通目标继续。</p>
      <button v-if="sourceError" :disabled="sourceLoading" @click="readSource">重读来源</button>
      <button :disabled="returning" @click="returnDraft">{{ returnDraftLabel }}</button>
      <button :disabled="sourceLoading || busy" @click="detachSource">按普通目标继续</button>
    </section>
    <p v-if="busy" class="message" role="status">{{ busyText }}</p>
    <div v-if="pending && !busy" class="message pending" role="alert"><span>上一次操作尚未确认，重试会沿用同一个请求。</span>
      <button :disabled="busy" @click="tasks.retry">{{ busy ? '正在处理…' : '重试未确认操作' }}</button></div>
    <p v-if="loading || reading" class="muted" role="status">正在读取服务端学习任务…</p>

    <section v-if="requestedTask && !currentRun" class="card" aria-label="读取指定任务">
      <template v-if="!loading && !reading"><h2>暂时无法打开这个任务</h2><p>请重试读取，或返回列表选择任务。</p></template>
      <div class="actions"><button :disabled="busy || loading || reading" @click="tasks.load">重新读取任务</button><button @click="overview">返回任务列表</button></div>
    </section>
    <template v-else-if="!currentRun">
      <section class="card composer">
        <label for="real-learning-goal" class="section-title"><Target :size="17" />学习目标</label>
        <textarea id="real-learning-goal" v-model="goal" maxlength="1000" rows="2" placeholder="例如：用计数器方案推演循环队列，或计算哈夫曼树的 WPL，也可以写“复习第6章 图”" />
        <div class="form-row"><label>课程 <select v-model="courseId" :disabled="sourceLoading"><option v-for="catalog in courses" :key="catalog.course_id" :value="catalog.course_id">{{ catalog.course_name }}</option></select></label>
          <label v-if="!goalSession?.plan"><Clock3 :size="14" />预计时间 <select v-model="minutes"><option v-for="n in [20, 30, 40]" :key="n" :value="n">{{ n }} 分钟</option></select></label></div>
        <div v-if="(goalSession?.status === 'clarify' || goalSession?.plan) && !goalSession?.plan?.action_options?.length" class="message" aria-label="补充学习目标">
          <p>{{ goalSession.question || '可以补充修改范围、顺序或方法。' }}</p>
          <ul v-if="goalSession.turns.some(turn => turn.answer || turn.question)" class="muted">
            <template v-for="turn in goalSession.turns" :key="turn.id">
              <li v-if="turn.answer || turn.question">
                <template v-if="turn.answer">你：{{ turn.answer }}</template>
                <template v-else>追问：{{ turn.question }}</template>
              </li>
            </template>
          </ul>
          <textarea v-model="clarificationAnswer" maxlength="1000" rows="2" placeholder="补充说明你的学习范围、动作或限制" :disabled="resolving" />
          <div class="actions">
            <button class="primary" :disabled="resolving || !goalSession.remaining_turns || !clarificationAnswer.trim()" @click="clarify">{{ resolving ? '正在继续理解…' : '补充说明' }}</button>
            <span class="muted">还可补充 {{ goalSession.remaining_turns }} 轮</span>
          </div>
        </div>
        <ConfirmedGoalPanel v-if="goalSession?.plan" :session="goalSession"
          :disabled="disabled || resolving" @confirmed="acceptConfirmedSession" @start="startConfirmedStep" />
        <template v-else>
        <div v-if="understanding || resolution || targetResolution" class="message"><p>{{ goalMessage }}</p>
          <div v-if="scopeChapterOptions.length" class="target-list">
            <p class="muted">目标对应多个章节，请选择要查看的章节路线：</p>
            <button v-for="option in scopeChapterOptions" :key="option.uid" :disabled="disabled || resolving" @click="selectGoalChapter(option.name)">{{ option.name }}</button>
          </div>
          <p v-if="goalScope?.kind === 'chapter' && goalScope.status === 'resolved'" class="muted">
            已定位到 {{ goalScope.chapter_name }}，下方章节复习已加载本章路线。
          </p>
          <div v-if="!source && sectionOptions.length" class="target-list">
            <p class="muted">该目标对应多个小节，请选择要学习的小节：</p>
            <label v-for="section in sectionOptions" :key="section.section_uid" class="target-choice" :class="{ checked: selectedSectionUid === section.section_uid }">
              <input v-model="selectedSectionUid" type="radio" :value="section.section_uid" :disabled="disabled || resolving" @change="selectSection(section.section_uid)" />
              <span><strong>{{ section.section_name }}</strong></span>
            </label>
            <p v-if="resolving" class="muted">正在解析所选小节…</p>
          </div>
          <div v-if="generalTargets.length" class="target-list">
            <p class="muted">{{ targetActionHint ? '该目标当前只开放以下审核动作/方法；确认后才会生成任务，不会自动扩大范围：' : '选择要学习的具体知识点（解析结果，确认后才生成任务）：' }}</p>
            <label v-for="target in generalTargets" :key="target.node_uid" class="target-choice" :class="{ checked: selectedTargetUid === target.node_uid }">
              <input v-model="selectedTargetUid" type="radio" :value="target.node_uid" :disabled="disabled || resolving" />
              <span><strong>{{ target.node_name }}</strong> · {{ target.section_name }}</span>
              <small>{{ target.action }}<template v-if="target.method">；方法：{{ target.method }}</template></small>
              <small>可学 {{ target.readiness.can_study ? '是' : '否' }} · 可练 {{ target.readiness.can_practice ? '是' : '否' }} · 独立验证 {{ target.readiness.can_verify ? '是' : '暂未开放' }}<template v-if="target.readiness.gaps.length">；缺口：{{ gapText(target.readiness.gaps) }}</template></small>
              <small v-if="target.learner">
                本人证据：掌握 {{ target.learner.mastery_degree }} / 5 · 作答 {{ target.learner.answered }}（对 {{ target.learner.correct }}）· 错题 {{ target.learner.wrong_count }} · 卡点 {{ target.learner.open_stuck }} · 复习到期 {{ target.learner.review_due }} · 计划 {{ target.learner.plan_pending }}
                <template v-if="target.learner.reason">；{{ chapterReasonLabels[target.learner.reason] ?? target.learner.reason }}</template>
              </small>
            </label>
            <label v-if="selectedTarget" class="scope-check"><input v-model="targetConfirmed" type="checkbox" />确认按「{{ selectedTarget.node_name }} · {{ selectedTarget.section_name }}<template v-if="targetActionHint"> · {{ selectedTarget.action }}</template>」安排</label>
            <p v-if="selectedTarget" class="muted">{{ selectedTarget.readiness.can_verify ? '将安排阅读/练习和 2 道独立验证；答错或使用帮助会自动换新变式。' : '独立验证规则尚未接入，本次只完成阅读/练习。' }}</p>
          </div>
          <label v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && understanding?.status !== 'reject' && scopeChoices.length">选择本次专题 <select v-model="selectedScope"><option value="">请选择</option><option v-for="item in scopeChoices" :key="item.scope" :value="item.scope">{{ item.scope_label }}</option></select></label>
          <template v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && selectedTopic">
            <p v-if="understanding?.constraints.length" id="topic-condition-note" class="topic-condition-note">
              已识别的条件：{{ understanding.constraints.map(item => item.text).join('、') }}。当前可按既有专题生成安排，补充说明中的条件不会单独传给规划，请确认是否继续。
            </p>
            <label class="scope-check">
              <input v-model="confirmedScope" type="checkbox" :aria-describedby="understanding?.constraints.length ? 'topic-condition-note' : undefined" />
              确认本次范围：{{ selectedTopic.scope_label }}
            </label>
          </template>
          <p v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && selectedTopic">{{ selectedTopic.completion_policy?.completion_description }}</p>
        </div>
        <template v-if="(goalScope?.kind === 'course' || goalScope?.kind === 'chapters') && goalScope.status === 'resolved'">
          <p v-if="courseRouteLoading" class="message" role="status">正在生成课程路线…</p>
          <p v-if="courseRouteError" class="message error" role="alert">{{ courseRouteError }}</p>
          <CourseRoutePanel
            v-if="courseRoute"
            :route="courseRoute"
            :title="goalScope.kind === 'chapters' ? '多章学习路线' : '整门课学习路线'"
            :disabled="disabled"
            @start="startCourseStep"
            @view-chapter="viewCourseChapter"
          />
          <button v-if="courseRouteError" :disabled="courseRouteLoading" @click="refreshCourseRoute">重试读取课程路线</button>
        </template>
        <section v-if="scopeSequence.length" class="message sequence-route" aria-label="顺序学习目标">
          <p class="muted">{{ goalScope?.message }} 每步仍是单节任务，按顺序推进。</p>
          <ol>
            <li v-for="(option, index) in scopeSequence" :key="option.uid">
              <span>{{ index + 1 }}. {{ option.name }}</span>
              <small class="muted">{{ sequenceStatus(option.uid) }}</small>
              <button :disabled="disabled || !courseId" @click="startSequenceStep(option)">
                {{ sequenceRun(option.uid) ? '继续/查看' : '开始本节' }}
              </button>
            </li>
          </ol>
        </section>
        <div v-if="!bigGoal && goalSession?.status !== 'clarify'" class="form-row">
          <button v-if="canStart && !sourceBlocked" class="primary" :disabled="disabled || sourceLoading || resolving" @click="start">{{ busy ? '正在生成安排…' : '生成学习安排' }}</button>
          <p v-else-if="hasGoalChoices" class="muted" role="status">{{ sourceBlocked ? '请先处理上方的学习来源。' : '请选择一个学习范围并勾选确认，之后即可生成安排。' }}</p>
          <button v-else class="primary" :disabled="disabled || sourceLoading || resolving || !courseId || !goal.trim()" @click="startSession">{{ resolving ? '正在理解…' : '理解学习目标' }}</button>
        </div>
        <p v-else-if="bigGoal" class="muted">{{ bigGoalHint }}</p>
        </template>
        <p v-if="!catalogs.length && !loading && !catalogError" class="message">当前没有已就绪的学习资源，请检查课程图谱与资源准备状态。</p>
      </section>
      <section v-if="!goalSession?.plan" ref="chapterPanel" class="card chapter-summary">
        <div class="list-heading"><h2>章节学习清单</h2><router-link v-if="route.query.chapter" to="/student/knowledge">返回教材目录</router-link></div>
        <p class="muted">查看一章的小节就绪、本人证据与推荐顺序；每次只创建一个单节任务，不生成跨节巨型任务。独立验证仍是 2 道未受助变式。</p>
        <div class="form-row">
          <input v-model="chapterQuery" maxlength="120" placeholder="例如：第6章 图 / 图这一章" aria-label="章节名称" />
          <button :disabled="chapterLoading || !courseId || !chapterQuery.trim()" @click="loadChapterSummary()">{{ chapterLoading ? '正在读取…' : '查看章节序列' }}</button>
        </div>
        <p v-if="chapterError" class="message error">{{ chapterError }}</p>
        <template v-if="chapterSummary">
          <h3>{{ chapterSummary.chapter_name || chapterSummary.message }}</h3>
          <p v-if="chapterSummary.status !== 'resolved'" class="muted">{{ chapterSummary.message }}</p>
          <div v-if="chapterSummary.status !== 'resolved' && chapterSummary.options.length" class="target-list">
            <button v-for="option in chapterSummary.options" :key="option.section_uid" @click="chapterQuery = option.section_name; loadChapterSummary()">{{ option.section_name }}</button>
          </div>
          <template v-if="chapterSummary.status === 'resolved'">
            <p class="chapter-progress" role="status">
              已完成 {{ chapterSummary.progress.completed }} / {{ chapterSummary.progress.total }} · 进行中 {{ chapterSummary.progress.in_progress }} · 未开始 {{ chapterSummary.progress.not_started }}；独立验证通过 {{ chapterSummary.progress.verified }}。
              推荐顺序：进行中 → 薄弱/到期 → 未开始 → 已完成。
            </p>
            <div v-if="chapterSummary.route" class="message chapter-route">
              <h4>学习路线</h4>
              <p class="muted">{{ chapterSummary.route.message }} 按每次 {{ chapterSummary.route.minutes_per_session }} 分钟估算，共 {{ chapterSummary.route.total_minutes }} 分钟，约 {{ chapterSummary.route.estimated_sessions }} 次。</p>
              <ol>
                <li v-for="phase in chapterSummary.route.phases" :key="phase.phase_id">
                  <strong>{{ phase.title }}</strong>（{{ phase.total_minutes }} 分钟）<span class="muted">{{ phase.reason }} 阶段目标：{{ phase.milestone }}</span>
                </li>
              </ol>
              <button v-if="chapterSummary.route.next_step" :disabled="disabled || !courseId" @click="startRouteNext">
                开始路线下一步：{{ chapterSummary.route.next_step.section_name }}（{{ chapterActionLabels[chapterSummary.route.next_step.action] }}）
              </button>
            </div>
            <p v-if="!chapterSummary.sequence.length" class="muted">本章暂无可安排的小节。</p>
            <div v-for="step in chapterSummary.sequence" :key="step.section_uid" class="chapter-row" :class="{ recommended: step.order === 1 }">
              <div class="chapter-main">
                <strong><span class="chapter-order">{{ step.order }}</span>{{ step.section_name }}<span class="chapter-state">{{ chapterProgressLabels[step.progress.status] }} · {{ chapterVerificationLabels[step.progress.verification_status] }}</span></strong>
                <small>{{ chapterEvidenceText(step.section_uid) }}</small>
                <small>{{ chapterReadinessText(step.section_uid) }}</small>
                <small>推荐理由：{{ chapterReasonLabels[step.reason] }}<template v-if="step.priority"> · 优先级 {{ step.priority }}</template></small>
              </div>
              <div class="actions">
                <button :disabled="disabled || !courseId || sectionDiagnosisLoading" @click="diagnoseChapterStep(step)">{{ sectionDiagnosisLoading && diagnosisSectionUid === step.section_uid ? '正在诊断…' : '诊断本节' }}</button>
                <button :disabled="disabled || !courseId" @click="startChapterStep(step)">{{ chapterActionLabels[step.action] }}</button>
              </div>
            </div>
            <p class="muted">“继续本节”回到已保存任务；其他按钮会按该小节 UID 新建一个单节任务，确认安排后再开始。</p>
            <p v-if="sectionDiagnosisError" class="message error" role="alert">{{ sectionDiagnosisError }}</p>
            <article v-if="sectionDiagnosis" class="section-diagnosis" aria-live="polite">
              <div class="section-diagnosis-head">
                <h4>{{ sectionDiagnosis.section_name || '本节' }} · 证据诊断</h4>
                <button @click="closeSectionDiagnosis">收起</button>
              </div>
              <p v-if="sectionDiagnosis.status !== 'resolved'">{{ sectionDiagnosis.message }}</p>
              <template v-else>
                <p>{{ sectionDiagnosis.message }}</p>
                <template v-if="sectionDiagnosis.tutoring">
                  <p><strong>摘要：</strong>{{ sectionDiagnosis.tutoring.summary }}</p>
                  <p><strong>建议：</strong>{{ tutoringActionLabels[sectionDiagnosis.tutoring.next_action] }}</p>
                  <p v-if="sectionDiagnosis.tutoring.method"><strong>方法：</strong>{{ sectionDiagnosis.tutoring.method }}</p>
                  <p v-if="sectionDiagnosis.tutoring.rule_explanation"><strong>规则说明：</strong>{{ sectionDiagnosis.tutoring.rule_explanation }}</p>
                  <p v-if="sectionDiagnosis.tutoring.textbook_excerpt"><strong>教材摘录：</strong>{{ sectionDiagnosis.tutoring.textbook_excerpt }}</p>
                </template>
                <div v-if="sectionDiagnosis.recent_errors.length">
                  <h5>最近错题</h5>
                  <div v-for="error in sectionDiagnosis.recent_errors" :key="error.attempt_id" class="diagnosis-row">
                    <p>{{ error.question_description }}</p>
                    <p class="muted">你的答案 {{ error.student_answer }} · 正确答案 {{ error.correct_answer }}<template v-if="error.assisted"> · 使用过帮助</template></p>
                    <p v-if="error.explanation">规则说明：{{ error.explanation }}</p>
                  </div>
                </div>
                <p v-else class="muted">还没有本人错题记录。</p>
                <div v-if="sectionDiagnosis.stuck_points.length">
                  <h5>本人卡点</h5>
                  <div v-for="point in sectionDiagnosis.stuck_points" :key="point.id" class="diagnosis-row"><p>{{ point.description }}</p></div>
                </div>
                <div v-if="sectionDiagnosis.mistake_patterns.length">
                  <h5>错题共性</h5>
                  <div v-for="pattern in sectionDiagnosis.mistake_patterns" :key="pattern.id" class="diagnosis-row">
                    <p>{{ pattern.description }}</p><p v-if="pattern.suggestion" class="muted">{{ pattern.suggestion }}</p>
                  </div>
                </div>
                <div v-if="sectionDiagnosis.prerequisites.length">
                  <h5>前置能力</h5>
                  <ul><li v-for="prerequisite in sectionDiagnosis.prerequisites" :key="prerequisite.node_uid || prerequisite.node_name">{{ prerequisite.node_name }} · {{ prerequisiteLabels[prerequisite.status] }} · 掌握 {{ prerequisite.mastery_degree }} / 5<template v-if="prerequisite.relation">；{{ prerequisite.relation }}</template></li></ul>
                </div>
                <div v-if="sectionDiagnosis.tutoring && sectionDiagnosis.tutoring.sources.length">
                  <h5>来源</h5>
                  <ul><li v-for="source in sectionDiagnosis.tutoring.sources" :key="source.kind + source.id"><strong>{{ source.title }}</strong>（{{ sourceKindLabel(source.kind) }}）：{{ source.excerpt }}</li></ul>
                </div>
                <div class="section-ask">
                  <h5>AI 辅导本节（多轮）</h5>
                  <p class="muted">只带本节当前可见教材/规则、本人最近错题与前置能力；独立额度，不改变任务、掌握度或独立验证。</p>
                  <p v-if="sectionTutorHistoryLoading" class="muted" role="status">正在读取上次辅导…</p>
                  <div v-if="sectionTutorTurns.length" class="tutoring-thread" aria-live="polite">
                    <article v-for="turn in sectionTutorTurns" :key="turn.id" class="diagnosis-row">
                      <p class="muted">你：{{ turn.question }}</p>
                      <LearningMarkdown v-if="turn.answer" :content="turn.answer" />
                      <p v-if="turn.focus"><strong>本轮重点：</strong>{{ turn.focus }}</p>
                      <p v-if="turn.check_question"><strong>自检：</strong>{{ turn.check_question }}</p>
                      <p v-if="turn.error_analysis"><strong>错题分析（待核对）：</strong>{{ turn.error_analysis }}</p>
                      <ul v-if="turn.error_refs.length" class="muted">
                        <li v-for="ref in turn.error_refs" :key="ref.attempt_id">错题 {{ ref.index }}：{{ ref.question }}（你选 {{ ref.student_answer }}，正确 {{ ref.correct_answer }}）</li>
                      </ul>
                      <p v-if="turn.uncertainty" class="muted">仍不确定：{{ turn.uncertainty }}</p>
                      <p v-if="turn.followup" class="muted">可继续核对：{{ turn.followup }}</p>
                      <ul v-if="turn.citations.length">
                        <li v-for="source in turn.citations" :key="source.source_id"><strong>{{ source.title }}</strong>（{{ sourceKindLabel(source.kind) }}）：{{ source.excerpt }}</li>
                      </ul>
                    </article>
                  </div>
                  <p v-else-if="!sectionTutorHistoryLoading" class="muted">还没有本节辅导记录，可以从一个问题开始。</p>
                  <textarea v-model="sectionTutorQuestion" maxlength="1000" rows="2" placeholder="例如：为什么有向完全图有 n(n-1) 条弧？" :disabled="sectionTutorLoading" />
                  <div class="actions">
                    <button :disabled="sectionTutorLoading || !sectionTutorQuestion.trim()" @click="tutorSection()">{{ sectionTutorLoading ? '正在辅导…' : (sectionTutorTurns.length ? '继续追问' : '开始辅导') }}</button>
                    <button :disabled="sectionTutorLoading" @click="askSectionErrors">分析本节错题</button>
                    <button v-if="sectionTutorTurns.length" :disabled="sectionTutorLoading" @click="restartSectionTutoring">重新开始</button>
                    <button @click="askSectionInChat">去 AI 助学开放提问</button>
                    <span v-if="sectionTutorRemaining !== null" class="muted">今日还可问 {{ sectionTutorRemaining }} 次</span>
                  </div>
                  <p v-if="sectionTutorError" class="message error" role="alert">{{ sectionTutorError }}</p>
                </div>
                <p class="muted">完整辅导不绑定本次任务，不改变掌握度、复习项或独立验证；模型回答与错题分析仍需核对教材。</p>
                <p class="muted">诊断只读，不改变掌握度或任务；独立验证仍以 2 道未受助变式为准。</p>
              </template>
            </article>
          </template>
        </template>
      </section>
      <section class="task-list"><div class="list-heading"><h2>我的任务</h2><div class="actions"><button :class="{ selected: !finished }" @click="finished = false">进行中</button><button :class="{ selected: finished }" @click="finished = true">已完成 / 已结束</button></div></div>
        <p v-if="!visibleRuns.length && !loading && !listError" class="muted">这里还没有任务。</p>
        <button v-for="run in visibleRuns" :key="run.id" class="card task-card" @click="tasks.open(run)"><div><strong>{{ run.goal }}</strong><span>{{ statusLabel(run) }}</span></div>
          <small v-if="run.completion_policy.completion_mode === 'learned'">阅读/练习完成<span v-if="!run.confirmed_goal"> · {{ run.minutes }} 分钟</span></small>
          <small v-else>独立验证 {{ run.independent_passed }} / {{ checkCount(run) }}<span v-if="!run.confirmed_goal"> · {{ run.minutes }} 分钟</span></small></button>
      </section>
    </template>

    <template v-else>
      <button class="back" @click="overview"><ArrowLeft :size="15" />返回任务列表</button>
      <section v-if="currentRun.source" class="message" aria-label="任务学习来源">
        <p v-if="currentRun.source.kind === 'skill_tree'">原目标：{{ currentRun.source.target_name }} · 当前站：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
        <p v-else-if="currentRun.source.kind === 'review_item'">来源复习项：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
        <p v-else-if="currentRun.source.kind === 'plan_item'">来源计划项：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
        <p v-else>来源卡点：{{ currentRun.source.node_name }}。{{ currentRun.source.message }}</p>
        <button :disabled="returning" @click="returnToSource">{{ returning ? '正在核对原目标…' : returnRunLabel }}</button>
        <p v-if="currentRun.source.kind === 'skill_tree' && currentRun.status === 'completed'">本次当前站验证通过；整条路径是否达标，以返回后的最新掌握度为准。</p>
        <p v-if="['review_item', 'plan_item'].includes(currentRun.source.kind) && currentRun.status === 'completed'">本次验证通过；复习进度与计划核销仍以对应页面为准。</p>
        <template v-if="currentRun.source.kind === 'stuck_point' && currentRun.source.can_resolve">
          <p>本次验证通过。请根据自己的理解，确认原来的困惑是否已经解决。</p>
          <label><input v-model="sourceConfirm" type="checkbox" :disabled="disabled" />我确认原卡点已解决</label>
          <button :disabled="disabled || !sourceConfirm" @click="tasks.resolveSource">标记原卡点已解决</button>
        </template>
      </section>
      <section class="card task-header"><div><span class="muted">{{ statusLabel(currentRun) }}</span><h2>{{ currentRun.goal }}</h2>
          <p>完成依据：{{ currentRun.completion_policy.completion_description ?? '按当前安排完成活动，并满足服务端记录的验证要求。' }}</p>
          <p v-if="checkCount(currentRun) > 0" class="muted">独立验证进度 {{ currentRun.independent_passed }} / {{ checkCount(currentRun) }}；答错或使用帮助会自动换新变式，不计通过。</p></div>
        <div class="actions"><button v-if="currentRun.status === 'active'" :disabled="disabled" @click="tasks.control('pause')">暂停</button>
          <button v-if="currentRun.status === 'paused'" :disabled="disabled" @click="tasks.control('resume')">继续任务</button>
          <button v-if="!['completed', 'ended'].includes(currentRun.status)" :disabled="disabled" @click="endConfirm = true">结束本次任务</button></div>
      </section>
      <div v-if="endConfirm" class="message"><p>结束后保留已完成的学习与作答，未验证部分仍显示未完成。</p><div class="actions"><button class="primary" :disabled="disabled" @click="end">确认结束</button><button @click="endConfirm = false">继续学习</button></div></div>
      <details v-if="currentRun.explanation" class="card planning-explanation">
        <summary>规划依据与安排</summary>
        <p v-for="line in currentRun.explanation.analysis" :key="line">{{ line }}</p>
        <p>{{ currentRun.explanation.arrangement }}</p><p>{{ currentRun.explanation.completion }}</p>
        <small>{{ currentRun.explanation.basis_status }}</small>
        <p v-if="currentRun.scope === 'stack.lifo'" class="muted">这份安排不能确定具体卡点；作答后可在下方的作答诊断中核验相关前置能力，再查看针对性建议。</p>
      </details>
      <LearningDecisionHistory :run="currentRun" :disabled="disabled" @adjust="tasks.adjust" />
      <p v-if="currentRun.tutoring_budget" class="muted">本任务 AI 辅导还可请求 {{ currentRun.tutoring_budget.remaining }} 次<span v-if="currentRun.tutoring_budget.activity_limit">，每活动调用上限 {{ currentRun.tutoring_budget.activity_limit }} 次</span>；失败、超时及待确认请求均占调用额度。</p>
      <p v-if="currentRun.tutoring_budget?.reserved !== undefined" class="muted">已预留 {{ currentRun.tutoring_budget.reserved }} 次 · 已保存回答 {{ currentRun.tutoring_budget.completed }} 条 · 失败或过期 {{ currentRun.tutoring_budget.failed }} 次 · 待确认 {{ currentRun.tutoring_budget.pending }} 次。已知实际模型请求 {{ currentRun.tutoring_budget.known_model_requests }} 次，另有 {{ currentRun.tutoring_budget.unknown_reservations }} 次预留尚无可核验用量。已保存回答不代表已经掌握。</p>
      <label class="muted"><input v-model="relatedSources" type="checkbox" :disabled="disabled" /> 解释时补充相关资料并显示出处；未提交题仍只给提示</label>
      <p v-if="currentRun.confirmed_goal" class="muted">按目标版本 {{ currentRun.confirmed_goal.version }} 安排：{{ currentRun.confirmed_goal.plan.evidence }}。</p>
      <p v-else-if="currentRun.scope.startsWith('node:')" class="muted">通用任务辅导只使用当前活动、已提交回执和同图本人可见教材/审核资源；模型回答不代表已掌握，独立验证仍按 2 道未受助变式。</p>
      <section v-if="currentRun.status === 'awaiting_confirmation' && currentRun.proposal" class="card">
        <h2>本次安排</h2><p>{{ currentRun.proposal.goal_summary }}</p>
        <ol class="activity-list"><li v-for="(activity, index) in currentRun.proposal.activities" :key="index"><span>{{ modeLabels[activity.mode] }}</span>{{ activity.title }}</li></ol>
        <button class="primary" :disabled="disabled" @click="tasks.control('confirm')">确认并开始</button>
      </section>
      <section v-if="currentRun.status === 'planning'" class="card"><h2>正在生成安排</h2><p>任务已保存，稍后刷新可读取结果。</p><button :disabled="busy" @click="tasks.readCurrent">读取最新结果</button>
        <button v-if="(currentRun.agent_budget?.roles.planning ?? (4 - currentRun.planning_requests)) > 0" :disabled="disabled" @click="tasks.control('replan')">超时后重新规划</button></section>
      <section v-if="currentRun.gaps.length" class="card"><h2>需要处理</h2><p v-for="gap in currentRun.gaps" :key="gap">{{ gap }}</p>
        <button v-if="!currentRun.activities.length && (currentRun.agent_budget?.roles.planning ?? (4 - currentRun.planning_requests)) > 0" :disabled="disabled" @click="tasks.control('replan')">重新规划</button></section>
      <section v-if="pendingEffects.length" class="card"><h2>答案已保存，部分结果待同步</h2><p>恢复只补齐缺失的学习记录与进度。</p>
        <button v-for="activity in pendingEffects" :key="activity.id" :disabled="disabled" @click="tasks.recover(activity.attempt!.id)">恢复「{{ activity.title }}」结果</button></section>
      <section v-if="lastResult" ref="resultElement" class="card result" aria-live="polite"><h2>{{ lastResult.receipt.correct ? '本次作答正确' : '本次作答还需练习' }}</h2>
        <p v-if="resultActivity" class="muted">对应活动：{{ resultActivity.title }}</p>
        <p v-if="lastResult.receipt.assisted">本题使用过帮助，保留练习结果，独立验证需要另换新题。</p><LearningMarkdown :content="lastResult.explanation" />
        <div v-if="lastResult.diagnosis" class="diagnosis">
          <h3>规则诊断</h3>
          <p>{{ diagnosisFocusText }}</p>
          <p v-if="lastResult.diagnosis.focus !== 'correct'">你的答案：{{ lastResult.diagnosis.student_answer || '—' }}；正确答案：{{ lastResult.diagnosis.correct_answer || '—' }}</p>
          <p>方法：{{ lastResult.diagnosis.method || '见上方解析' }}</p>
        </div>
        <div class="effects"><span v-for="(state, effect) in lastResult.receipt.effects" :key="effect">{{ effectLabels[effect] ?? effect }}：{{ state === 'success' ? '已同步' : '待同步' }}</span></div></section>
      <section v-if="currentRun.status === 'active' && currentActivity && !pendingEffects.length" class="card execution">
        <div class="section-title"><BookOpen :size="18" /><h2>{{ currentActivity.title }}</h2><span>{{ modeLabels[currentActivity.mode] }}</span></div>
        <template v-if="view && view.activityId === currentActivity.id">
          <LearningMarkdown v-if="view.content.body" class="lesson" :content="view.content.body" />
          <template v-else><p class="question">{{ view.content.question_description }}</p>
            <label v-for="option in activityOptions" :key="option.key" class="option" :class="{ checked: choice === option.key }"><input v-model="choice" type="radio" name="learning-answer" :value="option.key" :disabled="disabled" />{{ option.text }}</label>
            <p v-if="hint" class="message hint"><Lightbulb :size="16" />{{ hint }}</p>
            <div class="actions"><button :disabled="disabled || !choice" class="primary" @click="tasks.submit(choice)">提交答案</button><button :disabled="disabled" @click="tasks.help">通用提示</button></div>
            <p v-if="currentActivity.attempt?.assisted" class="muted">已请求过本题帮助，本题记为辅助练习。</p>
            <p v-if="currentActivity.mode === 'independent_check'" class="muted">使用提示后，本题会作为辅助练习，系统将另选新题验证。</p>
          </template>
          <div class="tutor-form"><label :for="'tutor-' + currentActivity.id">对当前内容的疑问（选填）</label>
            <textarea :id="'tutor-' + currentActivity.id" v-model="questions[currentActivity.id]" rows="2" maxlength="1000" placeholder="描述你卡住的一步，也可以直接使用默认提问" :disabled="disabled" />
            <button :disabled="tutorDisabled(currentActivity.id)" @click="askCurrent">{{ currentActivity.attempt ? 'AI提示' : '解释这段内容' }}</button>
            <p :id="'tutor-status-' + currentActivity.id" class="muted" role="status">{{ tutoringAvailability(currentRun, currentActivity.id) }}</p>
          </div>
          <button v-if="view.content.body" class="primary" :disabled="disabled" @click="tasks.acknowledge">{{ readingActionLabel }}</button>
        </template>
        <button v-else class="primary" :disabled="disabled" @click="tasks.enter">{{ currentActivity.status === 'in_progress' ? '继续当前活动' : '进入活动' }}</button>
      </section>
      <section v-if="['completed', 'ended'].includes(currentRun.status)" class="card result" :class="{ completion: currentRun.status === 'completed' }">
        <div>
        <h2>{{ currentRun.status === 'completed' ? (currentRun.completion_policy.completion_mode === 'learned' ? '本次学习完成' : '本次范围独立验证通过') : '本次任务已结束' }}</h2>
        <p v-if="currentRun.confirmed_goal?.reading_only">已按确认范围完成阅读，本次不计独立通过。</p>
        <p v-else-if="currentRun.completion_policy.completion_mode === 'learned'">本次只完成阅读/练习；独立验证规则未接入，未判定独立验证通过。</p>
        <p v-else>独立验证：{{ currentRun.independent_passed }} / {{ checkCount(currentRun) }}</p>
        <p class="muted">此结论保留本次学习证据，长期掌握仍需后续复习。</p>
        </div>
        <img v-if="currentRun.status === 'completed'" class="completion-chick" :src="chickOriginal" alt="" />
      </section>
      <section v-if="currentRun.activities.length" class="card"><h2>任务进度</h2><ol class="activity-list"><li v-for="activity in currentRun.activities" :key="activity.id">
          <span>{{ activity.status === 'completed' ? '已完成' : activity.status === 'replaced' ? '已换题' : activity.status === 'in_progress' ? '当前活动' : '待完成' }}</span>{{ activity.title }}
          <small v-if="activity.attempt?.answer_saved">{{ activity.attempt.assisted ? '使用过帮助' : '未使用本题帮助' }} · {{ activity.attempt.correct ? '正确' : '需练习' }}</small>
          <LearningTutoringHistory :records="tutorsFor(activity.id)" :disabled="tutorDisabled(activity.id)" :can-reply="currentRun.status === 'active' && activity.id === currentRun.current_activity_id && (!activity.attempt || activity.attempt.status === 'open')" @followup="followup" @retry="retryTutoring" />
          <div v-if="activity.attempt?.status === 'synced'" class="tutor-form">
            <label :for="'explain-' + activity.id">对这次作答的疑问（选填）</label>
            <textarea :id="'explain-' + activity.id" v-model="questions['submitted:' + activity.id]" maxlength="1000" rows="2" placeholder="例如：我为什么会选错？" :disabled="disabled" />
            <button :disabled="tutorDisabled(activity.id)" @click="explainAttempt(activity.id, activity.attempt.id)">讲解这次作答</button>
            <p class="muted" role="status">{{ tutoringAvailability(currentRun, activity.id) }}</p>
            <p class="muted">讲解依据这次已提交作答，不修改原判分和验证结果。</p>
          </div>
          <LearningTutoringHistory :records="tutorsFor(activity.id, true)" :disabled="tutorDisabled(activity.id)" :can-reply="['active', 'completed', 'blocked'].includes(currentRun.status) && activity.attempt?.status === 'synced'" @followup="followup" @retry="retryTutoring" />
          <div v-if="activity.attempt?.answer_saved" class="diagnosis">
            <button :disabled="busy || reading || resultLoading" @click="tasks.readResult(activity.attempt!.id)">{{ resultLoading ? '正在读取作答…' : '查看作答结果与解析' }}</button>
            <button :disabled="disabled" @click="tasks.diagnose(activity.attempt!.id)">{{ diagnosesFor(activity.attempt.id).length ? '再次请求分析（成功结果会复用）' : '分析这次作答' }}</button>
            <p class="muted">只分析已提交作答；困难解释是暂定假设，建议不会自动修改任务。</p>
            <article v-for="diagnosis in diagnosesFor(activity.attempt.id)" :key="diagnosis.id" class="message" aria-live="polite">
              <h3>作答诊断 · {{ diagnosisLabels[diagnosis.status] }}</h3>
              <p v-if="!diagnosis.result?.teaching">{{ diagnosis.result?.summary }}</p>
              <template v-if="diagnosis.status === 'completed' && diagnosis.result">
                <LearningDiagnosisTeaching :record="diagnosis" :disabled="disabled || !['active','blocked','completed'].includes(currentRun.status)" @check="tasks.checkSkills(diagnosis.id, $event)" @update="tasks.diagnose(diagnosis.attempt_id)" />
                <p v-for="(observation, i) in diagnosis.result.observations" :key="observation.evidence_id">证据 {{ i + 1 }}：选择 {{ observation.answer }}，参考 {{ observation.reference_answer }}；{{ observation.correct ? '正确' : '错误' }}，{{ observation.assisted ? '使用过本题帮助' : '未使用本题帮助' }}。</p>
                <div v-for="(hypothesis, i) in (diagnosis.result.teaching ? [] : diagnosis.result.hypotheses)" :key="i"><p><strong>暂定解释 {{ i + 1 }}：</strong>{{ hypothesis.statement }}</p>
                  <p>依据：{{ hypothesis.supporting_evidence_ids.map(id => '证据 ' + ((diagnosis.result?.observations?.findIndex(o => o.evidence_id === id) ?? -1) + 1)).join('、') }}</p>
                  <p>仍不确定：{{ hypothesis.uncertainty }}（{{ hypothesis.confidence === 'low' ? '低' : '中等' }}置信度）</p></div>
                <p v-for="need in (diagnosis.result.assessment && !diagnosis.result.analysis_after_checks ? [] : diagnosis.result.verification_needs)" :key="need">还需核验：{{ need }}</p>
                <p v-if="!diagnosis.result.assessment || diagnosis.result.analysis_after_checks"><strong>下一步建议：</strong>{{ diagnosis.result.suggestion }}</p>
                <small>基于本次请求时的已提交记录 · {{ diagnosis.result.model }} · 刷新只读取已保存结果</small>
              </template>
              <p v-if="diagnosis.status === 'pending'">无需重复发起；可刷新读取。超过90秒仍未完成时可主动再次请求。</p>
              <p v-if="['failed', 'stale'].includes(diagnosis.status)">本次未形成可用结论；需要时主动再请求，失败也占用诊断预算。</p>
            </article>
          </div></li></ol></section>
    </template>
  </div>
</template>

<style scoped>
.learning-tasks { height: 100%; overflow-y: auto; padding: 28px 40px 64px; color: var(--text-primary); }
.chapter-summary input { flex: 1; min-width: 220px; padding: 10px 12px; color: var(--text-primary); background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 7px; font: inherit; font-size: 13px; }
.chapter-summary h3 { margin: 18px 0 10px; font-size: 15px; font-weight: 500; }
.chapter-progress { margin: 12px 0 6px; padding: 10px 12px; background: var(--bg-container); border: 1px solid var(--bg-divider); border-radius: 8px; }
.chapter-row { display: flex; align-items: center; justify-content: space-between; gap: 18px; padding: 14px 0; border-top: 1px solid var(--bg-divider); font-size: 13px; line-height: 1.8; }
.chapter-row > .chapter-main { flex: 1; min-width: 0; }
.chapter-row.recommended { padding-left: 10px; border-left: 2px solid var(--color-primary); }
.chapter-order { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; margin-right: 8px; border-radius: 50%; background: var(--bg-container); color: var(--color-primary); font-size: 11px; vertical-align: 1px; }
.chapter-state { margin-left: 8px; color: var(--color-primary); font-size: 12px; font-weight: 400; }
.chapter-row small { display: block; color: var(--text-tertiary); font-size: 12px; margin-top: 4px; }
.section-diagnosis { margin-top: 16px; padding: 16px; background: var(--bg-container); border: 1px solid var(--bg-divider); border-radius: 10px; }
.section-ask { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--bg-divider); }
.section-ask textarea { margin: 6px 0 0; min-height: 60px; }
.section-ask .actions { margin-top: 8px; }
.section-diagnosis-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.section-diagnosis h4 { margin: 0; font-size: 14px; font-weight: 500; }
.section-diagnosis h5 { margin: 16px 0 6px; font-size: 13px; font-weight: 500; }
.section-diagnosis p { margin: 6px 0; }
.section-diagnosis ul { margin: 6px 0; padding-left: 18px; color: var(--text-tertiary); font-size: 12px; line-height: 1.8; }
.diagnosis-row { padding: 10px 0; border-top: 1px solid var(--bg-divider); }
.tutor-form { margin: 16px 0; display: grid; gap: 10px; font-size: 13px; } .tutor-form button { justify-self: start; }
.diagnosis { margin: 14px 0 0 84px; } .diagnosis h3 { font-size: 14px; font-weight: 500; }
.learning-tasks > * { max-width: 1080px; margin-left: auto; margin-right: auto; }
.page-heading, .list-heading, .form-row, .task-card > div, .task-header { display: flex; align-items: center; justify-content: space-between; gap: 18px; }
.page-heading { margin-bottom: 26px; } h1 { font-size: 23px; font-weight: 500; } h2 { font-size: 17px; font-weight: 500; margin: 0 0 14px; }
p { font-size: 13px; line-height: 1.85; } button, select { font: inherit; font-size: 12px; }
button { border: 1px solid var(--bg-divider); background: var(--bg-secondary); color: var(--text-primary); border-radius: 7px; padding: 9px 14px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
button:hover:not(:disabled) { border-color: var(--color-primary); } button:disabled { opacity: .5; cursor: default; }
button.primary { background: var(--color-primary); color: var(--bg-primary); border-color: var(--color-primary); }
.actions, .section-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; } .section-title { margin-bottom: 16px; } .section-title h2 { margin: 0; }
.section-title > span, .muted, small { color: var(--text-tertiary); font-size: 12px; } .card { display: block; width: 100%; border: 1px solid var(--bg-divider); border-radius: 12px; background: var(--bg-secondary); padding: 25px; margin-bottom: 19px; text-align: left; }
textarea { box-sizing: border-box; width: 100%; resize: vertical; padding: 14px; color: var(--text-primary); background: var(--bg-primary); border: 1px solid var(--bg-divider); border-radius: 8px; font: inherit; line-height: 1.8; }
.form-row { margin-top: 15px; flex-wrap: wrap; } .form-row label { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; } select { padding: 6px; background: var(--bg-primary); color: var(--text-primary); border: 1px solid var(--bg-divider); border-radius: 5px; }
.scope-check { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-top: 18px; } input { accent-color: var(--color-primary); }
.target-list { display: grid; gap: 10px; margin-top: 14px; } .target-choice { display: block; border: 1px solid var(--bg-divider); border-radius: 8px; padding: 12px 14px; font-size: 13px; line-height: 1.7; cursor: pointer; } .target-choice.checked { border-color: var(--color-primary); } .target-choice input { margin-right: 8px; } .target-choice small { display: block; margin-left: 22px; }
.message { padding: 13px 17px; background: var(--bg-container); border: 1px solid var(--bg-divider); border-radius: 8px; line-height: 1.8; font-size: 13px; margin-bottom: 18px; } .error { color: var(--color-danger, #ef8888); } .pending { display: flex; justify-content: space-between; align-items: center; gap: 15px; }
.task-list { margin-top: 30px; } .task-card strong { font-weight: 500; font-size: 15px; } .task-card span { color: var(--color-primary); font-size: 12px; } .task-card small { display: block; margin-top: 13px; } .list-heading { margin-bottom: 15px; }
.selected { border-color: var(--color-primary); } .back { display: flex; margin: 0 0 18px; border: 0; padding-left: 0; background: none; } .task-header { align-items: flex-start; } .task-header h2 { margin-top: 8px; } .task-header p { margin-bottom: 0; }
.activity-list { padding: 0; list-style: none; margin: 20px 0; } .activity-list li { padding: 12px 0; border-bottom: 1px solid var(--bg-divider); font-size: 13px; line-height: 1.8; } .activity-list li > span { display: inline-block; min-width: 84px; color: var(--color-primary); font-size: 12px; } .activity-list small { display: block; margin-left: 84px; }
.question { white-space: pre-wrap; } .lesson, .question { line-height: 1.95; font-size: 14px; margin-bottom: 24px; } .option { display: flex; align-items: flex-start; gap: 10px; border: 1px solid var(--bg-divider); border-radius: 8px; padding: 14px; margin-bottom: 10px; cursor: pointer; font-size: 13px; } .checked { border-color: var(--color-primary); } .execution .actions { margin-top: 22px; } .hint { display: flex; align-items: flex-start; gap: 8px; margin-top: 20px; } .effects { display: flex; flex-wrap: wrap; gap: 10px 20px; color: var(--text-tertiary); font-size: 11px; } .result > svg { color: var(--color-primary); margin-bottom: 14px; }
.completion { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; }
.completion-chick { width: clamp(72px, 24vw, 220px); max-width: 100%; height: auto; border-radius: 10px; }
@media (max-width: 680px) {
  .learning-tasks { padding: 20px 16px 40px; overflow-wrap: anywhere; }
  .card { padding: 18px; }
  .task-header, .pending, .chapter-row { align-items: flex-start; flex-direction: column; }
  .page-heading, .list-heading { align-items: flex-start; flex-wrap: wrap; gap: 12px; }
  .activity-list small, .diagnosis { margin-left: 0; }
  .form-row label, .form-row select { min-width: 0; max-width: 100%; }
  .scope-check { align-items: flex-start; }
  .scope-check input { flex: none; }
  .chapter-summary input { max-width: 100%; }
  .option input { flex-shrink: 0; }
  button { max-width: 100%; }
}
</style>
