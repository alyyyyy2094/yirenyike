import { useRuntimeTransport } from './runtimeTransport'
import { computed, reactive, ref, type Ref } from 'vue'
import {
  type RuntimeCommand,
} from '@/api/teachingRuntime'
import {
  formalCommandForAction,
  runtimeSubmitAnswer,
  type RuntimeFormalAction,
  type RuntimeTaskContext,
} from './runtimeChat'

interface RuntimeFormalOptions {
  courseId: () => number | null
  task: () => RuntimeTaskContext | null
  busy: () => boolean
  error: Ref<string>
  runCommand: (command: RuntimeCommand, label: string) => Promise<boolean>
  onTaskChanged: () => void
}

/**
 * P5 正式命令的开关、答案草稿和二次确认。
 *
 * 只处理“准备命令 -> 二次确认 -> 调用统一写入口”的 UI 状态；
 * 判分、掌握度和回执账本仍由后端正式命令负责。
 */
export function useRuntimeFormal(options: RuntimeFormalOptions) {
  const { api: teachingRuntimeApi } = useRuntimeTransport()
  const formalEnabled = ref(false)
  const formalPending = ref<RuntimeFormalAction | ''>('')
  const formalActions: Array<{ action: RuntimeFormalAction; label: string; needsAttempt: boolean }> = [
    { action: 'submit', label: '提交答案', needsAttempt: true },
    { action: 'help', label: '求助', needsAttempt: true },
    { action: 'replace', label: '换验证题', needsAttempt: true },
    { action: 'retry_practice', label: '错后补练', needsAttempt: true },
    { action: 'pause', label: '暂停任务', needsAttempt: false },
    { action: 'resume', label: '继续任务', needsAttempt: false },
    { action: 'end', label: '结束任务', needsAttempt: false },
  ]
  const submitChoice = ref('')
  const submitFields = reactive<Record<string, string>>({})
  const submitTreeOrder = ref('')
  const submitText = ref('')
  const submitAnswer = computed(() => {
    const context = options.task()
    if (!context) return ''
    return runtimeSubmitAnswer(context, {
      choice: submitChoice.value,
      fields: submitFields,
      treeOrder: submitTreeOrder.value,
      text: submitText.value,
    })
  })
  const submitFieldLabels = computed(() => options.task()?.answerFields ?? [])
  const submitOptions = computed(() => options.task()?.answerOptions ?? [])
  const submitReady = computed(() => {
    const context = options.task()
    if (!context) return false
    if (context.answerFormat === 'fields' && submitFieldLabels.value.length) {
      return submitFieldLabels.value.every(label => (submitFields[label] ?? '').trim())
    }
    if (context.answerFormat === 'tree_order') return !!submitTreeOrder.value.trim()
    if (submitOptions.value.length) return !!submitChoice.value
    return !!submitText.value.trim()
  })

  function clearSubmitAnswer() {
    submitChoice.value = ''
    for (const label of Object.keys(submitFields)) delete submitFields[label]
    submitTreeOrder.value = ''
    submitText.value = ''
  }

  async function loadFormalRollout() {
    if (!options.courseId()) {
      formalEnabled.value = false
      return
    }
    try {
      const rollout = await teachingRuntimeApi.rollout(options.courseId()!)
      formalEnabled.value = rollout.formal_command_version === 'p5' && !rollout.drain_enabled
    } catch {
      formalEnabled.value = false
    }
  }

  function formalLabel(action: RuntimeFormalAction): string {
    return formalActions.find(item => item.action === action)?.label || action
  }

  function formalAttemptAvailable(action: RuntimeFormalAction): boolean {
    const context = options.task()
    if (!context) return false
    return action === 'retry_practice'
      ? !!(context.attemptId || context.lastAttemptId)
      : !!context.attemptId
  }

  function requestFormal(action: RuntimeFormalAction) {
    if (!formalEnabled.value || options.busy()) return
    formalPending.value = action
  }

  async function executeFormal() {
    const action = formalPending.value
    const context = options.task()
    if (!action || !context || options.busy()) return
    const command = formalCommandForAction(action, context, action === 'submit' ? submitAnswer.value : null)
    formalPending.value = ''
    if (!command) {
      options.error.value = action === 'submit'
        ? '请先按当前题型填写完整答案，再提交。'
        : '当前活动没有可用的作答尝试，无法执行该操作。'
      return
    }
    const ok = await options.runCommand(command, `正式操作：${formalLabel(action)}`)
    if (ok) {
      if (action === 'submit') clearSubmitAnswer()
      options.onTaskChanged()
    }
  }

  function resetFormal() {
    formalPending.value = ''
    clearSubmitAnswer()
  }

  return {
    formalEnabled,
    formalPending,
    formalActions,
    submitChoice,
    submitFields,
    submitTreeOrder,
    submitText,
    submitAnswer,
    submitFieldLabels,
    submitOptions,
    submitReady,
    clearSubmitAnswer,
    loadFormalRollout,
    formalLabel,
    formalAttemptAvailable,
    requestFormal,
    executeFormal,
    resetFormal,
  }
}
