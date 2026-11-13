import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  learningRunsApi, type ConfirmedGoalStep, type LearningRun,
  type LearningTutoring, type SectionDiagnosis,
} from '@/api/learningRuns'
import { useLearningGoal } from './useLearningGoal'
import { useLearningSourceGoal } from './useLearningSourceGoal'
import { useSectionTutoring } from './useSectionTutoring'
import { loadSkillSourceReturn } from '@/utils/skillPath'
import { useLearningRuns } from './useLearningRuns'
import { tutoringUnavailable } from './tutoringFeedback'
import { useAuthStore } from '@/stores/auth'
import { resolveWorkspaceStage, type WorkspaceStage } from './workspaceStage'

export type WorkspaceMobileTab = 'chat' | 'route' | 'study'

/**
 * 学习工作台的共享状态层。
 * 页面只负责布局，目标对话、路线、活动、诊断、辅导和历史组件共享同一组服务端状态；
 * 所有写操作仍走 useLearningRuns 的受控命令，不在本层新增学习行为。
 */
export function useLearningWorkspace() {
  const router = useRouter()
  const route = useRoute()
  const auth = useAuthStore()
  const tasks = useLearningRuns()
  const {
    runs, runsHasMore, loadingMore, catalogs, catalogError, listError, currentRun, currentActivity, view,
    busy, loading, reading, resultLoading, requestedTask, pending, pendingEffects,
    error, notice, hint, lastResult,
  } = tasks

  const goal = ref('')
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

  const sectionDiagnosis = ref<SectionDiagnosis | null>(null)
  const sectionDiagnosisLoading = ref(false)
  const sectionDiagnosisError = ref('')
  const diagnosisSectionUid = ref('')
  let sectionDiagnosisEpoch = 0
  const {
    sectionTutorTurns, sectionTutorQuestion, sectionTutorLoading, sectionTutorHistoryLoading,
    sectionTutorError, sectionTutorRemaining,
    resetSectionTutor, loadSectionTutoring, tutorSection, askSectionErrors,
    restartSectionTutoring, askSectionInChat,
  } = useSectionTutoring(computed(() => currentRun.value?.course_id ?? courseId.value), diagnosisSectionUid, sectionDiagnosis, auth, router)

  const choice = ref('')
  const resultActivity = computed(() => currentRun.value?.activities.find(a => a.id === lastResult.value?.receipt.activity_id))
  const diagnosisFocusText = computed(() => {
    const focus = lastResult.value?.diagnosis?.focus
    if (focus === 'wrong') return '本题未通过：先对照规则与正确答案，再换新变式练习。'
    if (focus === 'assisted') return '本题使用过帮助：保留练习结果，独立验证会另换新变式。'
    if (focus === 'correct') return '本题规则判断正确，可继续下一个活动。'
    return ''
  })

  const {
    understanding, goalSession, clarificationAnswer, resolution, targetResolution, goalScope,
    selectedScope, selectedTargetUid, selectedSectionUid, selectedTarget, sectionOptions,
    targetCandidates, resolving, selectedTopic, confirmedScope, targetConfirmed,
    resolve, startSession, clarify, restoreSession, selectSection, acceptConfirmedSession,
    clearGoalInput, restoreGoalInput, resetGoal, editGoal,
  } = useLearningGoal(goal, courseId, error)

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
  const bigGoal = computed(() => !!goalScope.value && (
    goalScope.value.kind === 'chapter' || goalScope.value.kind === 'chapters'
    || goalScope.value.kind === 'sections' || goalScope.value.kind === 'course'
    || goalScope.value.status === 'unsupported'
  ))
  const bigGoalHint = computed(() => goalScope.value?.status === 'unsupported'
    ? '当前目标不在可安排范围内，请按上方提示补充，或改用明确的小节/章节/整门课范围。'
    : '已按多节/多章/整章/整门课识别；确认目标后可在已确认路线中开始本节。')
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
  const labels: Record<string, string> = { planning: '正在生成安排', awaiting_confirmation: '待确认安排', active: '进行中', paused: '已暂停', completed: '本次验证通过', ended: '已主动结束', blocked: '需要处理' }
  const modeLabels: Record<string, string> = { learn: '学习', practice: '练习', independent_check: '独立验证' }
  const effectLabels: Record<string, string> = { answer_saved: '答案保存', grading: '判分', mastery: '掌握度', review: '复习队列', plan: '已有计划核对', profile: '学习画像刷新', task_progress: '任务推进' }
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
      return `${base}。已识别为整章目标：${scope.chapter_name ?? '本章'}；确认目标后生成本章路线。`
    }
    if (scope?.kind === 'chapters' && scope.status === 'resolved') {
      const names = scope.options.map(item => item.name).join('、')
      return `${base}。已识别为多章目标：${names || '多个章节'}；确认目标后生成多章路线。`
    }
    if (scope?.kind === 'sections' && scope.status === 'resolved') {
      const names = scope.options.map(item => item.name).join(' → ')
      return `${base}。已识别为顺序小节目标：${names || '多个小节'}；确认目标后按顺序逐节开始。`
    }
    if (scope?.kind === 'course' && scope.status === 'resolved') {
      return `${base}。已识别为整门课目标；确认目标后生成课程路线。`
    }
    if (!source.value && targetResolution.value?.status === 'resolved' && targetResolution.value.candidates.length) {
      return `${base}。已解析到可安排的通用知识点，请选择并确认。`
    }
    if (!source.value && targetResolution.value && targetResolution.value.status !== 'resolved') {
      return `${base}。${targetResolution.value.message}`
    }
    if (resolution.value?.status === 'resolved') return `${base}。${resolution.value.message}`
    const scopeLabels = scopeChoices.value.map(item => item.scope_label).join('、')
    return `${base}。当前专题尚未接入审核资源；目前可用：${scopeLabels}。你可以先选择其中一个专题继续。`
  })
  function checkCount(run: LearningRun) { return run.completion_policy.required_distinct_new_variants ?? run.completion_policy.required_distinct_new_trees ?? 2 }
  const endConfirm = ref(false)
  const finished = ref(false)
  const resumableRun = computed(() => tasks.resumeSuggestion.value ?? runs.value
    .filter(run => ['active', 'paused', 'awaiting_confirmation'].includes(run.status))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0] ?? null)
  const visibleRuns = computed(() => runs.value.filter(r => finished.value === ['completed', 'ended'].includes(r.status)))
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
    if (activity) return askActivity(activity.id)
  }
  function askActivity(activityId: string) {
    const activity = currentRun.value?.activities.find(item => item.id === activityId)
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

  const diagnosisOpen = ref(false)
  const diagnosisAttemptId = ref('')
  const tutoringOpen = ref(false)
  const tutoringActivityId = ref('')
  const historyOpen = ref(false)
  const mobileTab = ref<WorkspaceMobileTab>('chat')
  const tutoringActivity = computed(() => currentRun.value?.activities.find(a => a.id === tutoringActivityId.value) ?? null)
  const stage = computed<WorkspaceStage>(() => resolveWorkspaceStage({
    hasRun: !!currentRun.value,
    runStatus: currentRun.value?.status ?? null,
    hasGoalPlan: !!goalSession.value?.plan,
    hasLastResult: !!lastResult.value,
    currentActivityStatus: currentActivity.value?.status ?? null,
  }))
  const boundGoal = computed(() => currentRun.value
    ? (currentRun.value.confirmed_goal ? {
        id: currentRun.value.confirmed_goal.session_id,
        version: currentRun.value.confirmed_goal.version,
        courseId: currentRun.value.course_id,
      } : null)
    : goalSession.value?.confirmed && courseId.value ? {
        id: goalSession.value.id, version: goalSession.value.confirmed.version, courseId: courseId.value,
      } : null)
  const latestDiagnosableAttempt = computed(() => currentRun.value?.activities.reduce<string | null>(
    (previous, activity) => activity.attempt?.answer_saved ? activity.attempt.id : previous, null,
  ) ?? null)
  const canOpenRunDiagnosis = computed(() => !!(currentRun.value?.section_uid || latestDiagnosableAttempt.value))

  watch(catalogs, list => { if (!list.some(c => c.course_id === courseId.value)) courseId.value = list[0]?.course_id ?? null })
  watch(courseId, () => {
    resetSectionDiagnosis()
  })
  watch(courseId, async value => { if (value) { await nextTick(); void restoreSession() } })
  watch(view, () => { choice.value = '' })
  watch(() => currentRun.value?.id, value => {
    endConfirm.value = false
    sourceConfirm.value = false
    choice.value = ''
    questions.value = {}
    if (value) { mobileTab.value = 'study'; closeDrawers() }
    else { mobileTab.value = 'chat'; closeDrawers() }
    if (!value) void tasks.load()
  })
  watch(() => auth.token, () => {
    goal.value = ''
    choice.value = ''
    confirmedScope.value = false
    endConfirm.value = false
    resetSectionDiagnosis()
    closeDrawers()
    mobileTab.value = 'chat'
  }, { flush: 'sync' })
  onMounted(() => { void tasks.load() })
  watch([catalogs, () => route.query.chapter, () => route.query.course], ([list, chapter, course]) => {
    if (typeof chapter !== 'string' || !chapter.trim() || chapter.length > 120 || typeof course !== 'string'
      || route.query.task || sourceRequested.value || !list.some(item => item.course_id === Number(course))) return
    courseId.value = Number(course)
    goal.value = `带我复习${chapter}`
    void router.replace({ path: '/student/plan', query: { course } })
  }, { immediate: true })

  function start() {
    if (bigGoal.value || sourceLoading.value || sourceBlocked.value || !courseId.value || !goal.value.trim() || !canStart.value) return
    if (targetReady.value && selectedTarget.value) {
      void tasks.create(goal.value, courseId.value, true, `node:${selectedTarget.value.node_uid}`, undefined)
    } else if (selectedTopic.value) {
      void tasks.create(goal.value, courseId.value, true, selectedScope.value, source.value?.source)
    }
  }
  async function selectGoalChapter(name: string) {
    const choice = name.trim()
    if (!choice) return
    if (goalSession.value && ['clarify', 'intent'].includes(goalSession.value.status)) {
      clarificationAnswer.value = choice
      await clarify()
      return
    }
    goal.value = `${goal.value.trim()} ${choice}`.trim()
    await startSession()
  }
  async function startConfirmedStep(step: ConfirmedGoalStep) {
    const binding = boundGoal.value
    if (!binding || disabled.value || resolving.value) return
    if (step.run_id) {
      if (step.run_id === currentRun.value?.id) return showStudy()
      await router.push({ path: '/student/plan', query: { task: step.run_id } })
      return
    }
    await tasks.create(step.title, binding.courseId, true, step.scope, undefined, {
      session_id: binding.id, version: binding.version,
      ...(step.action_option_id ? { action_option_id: step.action_option_id } : {}),
      ...(step.method ? { method: step.method } : {}),
    })
  }
  async function diagnoseSection(sectionUid: string, course = currentRun.value?.course_id ?? courseId.value) {
    if (!course || !sectionUid) return
    const epoch = ++sectionDiagnosisEpoch
    diagnosisAttemptId.value = ''
    diagnosisSectionUid.value = sectionUid
    diagnosisOpen.value = true
    sectionDiagnosisLoading.value = true
    sectionDiagnosisError.value = ''
    sectionDiagnosis.value = null
    resetSectionTutor()
    try {
      const diagnosis = await learningRunsApi.diagnoseSection(course, sectionUid)
      if (epoch !== sectionDiagnosisEpoch) return
      sectionDiagnosis.value = diagnosis
      if (diagnosis.status === 'resolved') void loadSectionTutoring(sectionUid)
    } catch {
      if (epoch === sectionDiagnosisEpoch) sectionDiagnosisError.value = '本节诊断读取失败，请重试。'
    } finally {
      if (epoch === sectionDiagnosisEpoch) sectionDiagnosisLoading.value = false
    }
  }
  function diagnoseCurrentSection() {
    const sectionUid = currentRun.value?.section_uid
    if (sectionUid) return diagnoseSection(sectionUid)
    if (latestDiagnosableAttempt.value) openDiagnosis(latestDiagnosableAttempt.value)
  }
  function resetSectionDiagnosis() {
    ++sectionDiagnosisEpoch
    sectionDiagnosisLoading.value = false
    sectionDiagnosis.value = null
    sectionDiagnosisError.value = ''
    diagnosisSectionUid.value = ''
    resetSectionTutor()
  }
  function overview() {
    resetGoal()
    void router.push('/student/plan')
  }
  async function end() { await tasks.control('end'); endConfirm.value = false }

  function openDiagnosis(attemptId: string) {
    diagnosisAttemptId.value = attemptId
    resetSectionDiagnosis()
    diagnosisOpen.value = true
  }
  function closeDiagnosisDrawer() {
    diagnosisOpen.value = false
    diagnosisAttemptId.value = ''
    resetSectionDiagnosis()
  }
  function openTutoring(activityId: string) {
    tutoringActivityId.value = activityId
    tutoringOpen.value = true
  }
  function closeTutoringDrawer() {
    tutoringOpen.value = false
    tutoringActivityId.value = ''
  }
  function openHistory() { historyOpen.value = true }
  function closeHistory() { historyOpen.value = false }
  function closeDrawers() {
    closeDiagnosisDrawer()
    closeTutoringDrawer()
    closeHistory()
  }
  async function selectMobileTab(tab: WorkspaceMobileTab) {
    if (mobileTab.value === tab) return
    mobileTab.value = tab
    await nextTick()
    document.querySelector('.learning-workspace')?.scrollTo({ top: 0 })
  }
  function showStudy() { return selectMobileTab('study') }
  async function showRoute() {
    await selectMobileTab('route')
    document.getElementById('workspace-route')?.focus()
  }

  return {
    router, route, tasks,
    runs, runsHasMore, loadingMore, catalogs, catalogError, listError, currentRun, currentActivity, view,
    busy, loading, reading, resultLoading, requestedTask, pending, pendingEffects,
    error, notice, hint, lastResult, resultActivity, diagnosisFocusText,
    goal, courseId,
    sectionDiagnosis, sectionDiagnosisLoading, sectionDiagnosisError, diagnosisSectionUid,
    sectionTutorTurns, sectionTutorQuestion, sectionTutorLoading, sectionTutorHistoryLoading,
    sectionTutorError, sectionTutorRemaining,
    choice, endConfirm, finished, visibleRuns, resumableRun, questions, relatedSources,
    sourceLoading, sourceError, sourceReady, source, sourceRequested, sourceKind, sourceDraftLabel,
    returnDraftLabel, returnRunLabel, returning, sourceConfirm, sourceBlocked,
    understanding, goalSession, clarificationAnswer, resolution, targetResolution, goalScope,
    selectedScope, selectedTargetUid, selectedSectionUid, selectedTarget, sectionOptions,
    targetCandidates, resolving, selectedTopic, confirmedScope, targetConfirmed,
    courses, scopeChoices, generalTargets, targetActionHint, targetReady, legacyReady,
    scopeChapterOptions, bigGoal, bigGoalHint, canStart, hasGoalChoices,
    readingActionLabel, activityOptions, goalMessage, disabled, busyText,
    gapLabels, gapText, chapterReasonLabels, prerequisiteLabels, tutoringActionLabels, labels, modeLabels, effectLabels,
    diagnosisLabels, statusLabel, checkCount,
    diagnosisOpen, diagnosisAttemptId, tutoringOpen, tutoringActivityId, tutoringActivity, historyOpen, mobileTab, stage,
    readSource, detachSource, returnToSource, returnDraft, start, resolve, startSession, clarify,
    restoreSession, selectSection, acceptConfirmedSession, clearGoalInput, restoreGoalInput, resetGoal, editGoal,
    startConfirmedStep, selectGoalChapter, boundGoal, showRoute, canOpenRunDiagnosis, latestDiagnosableAttempt,
    diagnoseSection, diagnoseCurrentSection, openCurrentSectionDiagnosis: diagnoseCurrentSection,
    loadSectionTutoring, tutorSection, askSectionErrors, restartSectionTutoring, askSectionInChat,
    tutorsFor, tutorDisabled, askCurrent, askActivity, explainAttempt, followup, retryTutoring, diagnosesFor,
    overview, end, openDiagnosis, closeDiagnosisDrawer, openTutoring, closeTutoringDrawer,
    openHistory, closeHistory, closeDrawers, selectMobileTab, sourceKindLabel,
  }
}

export type LearningWorkspaceContext = ReturnType<typeof useLearningWorkspace>
