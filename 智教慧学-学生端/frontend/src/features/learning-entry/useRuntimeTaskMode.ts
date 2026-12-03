import { computed, ref, watch, type Ref } from 'vue'
import type { RuntimeTaskContext } from './runtimeChat'
import {
  readRuntimeTaskMode,
  resolveRuntimeTaskMode,
  saveRuntimeTaskMode,
  shouldActivateTaskMode,
} from './runtimeTaskMode'

interface RuntimeTaskModeOptions {
  courseId: () => number | null
  conversation: Ref<string>
  taskContext: () => RuntimeTaskContext | null | undefined
  initialTaskRequested: boolean
  suspendTask?: () => Promise<boolean>
  busy: () => boolean
  historyBusy: () => boolean
  scopeVersion: () => number
  parkTaskWait: () => void
  emitTaskMode: (enabled: boolean) => void
}

/**
 * 任务模式/普通模式的切换与恢复。
 *
 * 模式按“课程 + 对话”保存；只有用户主动切换或任务切换才增加版本，
 * 异步恢复不增加版本。
 */
export function useRuntimeTaskMode(options: RuntimeTaskModeOptions) {
  const taskContextEnabled = ref(false)
  const switchingTaskMode = ref(false)
  const task = computed(() => taskContextEnabled.value ? options.taskContext() ?? null : null)
  let taskModeRevision = 0
  let latestTurnRunId: string | null = null
  let lastTaskRunId: string | null = options.taskContext()?.runId ?? null
  let sawTaskRun = Boolean(lastTaskRunId)

  function persistTaskMode(enabled = taskContextEnabled.value) {
    saveRuntimeTaskMode(options.courseId(), options.conversation.value, enabled)
  }

  function setTaskContextEnabled(enabled: boolean, persist = true) {
    const next = enabled && Boolean(options.taskContext())
    taskContextEnabled.value = next
    taskModeRevision += 1
    if (persist) persistTaskMode(next)
    options.emitTaskMode(next)
  }

  async function toggleTaskMode() {
    if (options.busy() || options.historyBusy() || switchingTaskMode.value) return
    if (!taskContextEnabled.value) {
      setTaskContextEnabled(true)
      return
    }
    switchingTaskMode.value = true
    const scope = options.scopeVersion()
    try {
      if (options.suspendTask && !await options.suspendTask()) return
      if (scope !== options.scopeVersion()) return
      options.parkTaskWait()
      setTaskContextEnabled(false)
    } finally {
      switchingTaskMode.value = false
    }
  }

  /** 恢复顺序：本对话保存值 → 最近回合是否绑定当前任务 → 普通模式。 */
  function restoreTaskMode(latestRunId: string | null = latestTurnRunId) {
    taskContextEnabled.value = resolveRuntimeTaskMode({
      hasTask: Boolean(options.taskContext()),
      saved: readRuntimeTaskMode(options.courseId(), options.conversation.value),
      currentRunId: options.taskContext()?.runId ?? null,
      latestRunId,
    })
    options.emitTaskMode(taskContextEnabled.value)
  }

  function initializeTaskMode() {
    lastTaskRunId = options.taskContext()?.runId ?? null
    sawTaskRun = Boolean(lastTaskRunId)
  }

  function setLatestTurnRunId(value: string | null) {
    latestTurnRunId = value
  }

  function getTaskModeRevision() {
    return taskModeRevision
  }

  watch(() => options.taskContext()?.runId, runId => {
    const next = runId ?? null
    if (!next) {
      lastTaskRunId = null
      return
    }
    if (!sawTaskRun) {
      // 首次拿到任务：页面本来就有任务时按保存值恢复；否则视为用户刚进入新任务。
      sawTaskRun = true
      if (options.initialTaskRequested) restoreTaskMode()
      else setTaskContextEnabled(true)
    } else if (shouldActivateTaskMode(lastTaskRunId, next)) {
      setTaskContextEnabled(true)
    }
    lastTaskRunId = next
  })

  return {
    taskContextEnabled,
    switchingTaskMode,
    task,
    persistTaskMode,
    setTaskContextEnabled,
    toggleTaskMode,
    restoreTaskMode,
    initializeTaskMode,
    setLatestTurnRunId,
    getTaskModeRevision,
  }
}
