import { computed, ref, watch, type Ref } from 'vue'
import { learningRunsApi, type GoalResolution, type GoalUnderstanding, type TargetResolution } from '@/api/learningRuns'
import { useAuthStore } from '@/stores/auth'

/** 先理解自由目标，再解析通用知识点/旧专题目录；Agent 不可用时逐级降级。 */
export function useLearningGoal(goal: Ref<string>, courseId: Ref<number | null>, error: Ref<string>) {
  const auth = useAuthStore()
  const understanding = ref<GoalUnderstanding | null>(null)
  const resolution = ref<GoalResolution | null>(null)
  const targetResolution = ref<TargetResolution | null>(null)
  const selectedScope = ref('')
  const selectedTargetUid = ref('')
  const selectedSectionUid = ref('')
  const resolving = ref(false)
  const confirmedScope = ref(false)
  const targetConfirmed = ref(false)
  const selectedTopic = computed(() => resolution.value?.choices.find(c => c.scope === selectedScope.value))
  const selectedTarget = computed(() => targetResolution.value?.candidates.find(c => c.node_uid === selectedTargetUid.value))
  const sectionOptions = computed(() =>
    targetResolution.value?.status === 'needs_clarification' ? targetResolution.value.section_options : []
  )
  let epoch = 0
  watch([goal, courseId, () => auth.token], () => {
    epoch += 1
    understanding.value = null
    resolution.value = null
    targetResolution.value = null
    selectedScope.value = ''
    selectedTargetUid.value = ''
    selectedSectionUid.value = ''
    confirmedScope.value = false
    targetConfirmed.value = false
    resolving.value = false
  }, { flush: 'sync' })
  watch(selectedScope, () => { confirmedScope.value = false }, { flush: 'sync' })
  watch(selectedTargetUid, () => { targetConfirmed.value = false }, { flush: 'sync' })
  watch(selectedSectionUid, () => { targetConfirmed.value = false }, { flush: 'sync' })
  async function resolve() {
    if (!courseId.value || !goal.value.trim() || resolving.value) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    selectedSectionUid.value = ''
    try {
      let understood: GoalUnderstanding | null = null
      try {
        understood = await learningRunsApi.understand(goal.value.trim(), courseId.value)
      } catch {
        // 理解服务暂不可用时保留限定目录匹配，不让页面整体失败。
        understood = null
      }
      if (started !== epoch) return
      understanding.value = understood
      if (understood?.status === 'reject') {
        resolution.value = null
        targetResolution.value = null
        selectedScope.value = ''
        selectedTargetUid.value = ''
        return
      }

      // 通用目标解析：已确认对象/动作/限制后落到稳定 UID、小节和能力。
      let target: TargetResolution | null = null
      if (!understood || understood.status === 'intent') {
        try {
          target = await learningRunsApi.resolveTarget({
            course_id: courseId.value,
            goal: goal.value.trim(),
            object: understood?.object ?? '',
            action: understood?.action ?? '',
            constraints: understood?.constraints.map(item => item.text) ?? [],
          })
        } catch {
          target = null
        }
      }
      if (started !== epoch) return
      targetResolution.value = target

      const query = understood?.status === 'intent'
        ? `${understood.object} ${understood.action}`.trim()
        : goal.value.trim()
      const result = await learningRunsApi.resolve(query, courseId.value)
      if (started !== epoch) return
      resolution.value = result
      const resolvedTarget = target?.status === 'resolved' ? target.candidates[0] : undefined
      if (resolvedTarget) {
        selectedTargetUid.value = resolvedTarget.node_uid
        selectedScope.value = ''
      } else {
        selectedTargetUid.value = ''
        const autoSelect = !understood || understood.status === 'intent'
        selectedScope.value = autoSelect && result.status === 'resolved' ? result.choices[0]?.scope ?? '' : ''
      }
    } catch (failure: any) {
      if (started === epoch) error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '目标范围读取失败，请重试。'
    } finally { if (started === epoch) resolving.value = false }
  }

  /** 学生在歧义列表里明确选择小节后，用该小节 UID 重新解析。 */
  async function selectSection(sectionUid: string) {
    if (!courseId.value || !sectionUid || resolving.value) return
    selectedSectionUid.value = sectionUid
    const started = ++epoch
    resolving.value = true
    error.value = ''
    try {
      const target = await learningRunsApi.resolveTarget({
        course_id: courseId.value,
        goal: goal.value.trim(),
        node_uid: sectionUid,
      })
      if (started !== epoch) return
      targetResolution.value = target
      const resolved = target.status === 'resolved' ? target.candidates[0] : undefined
      if (resolved) {
        selectedTargetUid.value = resolved.node_uid
        selectedScope.value = ''
      } else {
        selectedTargetUid.value = ''
        error.value = target.message || '该小节暂不能安排任务。'
      }
    } catch (failure: any) {
      if (started === epoch) {
        error.value = typeof failure.response?.data?.detail === 'string'
          ? failure.response.data.detail
          : '所选小节解析失败，请重试。'
      }
    } finally { if (started === epoch) resolving.value = false }
  }

  return {
    understanding, resolution, targetResolution,
    selectedScope, selectedTargetUid, selectedSectionUid,
    selectedTopic, selectedTarget, sectionOptions,
    confirmedScope, targetConfirmed, resolving, resolve, selectSection,
  }
}
