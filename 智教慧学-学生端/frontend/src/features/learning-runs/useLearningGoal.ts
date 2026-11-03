import { computed, ref, watch, type Ref } from 'vue'
import { learningRunsApi, type GoalResolution } from '@/api/learningRuns'
import { useAuthStore } from '@/stores/auth'

/** 识别只读且显式触发；目标、课程、账号改变立即撤销此前范围确认。 */
export function useLearningGoal(goal: Ref<string>, courseId: Ref<number | null>, error: Ref<string>) {
  const auth = useAuthStore()
  const resolution = ref<GoalResolution | null>(null)
  const selectedScope = ref('')
  const resolving = ref(false)
  const confirmedScope = ref(false)
  const selectedTopic = computed(() => resolution.value?.choices.find(c => c.scope === selectedScope.value))
  let epoch = 0
  watch([goal, courseId, () => auth.token], () => {
    epoch += 1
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
      const result = await learningRunsApi.resolve(goal.value.trim(), courseId.value)
      if (started !== epoch) return
      resolution.value = result
      selectedScope.value = result.status === 'resolved' ? result.choices[0]?.scope ?? '' : ''
    } catch (failure: any) {
      if (started === epoch) error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '目标范围读取失败，请重试。'
    } finally { if (started === epoch) resolving.value = false }
  }
  return { resolution, selectedScope, selectedTopic, confirmedScope, resolving, resolve }
}
