import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { learningRunsApi, type LearningSourceDraft } from '@/api/learningRuns'
import { workspaceBasePath } from './workspaceRoute'

type SourceKind = 'stuck_point' | 'skill_tree' | 'review_item' | 'operation_record'
const PARAMS: Record<string, SourceKind> = {
  from_stuck: 'stuck_point', from_skill: 'skill_tree', from_review: 'review_item',
  from_operation: 'operation_record',
}
const INVALID: Record<SourceKind, string> = {
  skill_tree: '技能树链接无效，请返回原入口重新选择。',
  stuck_point: '卡点链接无效，请返回卡点本重新选择。',
  review_item: '复习链接无效，请返回今日复习重新选择。',
  operation_record: '操作记录链接无效，请返回操作练习重新选择。',
}

/** 来源只填草稿；task优先，身份由服务端核对，生成仍由学生明确操作。 */
export function useLearningSourceGoal(goal: Ref<string>, courseId?: Ref<number | null>) {
  const route = useRoute(), router = useRouter(), auth = useAuthStore()
  const sourceLoading = ref(false), sourceError = ref(''), sourceReady = ref(false)
  const source = ref<LearningSourceDraft | null>(null)
  const present = computed(() => Object.keys(PARAMS).filter((key) => route.query[key] !== undefined))
  const sourceRequested = computed(() => !route.query.task && present.value.length > 0)
  const sourceKind = computed<SourceKind>(() => PARAMS[present.value[0]] ?? 'stuck_point')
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
    // 多来源参数同时出现视为无效链接，不按顺序猜一个。
    if (present.value.length !== 1 || (skill
      ? q.from_skill !== '1' || !positive(q.module) || !positive(q.graphId) || !uid(q.skillTargetUid) || !uid(q.skillNodeUid)
      : !positive(q[present.value[0]]))) {
      sourceError.value = INVALID[sourceKind.value]
      return
    }
    if (!auth.token) return
    const originalGoal = goal.value
    sourceLoading.value = true
    try {
      const result = skill
        ? await learningRunsApi.skillSource({ course_id: Number(q.module), graph_id: Number(q.graphId), target_uid: q.skillTargetUid as string, node_uid: q.skillNodeUid as string })
        : sourceKind.value === 'review_item' ? await learningRunsApi.reviewSource(Number(q.from_review))
        : sourceKind.value === 'operation_record' ? await learningRunsApi.operationSource(Number(q.from_operation))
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
  watch(() => [route.query.from_stuck, route.query.from_skill, route.query.from_review, route.query.from_operation,
    route.query.module, route.query.graphId, route.query.skillTargetUid, route.query.skillNodeUid, route.query.task, auth.token],
    () => { void readSource() }, { immediate: true, flush: 'sync' })
  function detachSource() {
    appliedGoal = null
    return router.replace({ path: workspaceBasePath(route.path), query: {} })
  }
  return { sourceLoading, sourceError, sourceReady, source, sourceRequested, sourceKind, readSource, detachSource }
}
