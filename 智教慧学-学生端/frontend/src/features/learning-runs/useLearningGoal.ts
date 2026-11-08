import { computed, ref, watch, type Ref } from 'vue'
import { learningRunsApi, type GoalResolution, type GoalUnderstanding } from '@/api/learningRuns'
import { useAuthStore } from '@/stores/auth'

/** 先理解自由目标，再在可用专题目录内确认范围；Agent 不可用时退回有限目录匹配。 */
export function useLearningGoal(goal: Ref<string>, courseId: Ref<number | null>, error: Ref<string>) {
  const auth = useAuthStore()
  const understanding = ref<GoalUnderstanding | null>(null)
  const resolution = ref<GoalResolution | null>(null)
  const selectedScope = ref('')
  const resolving = ref(false)
  const confirmedScope = ref(false)
  const selectedTopic = computed(() => resolution.value?.choices.find(c => c.scope === selectedScope.value))
  let epoch = 0
  watch([goal, courseId, () => auth.token], () => {
    epoch += 1
    understanding.value = null
    resolution.value = null
    selectedScope.value = ''
    confirmedScope.value = false
    resolving.value = false
  }, { flush: 'sync' })
  watch(selectedScope, () => { confirmedScope.value = false }, { flush: 'sync' })
  async function resolve() {
    if (!courseId.value || !goal.value.trim() || resolving.value) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    try {
      let understood: GoalUnderstanding | null = null
      try {
        understood = await learningRunsApi.understand(goal.value.trim(), courseId.value)
      } catch {
        // 理解服务暂不可用时保留原来的有限目录匹配，不让页面整体失败。
        understood = null
      }
      if (started !== epoch) return
      understanding.value = understood
      if (understood?.status === 'reject') {
        resolution.value = null
        selectedScope.value = ''
        return
      }
      const query = understood?.status === 'intent'
        ? `${understood.object} ${understood.action}`.trim()
        : goal.value.trim()
      const result = await learningRunsApi.resolve(query, courseId.value)
      if (started !== epoch) return
      resolution.value = result
      const autoSelect = !understood || understood.status === 'intent'
      selectedScope.value = autoSelect && result.status === 'resolved' ? result.choices[0]?.scope ?? '' : ''
    } catch (failure: any) {
      if (started === epoch) error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '目标范围读取失败，请重试。'
    } finally { if (started === epoch) resolving.value = false }
  }
  return { understanding, resolution, selectedScope, selectedTopic, confirmedScope, resolving, resolve }
}
