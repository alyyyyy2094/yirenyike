import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { learningRunsApi, type StuckLearningSource } from '@/api/learningRuns'

/** 服务端核验来源及课程；客户端只带入草稿，不自动创建任务或修改卡点。 */
export function useStuckGoal(goal: Ref<string>, courseId?: Ref<number | null>) {
  const route = useRoute()
  const router = useRouter()
  const auth = useAuthStore()
  const sourceLoading = ref(false)
  const sourceError = ref('')
  const sourceReady = ref(false)
  const source = ref<StuckLearningSource | null>(null)
  const sourceRequested = computed(() => !route.query.task && route.query.from_stuck !== undefined)
  let epoch = 0
  let appliedGoal: string | null = null
  onScopeDispose(() => { epoch += 1 })
  async function readSource() {
    const started = ++epoch
    if (appliedGoal !== null && goal.value === appliedGoal) goal.value = ''
    appliedGoal = null
    sourceError.value = ''
    sourceReady.value = false
    source.value = null
    sourceLoading.value = false
    if (route.query.task || route.query.from_stuck === undefined) return
    const id = route.query.from_stuck
    if (typeof id !== 'string' || !/^[1-9]\d*$/.test(id) || !Number.isSafeInteger(Number(id))) {
      sourceError.value = '卡点链接无效，请返回卡点本重新选择。'
      return
    }
    if (!auth.token) return
    const originalGoal = goal.value
    sourceLoading.value = true
    try {
      const result = await learningRunsApi.stuckSource(Number(id))
      if (started !== epoch) return
      if (goal.value !== originalGoal) { sourceError.value = '你已修改学习目标，未覆盖输入；可按需重新读取卡点。'; return }
      source.value = result
      if (courseId) courseId.value = result.course_id
      appliedGoal = result.goal
      goal.value = appliedGoal
      sourceReady.value = true
    } catch (failure: any) {
      if (started === epoch) sourceError.value = typeof failure.response?.data?.detail === 'string'
        ? failure.response.data.detail : '卡点来源读取失败，请重试或返回卡点本。'
    } finally { if (started === epoch) sourceLoading.value = false }
  }
  watch([() => route.query.from_stuck, () => route.query.task, () => auth.token], () => { void readSource() }, { immediate: true, flush: 'sync' })
  function detachSource() {
    appliedGoal = null
    return router.replace({ path: '/student/plan', query: {} })
  }
  return { sourceLoading, sourceError, sourceReady, source, sourceRequested, readSource, detachSource }
}
