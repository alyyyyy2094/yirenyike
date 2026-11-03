import { computed, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useRoute, useRouter } from 'vue-router'
import { learningRunsApi, type ActivityContent, type LearningCatalog, type LearningMutationResult, type LearningReceipt, type LearningRun } from '@/api/learningRuns'
import { accountStorageKey } from '@/utils/accountSession'

interface PendingMutation { path: string; body: Record<string, unknown> }
const allowedPath = /^\/learning\/(runs(?:\/[a-f0-9-]{36}\/commands)?|activities\/[a-f0-9-]{36}\/(enter|acknowledge)|attempts\/[a-f0-9-]{36}\/(submit|help|recover|diagnose))$/

/** 服务端是进度来源；本机只暂存未确认请求，刷新与切号不会重放学习行为。 */
export function useLearningRuns() {
  const auth = useAuthStore()
  const route = useRoute()
  const router = useRouter()
  const runs = ref<LearningRun[]>([])
  const catalogs = ref<LearningCatalog[]>([])
  const currentRun = ref<LearningRun | null>(null)
  const view = ref<{ activityId: string; content: ActivityContent } | null>(null)
  const pending = ref<PendingMutation | null>(null)
  const busy = ref(false)
  const loading = ref(false)
  const error = ref('')
  const notice = ref('')
  const hint = ref('')
  const lastResult = ref<{ receipt: LearningReceipt; explanation: string } | null>(null)
  const currentActivity = computed(() => currentRun.value?.activities.find(a => a.id === currentRun.value?.current_activity_id) ?? null)
  const pendingEffects = computed(() => currentRun.value?.activities.filter(a => a.attempt?.status === 'graded') ?? [])
  let epoch = 0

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
    currentRun.value = run
    const index = runs.value.findIndex(r => r.id === run.id)
    if (index < 0) runs.value.unshift(run)
    else runs.value[index] = run
    if (view.value && (view.value.activityId !== run.current_activity_id || currentActivity.value?.attempt?.answer_saved)) view.value = null
  }
  async function readCurrent() {
    const id = typeof route.query.task === 'string' ? route.query.task : null
    if (!id) { currentRun.value = null; view.value = null; return }
    const started = epoch
    try {
      const run = await learningRunsApi.read(id)
      if (started === epoch && route.query.task === id) adopt(run)
    } catch (failure: any) {
      if (started === epoch) { currentRun.value = null; error.value = failure.response?.data?.detail ?? '任务读取失败，请重试。' }
    }
  }
  async function load() {
    const started = epoch
    loading.value = true
    error.value = ''
    try {
      const [catalogResult, runResult] = await Promise.all([learningRunsApi.catalogs(), learningRunsApi.list()])
      if (started !== epoch) return
      catalogs.value = catalogResult
      runs.value = runResult
      await readCurrent()
    } catch (failure: any) {
      if (started === epoch) error.value = failure.response?.data?.detail ?? '学习任务暂不可用，请检查服务后重试。'
    } finally { if (started === epoch) loading.value = false }
  }
  async function mutate(operation: PendingMutation) {
    if (busy.value || !allowedPath.test(operation.path)) return
    const started = epoch
    const startedTask = route.query.task
    busy.value = true
    error.value = ''
    pending.value = operation
    storePending()
    try {
      const result = await learningRunsApi.mutate(operation.path, operation.body)
      if (started !== epoch) return
      pending.value = null
      storePending()
      if (operation.path.endsWith('/diagnose') && route.query.task !== startedTask) return
      const wrapped = 'run' in result ? result as LearningMutationResult : null
      const run = wrapped ? wrapped.run : result as LearningRun
      adopt(run)
      if (wrapped && 'content' in wrapped) {
        view.value = wrapped.content && run.current_activity_id ? { activityId: run.current_activity_id, content: wrapped.content } : null
        hint.value = ''
      }
      if (wrapped?.hint) hint.value = wrapped.hint
      if (wrapped?.receipt) lastResult.value = { receipt: wrapped.receipt, explanation: wrapped.explanation ?? '' }
      if (wrapped?.notice) notice.value = wrapped.notice
      if (route.query.task !== run.id) await router.push({ path: '/student/plan', query: { task: run.id } })
    } catch (failure: any) {
      if (started !== epoch) return
      const status = failure.response?.status
      if (status && status >= 400 && status < 500) {
        pending.value = null
        storePending()
      }
      if (operation.path.endsWith('/diagnose') && route.query.task !== startedTask) return
      error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail
        : '未收到操作结果。请重试同一次请求，或刷新读取已保存状态。'
      if (status === 409) { view.value = null; await readCurrent() }
    } finally { if (started === epoch) busy.value = false }
  }
  function command(path: string, extra: Record<string, unknown> = {}) {
    if (!currentRun.value || pending.value) return
    return mutate({ path, body: { request_id: crypto.randomUUID(), expected_version: currentRun.value.version, ...extra } })
  }
  function create(goal: string, courseId: number, minutes: number, scopeConfirmed: boolean, scope = 'binary_tree.inorder') {
    if (pending.value || !goal.trim() || !scopeConfirmed) return
    return mutate({ path: '/learning/runs', body: { request_id: crypto.randomUUID(), course_id: courseId, goal: goal.trim(),
      scope, scope_confirmed: true, minutes } })
  }
  async function open(run: LearningRun) {
    view.value = null
    hint.value = ''
    lastResult.value = null
    await router.push({ path: '/student/plan', query: { task: run.id } })
    await readCurrent()
  }
  function control(action: 'confirm' | 'pause' | 'resume' | 'end' | 'replan') {
    if (!currentRun.value) return
    return command(`/learning/runs/${currentRun.value.id}/commands`, { action, decision_id: action === 'confirm' ? currentRun.value.proposal?.decision_id : null })
  }
  function enter() {
    if (!currentActivity.value) return
    lastResult.value = null
    return command(`/learning/activities/${currentActivity.value.id}/enter`)
  }
  function acknowledge() {
    if (currentActivity.value) return command(`/learning/activities/${currentActivity.value.id}/acknowledge`)
  }
  function help() {
    if (currentActivity.value?.attempt) return command(`/learning/attempts/${currentActivity.value.attempt.id}/help`)
  }
  function submit(answer: string) {
    if (currentActivity.value?.attempt && answer) return command(`/learning/attempts/${currentActivity.value.attempt.id}/submit`, { answer })
  }
  function recover(attemptId: string) {
    if (pending.value) return
    return mutate({ path: `/learning/attempts/${attemptId}/recover`, body: {} })
  }
  function diagnose(attemptId: string) {
    return command(`/learning/attempts/${attemptId}/diagnose`)
  }
  watch(() => route.query.task, () => { view.value = null; lastResult.value = null; void readCurrent() })
  watch(() => auth.token, () => {
    epoch += 1
    runs.value = []
    catalogs.value = []
    currentRun.value = null
    view.value = null
    hint.value = ''
    lastResult.value = null
    pending.value = null
    busy.value = false
    loading.value = false
    error.value = ''
    notice.value = ''
    restorePending()
    if (auth.token) void load()
  }, { flush: 'sync' })
  restorePending()
  return { runs, catalogs, currentRun, currentActivity, view, pending, pendingEffects, busy, loading, error, notice, hint, lastResult,
    load, readCurrent, create, open, control, enter, acknowledge, help, submit, recover, diagnose,
    retry: () => pending.value ? mutate(pending.value) : undefined }
}
