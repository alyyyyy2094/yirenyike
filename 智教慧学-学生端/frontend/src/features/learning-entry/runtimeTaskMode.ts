import { accountStorageKey } from '@/utils/accountSession'

/**
 * 对话工作台的“任务模式/普通模式”选择只保存在本机。
 * key 由账号 + 课程 + 对话组成，避免切换账号或切换对话时串用上一次选择；
 * 这里不写后端字段，也不改变正式任务的绑定与写权限。
 */
const STORAGE_PREFIX = 'runtime-task-mode'

type ModeStorage = Pick<Storage, 'getItem' | 'setItem'>

function resolveStorage(storage?: ModeStorage | null): ModeStorage | null {
  if (storage) return storage
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/** 只对具体对话保存模式；空对话（尚未创建）不落盘。 */
export function runtimeTaskModeStorageKey(
  courseId: number | null | undefined,
  conversationId: string,
): string | null {
  const conversation = conversationId.trim()
  if (!courseId || !conversation) return null
  return accountStorageKey(`${STORAGE_PREFIX}:${courseId}:${conversation}`)
}

export function readRuntimeTaskMode(
  courseId: number | null | undefined,
  conversationId: string,
  storage?: ModeStorage | null,
): boolean | null {
  const key = runtimeTaskModeStorageKey(courseId, conversationId)
  const target = resolveStorage(storage)
  if (!key || !target) return null
  try {
    const stored = target.getItem(key)
    if (stored === 'task') return true
    if (stored === 'normal') return false
  } catch {
    // 本机缓存不可用时按“没有保存过”处理，交给历史回合或默认普通模式。
  }
  return null
}

export function saveRuntimeTaskMode(
  courseId: number | null | undefined,
  conversationId: string,
  enabled: boolean,
  storage?: ModeStorage | null,
): void {
  const key = runtimeTaskModeStorageKey(courseId, conversationId)
  const target = resolveStorage(storage)
  if (!key || !target) return
  try {
    target.setItem(key, enabled ? 'task' : 'normal')
  } catch {
    // 存储配额或隐私模式失败不影响当前对话。
  }
}

export interface RuntimeTaskModeInput {
  /** 当前是否有可绑定的正式任务。 */
  hasTask: boolean
  /** 该对话保存过的选择；null 表示没有保存过。 */
  saved: boolean | null
  /** 当前正式任务的 run_id。 */
  currentRunId?: string | null
  /** 最近一回合实际使用的任务 run_id。 */
  latestRunId?: string | null
}

/**
 * 恢复顺序：没有当前任务一律普通；保存过的选择优先；
 * 否则看最近一回合是否绑定当前任务，拿不到就默认普通。
 */
export function resolveRuntimeTaskMode(input: RuntimeTaskModeInput): boolean {
  if (!input.hasTask) return false
  if (input.saved !== null) return input.saved
  return Boolean(input.currentRunId && input.latestRunId && input.currentRunId === input.latestRunId)
}

/** 面板已恢复完成后再看到不同的 run_id，视为进入/切换任务。 */
export function shouldActivateTaskMode(
  previousRunId: string | null | undefined,
  nextRunId: string | null | undefined,
): boolean {
  const next = nextRunId || null
  if (!next) return false
  return next !== (previousRunId || null)
}
