import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { learningRunsApi, type LearningSourceDraft } from '@/api/learningRuns'

/** 来源只填草稿；task优先，身份由服务端核对，生成仍由学生明确操作。 */
export function useLearningSourceGoal(goal: Ref<string>, courseId?: Ref<number | null>) {
  const route = useRoute(), router = useRouter(), auth = useAuthStore()
  const sourceLoading = ref(false), sourceError = ref(''), sourceReady = ref(false)
  const source = ref<LearningSourceDraft | null>(null)
  const sourceRequested = computed(() => !route.query.task && (route.query.from_stuck !== undefined || route.query.from_skill !== undefined))
  const sourceKind = computed(() => route.query.from_skill !== undefined ? 'skill_tree' : 'stuck_point')
  let epoch = 0, appliedGoal: string | null = null
  onScopeDispose(() => { epoch += 1 })
  const positive = (value: unknown) => typeof value === 'string' && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value))
  const uid = (value: unknown): value is string => typeof value === 'string' && value.length > 0 && value.length <= 160 && value.trim() === value
  async function readSource() {
    const started = ++epoch
    if (appliedGoal !== null && goal.value === appliedGoal) goal.value = ''
    appliedGoal = null
    sourceError.value = ''; sourceReady.value = false; source.value = null; sourceLoading.value = false
    if (!sourceRequested.value) return
    const q = route.query, skill = sourceKind.value === 'skill_tree'
    if ((q.from_stuck !== undefined && q.from_skill !== undefined) || (skill
      ? q.from_skill !== '1' || !positive(q.module) || !positive(q.graphId) || !uid(q.skillTargetUid) || !uid(q.skillNodeUid)
      : !positive(q.from_stuck))) {
      sourceError.value = skill ? '技能树链接无效，请返回原入口重新选择。' : '卡点链接无效，请返回卡点本重新选择。'
      return
    }
    if (!auth.token) return
    const originalGoal = goal.value
    sourceLoading.value = true
    try {
      const result = skill
        ? await learningRunsApi.skillSource({ course_id: Number(q.module), graph_id: Number(q.graphId), target_uid: q.skillTargetUid as string, node_uid: q.skillNodeUid as string })
        : await learningRunsApi.stuckSource(Number(q.from_stuck))
      if (started !== epoch) return
      if (goal.value !== originalGoal) { sourceError.value = '你已修改学习目标，未覆盖输入；可按需重新读取来源。'; return }
      source.value = result
      if (courseId) courseId.value = result.course_id
      appliedGoal = result.goal; goal.value = appliedGoal; sourceReady.value = true
    } catch (failure: any) {
      if (started === epoch) sourceError.value = typeof failure.response?.data?.detail === 'string'
        ? failure.response.data.detail : '来源读取失败，请重试或返回原入口。'
    } finally { if (started === epoch) sourceLoading.value = false }
  }
  watch(() => [route.query.from_stuck, route.query.from_skill, route.query.module, route.query.graphId,
    route.query.skillTargetUid, route.query.skillNodeUid, route.query.task, auth.token], () => { void readSource() }, { immediate: true, flush: 'sync' })
  function detachSource() {
    appliedGoal = null
    return router.replace({ path: '/student/plan', query: {} })
  }
  return { sourceLoading, sourceError, sourceReady, source, sourceRequested, sourceKind, readSource, detachSource }
}
