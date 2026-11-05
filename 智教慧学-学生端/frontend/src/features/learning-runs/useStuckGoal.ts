import { onScopeDispose, ref, watch, type Ref } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { fetchStuckPoints } from '@/api/consolidation'

/** 仅带入本人卡点的目标草稿，不推断课程、不触发规划或修改卡点。 */
export function useStuckGoal(goal: Ref<string>) {
  const route = useRoute()
  const auth = useAuthStore()
  const sourceLoading = ref(false)
  const sourceError = ref('')
  const sourceReady = ref(false)
  let epoch = 0
  let appliedGoal: string | null = null
  onScopeDispose(() => { epoch += 1 })
  async function readSource() {
    const started = ++epoch
    if (appliedGoal !== null && goal.value === appliedGoal) goal.value = ''
    appliedGoal = null
    sourceError.value = ''
    sourceReady.value = false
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
      const items = await fetchStuckPoints()
      if (started !== epoch) return
      const item = items.find(item => item.id === Number(id) && item.status === 'open')
      if (!item) { sourceError.value = '该卡点已失效或已解决，请返回卡点本重新选择。'; return }
      if (goal.value !== originalGoal) { sourceError.value = '你已修改学习目标，未覆盖输入；可按需重新读取卡点。'; return }
      const title = item.kg_node_name?.trim()
      appliedGoal = `${title ? `我想学会${title}。` : ''}我的困惑：${item.description}`.slice(0, 400)
      goal.value = appliedGoal
      sourceReady.value = true
    } catch {
      if (started === epoch) sourceError.value = '卡点读取失败，请重试或返回卡点本。'
    } finally { if (started === epoch) sourceLoading.value = false }
  }
  watch([() => route.query.from_stuck, () => route.query.task, () => auth.token], () => { void readSource() }, { immediate: true, flush: 'sync' })
  return { sourceLoading, sourceError, sourceReady, readSource }
}
