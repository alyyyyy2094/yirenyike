import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { accountStorageKey } from '@/utils/accountSession'
import {
  acknowledgeConcept, confirmPreviewPlan, continuePreview, createPreviewRun, gradePreviewCard, markHelp,
  restorePreviewRuns, seedPreviewRuns, submitPreviewAnswer,
  type PreviewRun, type PreviewSource, type ReviewGrade,
} from './model'

/** 独立演示缓存：匿名按标签页、登录后按账号分区；不使用正式任务/作答服务。 */
export function useLearningPreview(options: { integrated?: boolean } = {}) {
  const route = useRoute()
  const router = useRouter()
  const auth = useAuthStore()
  // 正式站点的试用区与公开预览分开，既不导入访客示例，也不冒充正式任务账本。
  const prefix = options.integrated ? 'learning-goal-trial:v1' : 'learning-ui-preview:v1'
  const initialRuns = () => options.integrated ? [] : seedPreviewRuns()
  const storageKey = computed(() => {
    void auth.token
    if (!auth.token) return `${prefix}:guest`
    try { return accountStorageKey(prefix) } catch { return null }
  })
  const runs = ref<PreviewRun[]>([])
  const storageNotice = ref('')

  function load() {
    try {
      runs.value = (storageKey.value && restorePreviewRuns(sessionStorage.getItem(storageKey.value))) || initialRuns()
    } catch { runs.value = initialRuns() }
  }
  load()
  watch(storageKey, load)
  watch(runs, value => {
    if (!storageKey.value) return
    try {
      sessionStorage.setItem(storageKey.value, JSON.stringify({ version: 1, runs: value }))
    } catch { storageNotice.value = '未能保存本标签页的试用进度。' }
  }, { deep: true, immediate: true, flush: 'sync' })

  const currentRun = computed(() => typeof route.query.task === 'string'
    ? runs.value.find(run => run.id === route.query.task) ?? null : null)
  const missingTask = computed(() => typeof route.query.task === 'string' && !currentRun.value)

  function open(run: PreviewRun) {
    if (run.status === 'paused') run.status = 'active'
    void router.push({ path: route.path, query: { task: run.id } })
  }
  function overview() { return router.push({ path: route.path }) }
  function create(goal: string, source: PreviewSource, minutes: number): boolean {
    if (!goal.trim() || runs.value.length >= 20) return false
    const run = createPreviewRun(goal.slice(0, 400), source, minutes, `demo-${crypto.randomUUID()}`)
    runs.value.unshift(run)
    open(run)
    return true
  }
  function pause(run: PreviewRun) {
    if (run.status !== 'active') return
    run.status = 'paused'
    if (currentRun.value?.id === run.id) overview()
  }
  function end(run: PreviewRun) {
    if (!['active', 'paused'].includes(run.status)) return
    run.status = 'ended'
  }
  function reset() {
    runs.value = initialRuns()
    storageNotice.value = ''
    overview()
  }

  return {
    runs, currentRun, missingTask, storageNotice,
    open, overview, create, pause, end, reset,
    acknowledge: acknowledgeConcept,
    confirm: confirmPreviewPlan,
    help: markHelp,
    submit: submitPreviewAnswer,
    next: continuePreview,
    grade: (run: PreviewRun, id: string, grade: ReviewGrade) => gradePreviewCard(run, id, grade),
  }
}
