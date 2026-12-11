import { computed, onScopeDispose, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useRoute, useRouter } from 'vue-router'
import { learningRunsApi, type ActivityContent, type ConfirmedGoalRef, type GeneralDiagnosis, type LearningCatalog, type LearningMutationResult, type LearningReceipt, type LearningRun, type LearningSourceRef, type WarmupResult } from '@/api/learningRuns'
import { fetchCourseCatalog, type CourseCatalogItem } from '@/api/catalog'
import { accountStorageKey } from '@/utils/accountSession'
import { workspaceBasePath } from './workspaceRoute'

interface PendingMutation { path: string; body: Record<string, unknown> }
const allowedPath = /^\/learning\/(runs(?:\/[a-f0-9-]{36}\/(commands|source\/resolve|adjustments\/[a-f0-9-]{36}\/(confirm|dismiss)))?|activities\/[a-f0-9-]{36}\/(enter|acknowledge|tutor|warmup-check)|attempts\/[a-f0-9-]{36}\/(submit|help|recover|diagnose|tutor|retry-practice|replace)|diagnoses\/[a-f0-9-]{36}\/checks)$/

/** 服务端是进度来源；本机只暂存未确认请求，刷新与切号不会重放学习行为。 */
export function useLearningRuns() {
  const auth = useAuthStore()
  const route = useRoute()
  const router = useRouter()
  function taskLocation(task?: string) {
    return { path: workspaceBasePath(route.path), query: task ? { task } : {} }
  }
  const runs = ref<LearningRun[]>([])
  const runsHasMore = ref(false)
  const resumeSuggestion = ref<LearningRun | null>(null)
  const loadingMore = ref(false)
  let runsLoaded = 0
  const catalogs = ref<LearningCatalog[]>([])
  const courseCatalog = ref<CourseCatalogItem[]>([])
  const catalogError = ref('')
  const courseCatalogError = ref('')
  const listError = ref('')
  const currentRun = ref<LearningRun | null>(null)
  const view = ref<{ activityId: string; content: ActivityContent } | null>(null)
  const pending = ref<PendingMutation | null>(null)
  const busy = ref(false)
  const loading = ref(false)
  const reading = ref(false)
  const resultLoading = ref(false)
  const error = ref('')
  const notice = ref('')
  const hint = ref('')
  const lastResult = ref<{ receipt: LearningReceipt; explanation: string; diagnosis?: GeneralDiagnosis; canRetryPractice?: boolean } | null>(null)
  const lastWarmup = ref<WarmupResult | null>(null)
  const deletingId = ref('')
  const deleteError = ref('')
  const currentActivity = computed(() => currentRun.value?.activities.find(a => a.id === currentRun.value?.current_activity_id) ?? null)
  const pendingEffects = computed(() => currentRun.value?.activities.filter(a => a.attempt?.status === 'graded') ?? [])
  let disposed = false
  let polling: ReturnType<typeof setTimeout> | undefined
  function stopPolling() { if (polling) clearTimeout(polling); polling = undefined }
  function schedulePolling() {
    stopPolling()
    if (disposed) return
    if (!currentRun.value?.decisions?.some(d => ['queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'].includes(d.status)) || currentRun.value.status !== 'active') return
    polling = setTimeout(async () => {
      if (!busy.value && !reading.value) await readCurrent()
      schedulePolling()
    }, 2500)
  }
  let epoch = 0
  let navigation = 0
  let readRequest = 0
  let loadRequest = 0
  let resultRequest = 0
  const requestedTask = computed(() => typeof route.query.task === 'string' ? route.query.task : null)
  // 离页后只保留已存的未确认命令，迟到结果不得再导航或更新界面。
  onScopeDispose(() => { epoch += 1; disposed = true; stopPolling() })

  function storageKey() {
    try { return accountStorageKey('learning-pending:v1') } catch { return null }
  }
  function storePending() {
    try {
      const key = storageKey()
      if (!key) return
      if (pending.value) localStorage.setItem(key, JSON.stringify(pending.value))
      else localStorage.removeItem(key)
    } catch { notice.value = '未能保存本机重试信息，请保持本页并核对服务端任务状态。' }
  }
  function restorePending() {
    try {
      const key = storageKey()
      const value = JSON.parse(key ? localStorage.getItem(key) ?? 'null' : 'null')
      if (value && typeof value.path === 'string' && allowedPath.test(value.path) && value.body && typeof value.body === 'object' && !Array.isArray(value.body)) pending.value = value
    } catch { pending.value = null }
  }
  function adopt(run: LearningRun) {
    if (currentRun.value?.id === run.id && currentRun.value.version > run.version) return
    currentRun.value = run
    if (resumeSuggestion.value?.id === run.id && !['active', 'paused', 'awaiting_confirmation'].includes(run.status)) {
      resumeSuggestion.value = null
    }
    schedulePolling()
    const index = runs.value.findIndex(r => r.id === run.id)
    if (index < 0) runs.value.unshift(run)
    else runs.value[index] = run
    if (view.value && (view.value.activityId !== run.current_activity_id || currentActivity.value?.attempt?.answer_saved)) view.value = null
  }
  function mergeRunPage(page: LearningRun[]) {
    const known = new Map(runs.value.map(run => [run.id, run]))
    for (const run of page) {
      const previous = known.get(run.id)
      if (!previous || previous.version <= run.version) known.set(run.id, run)
    }
    runs.value = [...known.values()]
  }
  async function readCurrent() {
    const request = ++readRequest
    const id = typeof route.query.task === 'string' ? route.query.task : null
    if (!id) { currentRun.value = null; view.value = null; reading.value = false; return }
    const started = epoch
    reading.value = true
    error.value = ''
    try {
      const run = await learningRunsApi.read(id)
      if (started === epoch && request === readRequest && route.query.task === id) adopt(run)
    } catch (failure: any) {
      if (started === epoch && request === readRequest && route.query.task === id) {
        currentRun.value = null
        view.value = null
        error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '任务读取失败，请重试。'
      }
    } finally { if (started === epoch && request === readRequest) reading.value = false }
  }
  async function load() {
    const request = ++loadRequest
    const started = epoch
    loading.value = true
    error.value = ''
    catalogError.value = ''
    courseCatalogError.value = ''
    listError.value = ''
    const current = () => started === epoch && request === loadRequest
    try {
      // 各读口独立完成；新建目录或列表故障不能阻断指定任务恢复。
      await Promise.all([
        learningRunsApi.catalogs().then(value => {
          if (current()) catalogs.value = value
        }, () => {
          if (!current()) return
          catalogs.value = []
          catalogError.value = '专题目录读取失败，暂不能新建目标；已有任务仍可继续。'
        }),
        fetchCourseCatalog().then(value => {
          if (current()) courseCatalog.value = value
        }, () => {
          if (!current()) return
          courseCatalog.value = []
          courseCatalogError.value = '课程目录读取失败；已有任务仍可继续。'
        }),
        learningRunsApi.list({ limit: 20, offset: 0 }).then(value => {
          if (!current()) return
          mergeRunPage(value)
          runsLoaded = value.length
          runsHasMore.value = value.length === 20
        }, () => {
          if (current()) listError.value = '任务列表读取失败，请刷新重试；已打开的任务仍可继续。'
        }),
        !requestedTask.value ? learningRunsApi.list({ limit: 1, resumable: true }).then(value => {
          if (current()) resumeSuggestion.value = value.find(run =>
            ['active', 'paused', 'awaiting_confirmation'].includes(run.status)) ?? null
        }, () => { if (current()) resumeSuggestion.value = null }) : undefined,
        readCurrent(),
      ])
    } finally { if (current()) loading.value = false }
  }
  async function loadMore() {
    if (loadingMore.value || !runsHasMore.value) return
    const started = epoch
    loadingMore.value = true
    listError.value = ''
    try {
      const page = await learningRunsApi.list({ limit: 20, offset: runsLoaded })
      if (started !== epoch) return
      mergeRunPage(page)
      runsLoaded += page.length
      runsHasMore.value = page.length === 20
    } catch {
      if (started === epoch) listError.value = '更多任务读取失败，请重试。'
    } finally {
      if (started === epoch) loadingMore.value = false
    }
  }
  async function readResult(attemptId: string) {
    const taskId = currentRun.value?.id
    if (!taskId || busy.value || !currentRun.value?.activities.some(a => a.attempt?.id === attemptId && a.attempt.answer_saved)) return
    const started = epoch
    const startedNavigation = navigation
    const request = ++resultRequest
    resultLoading.value = true
    error.value = ''
    try {
      const result = await learningRunsApi.result(attemptId)
      if (started !== epoch || startedNavigation !== navigation || request !== resultRequest || currentRun.value?.id !== taskId) return
      // 查看历史回执不回写任务版本、不改变当前活动或重放学习行为。
      if (result.run.id === taskId && result.receipt?.id === attemptId) {
        lastResult.value = { receipt: result.receipt, explanation: result.explanation ?? '', diagnosis: result.diagnosis,
          ...(result.can_retry_practice ? { canRetryPractice: true } : {}) }
      }
    } catch (failure: any) {
      if (started === epoch && startedNavigation === navigation && request === resultRequest) {
        error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '作答结果读取失败，请重试查看。'
      }
    } finally { if (started === epoch && request === resultRequest) resultLoading.value = false }
  }
  async function mutate(operation: PendingMutation) {
    if (busy.value || !allowedPath.test(operation.path)) return
    const started = epoch
    const startedNavigation = navigation
    const startedTask = route.query.task
    // 写操作开始前的读请求不能在写回后覆盖新状态。
    readRequest += 1
    reading.value = false
    resultRequest += 1
    resultLoading.value = false
    busy.value = true
    error.value = ''
    pending.value = operation
    storePending()
    let adopted: LearningRun | null = null
    try {
      const result = await learningRunsApi.mutate(operation.path, operation.body)
      if (started !== epoch) return
      pending.value = null
      storePending()
      if (navigation !== startedNavigation) return
      if (/\/(diagnose|tutor|checks)$/.test(operation.path) && route.query.task !== startedTask) return
      readRequest += 1
      reading.value = false
      const wrapped = 'run' in result ? result as LearningMutationResult : null
      const run = wrapped ? wrapped.run : result as LearningRun
      if (currentRun.value?.id === run.id && currentRun.value.version > run.version) return
      adopt(run)
      adopted = run
      if (wrapped && 'content' in wrapped) {
        if (operation.path.endsWith('/enter')) lastResult.value = null
        view.value = wrapped.content && run.current_activity_id ? { activityId: run.current_activity_id, content: wrapped.content } : null
        hint.value = ''
      }
      if (wrapped?.hint) hint.value = wrapped.hint
      if (wrapped?.receipt) lastResult.value = { receipt: wrapped.receipt, explanation: wrapped.explanation ?? '', diagnosis: wrapped.diagnosis,
        ...(wrapped.can_retry_practice ? { canRetryPractice: true } : {}) }
      if (operation.path.endsWith('/retry-practice')) lastResult.value = null
      if (wrapped?.notice) notice.value = wrapped.notice
      if (wrapped?.warmup) lastWarmup.value = wrapped.warmup
      if (route.query.task !== run.id) await router.push(taskLocation(run.id))
    } catch (failure: any) {
      if (started !== epoch) return
      const status = failure.response?.status
      if (status && status >= 400 && status < 500) {
        pending.value = null
        storePending()
      }
      if (navigation !== startedNavigation) return
      if (/\/(diagnose|tutor)$/.test(operation.path) && route.query.task !== startedTask) return
      error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail
        : '未收到操作结果。请重试同一次请求，或刷新读取已保存状态。'
      if (status === 409) {
        view.value = null
        const conflict = error.value
        await readCurrent()
        if (started === epoch && navigation === startedNavigation && !error.value) error.value = conflict
      }
    } finally { if (started === epoch) busy.value = false }
    return adopted
  }
  function command(path: string, extra: Record<string, unknown> = {}) {
    if (!currentRun.value || pending.value || reading.value) return
    return mutate({ path, body: { request_id: crypto.randomUUID(), expected_version: currentRun.value.version, ...extra } })
  }
  async function create(goal: string, courseId: number, scopeConfirmed: boolean, scope = 'binary_tree.inorder', source?: LearningSourceRef, confirmedGoal?: ConfirmedGoalRef) {
    if (pending.value || loading.value || catalogError.value || !goal.trim() || !scopeConfirmed) return
    const run = await mutate({ path: '/learning/runs', body: { request_id: crypto.randomUUID(), course_id: courseId, goal: goal.trim(),
      scope, scope_confirmed: true, ...(source ? { source } : {}),
      ...(confirmedGoal ? { confirmed_goal: confirmedGoal } : {}) } })
    if (confirmedGoal && run?.status === 'awaiting_confirmation' && run.proposal) {
      // 目标已确认；本次安排直接落库并开始，避免再让学生确认一次。
      await mutate({ path: `/learning/runs/${run.id}/commands`, body: {
        request_id: crypto.randomUUID(), expected_version: run.version,
        action: 'confirm', decision_id: run.proposal.decision_id,
      } })
    }
  }
  function resolveSource() {
    if (currentRun.value?.status === 'completed' && currentRun.value.source?.kind === 'stuck_point' && currentRun.value.source.can_resolve)
      return command(`/learning/runs/${currentRun.value.id}/source/resolve`, { confirmed: true })
  }
  async function open(run: LearningRun) {
    if (currentRun.value?.id === run.id && requestedTask.value === run.id) {
      await readCurrent()
      return
    }
    view.value = null
    hint.value = ''
    lastResult.value = null
    resultRequest += 1
    resultLoading.value = false
    await router.push(taskLocation(run.id))
    await readCurrent()
  }
  async function remove(run: LearningRun) {
    if (deletingId.value) return false
    deletingId.value = run.id
    deleteError.value = ''
    try {
      await learningRunsApi.deleteRun(run.id)
      runs.value = runs.value.filter(row => row.id !== run.id)
      runsLoaded = Math.max(0, runsLoaded - 1)
      if (resumeSuggestion.value?.id === run.id) resumeSuggestion.value = null
      if (currentRun.value?.id === run.id) {
        currentRun.value = null
        view.value = null
        lastResult.value = null
        if (route.query.task === run.id) await router.push({ path: workspaceBasePath(route.path) })
      }
      return true
    } catch (failure: any) {
      deleteError.value = typeof failure.response?.data?.detail === 'string'
        ? failure.response.data.detail : '删除失败，请重试。'
      return false
    } finally {
      deletingId.value = ''
    }
  }
  function control(action: 'confirm' | 'pause' | 'suspend_for_chat' | 'resume' | 'end' | 'replan') {
    if (!currentRun.value) return
    return command(`/learning/runs/${currentRun.value.id}/commands`, { action, decision_id: action === 'confirm' ? currentRun.value.proposal?.decision_id : null })
  }
  function enter() {
    if (!currentActivity.value) return
    return command(`/learning/activities/${currentActivity.value.id}/enter`)
  }
  function acknowledge() {
    if (currentActivity.value) return command(`/learning/activities/${currentActivity.value.id}/acknowledge`)
  }
  async function acknowledgeAndEnter() {
    const run = await acknowledge()
    if (!run || run.status !== 'active' || !run.current_activity_id) return run
    return await enter()
  }
  function help() {
    if (currentActivity.value?.attempt) return command(`/learning/attempts/${currentActivity.value.attempt.id}/help`)
  }
  function submit(answer: string) {
    if (currentActivity.value?.attempt && answer) return command(`/learning/attempts/${currentActivity.value.attempt.id}/submit`, { answer })
  }
  async function retryPractice(attemptId: string) {
    const run = await command(`/learning/attempts/${attemptId}/retry-practice`)
    if (run?.status === 'active' && run.current_activity_id) return await enter()
    return run
  }
  async function warmupCheck(activityId: string, answer: string) {
    lastWarmup.value = null
    await command(`/learning/activities/${activityId}/warmup-check`, { answer })
    return lastWarmup.value as WarmupResult | null
  }
  function replaceAssistedCheck(attemptId: string) {
    return command(`/learning/attempts/${attemptId}/replace`)
  }
  function recover(attemptId: string) {
    if (pending.value) return
    return mutate({ path: `/learning/attempts/${attemptId}/recover`, body: {} })
  }
  function adjust(decisionId: string, proposalId: string, action: 'confirm' | 'dismiss') {
    if (currentRun.value) return command(`/learning/runs/${currentRun.value.id}/adjustments/${decisionId}/${action}`, { proposal_id: proposalId })
  }
  function diagnose(attemptId: string) {
    return command(`/learning/attempts/${attemptId}/diagnose`)
  }
  function checkSkills(diagnosisId: string, answers: Record<string, string>) {
    return command(`/learning/diagnoses/${diagnosisId}/checks`, { answers })
  }
  function tutor(target: string, targetKind: 'activities' | 'attempts', requestKind: 'hint' | 'explanation', question: string, relatedSources = false, replyToId: string | null = null) {
    if (!question.trim()) return
    return command(`/learning/${targetKind}/${target}/tutor`, { request_kind: requestKind, student_question: question.trim(), knowledge_scope: relatedSources && requestKind === 'explanation' ? 'related_sources' : 'current_material', ...(replyToId ? { reply_to_id: replyToId } : {}) })
  }
  watch(() => route.query.task, () => {
    stopPolling()
    navigation += 1
    resultRequest += 1
    resultLoading.value = false
    currentRun.value = null
    view.value = null
    lastResult.value = null
    hint.value = ''
    error.value = ''
    notice.value = ''
    void readCurrent()
  }, { flush: 'sync' })
  watch(() => auth.token, () => {
    stopPolling()
    epoch += 1
    runs.value = []
    resumeSuggestion.value = null
    catalogs.value = []
    courseCatalog.value = []
    catalogError.value = ''
    courseCatalogError.value = ''
    listError.value = ''
    currentRun.value = null
    view.value = null
    hint.value = ''
    lastResult.value = null
    pending.value = null
    busy.value = false
    loading.value = false
    reading.value = false
    resultLoading.value = false
    error.value = ''
    notice.value = ''
    restorePending()
    if (auth.token) void load()
  }, { flush: 'sync' })
  restorePending()
  return { runs, runsHasMore, resumeSuggestion, loadingMore, catalogs, courseCatalog, catalogError, listError, currentRun, currentActivity, view, pending, pendingEffects, busy, loading, reading, resultLoading, requestedTask, error, notice, hint, lastResult, lastWarmup, taskLocation, deletingId, deleteError,
    load, loadMore, readCurrent, readResult, create, open, remove, control, enter, acknowledge, acknowledgeAndEnter, help, submit, retryPractice, warmupCheck, replaceAssistedCheck, recover, diagnose, checkSkills, tutor, adjust, resolveSource,
    retry: () => pending.value ? mutate(pending.value) : undefined }
}
