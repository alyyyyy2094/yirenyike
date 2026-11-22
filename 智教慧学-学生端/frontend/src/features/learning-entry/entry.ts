export type LearningEntry = 'legacy' | 'runtime' | 'auto'

const ENTRIES: LearningEntry[] = ['legacy', 'runtime', 'auto']

export function normalizeLearningEntry(value: unknown): LearningEntry | null {
  if (typeof value !== 'string') return null
  const normalized = value.trim().toLowerCase()
  return (ENTRIES as string[]).includes(normalized) ? normalized as LearningEntry : null
}

/**
 * 默认入口迁移的开关解析：
 * - 查询参数优先（方便测试/灰度单次预览或强制旧版）；
 * - 其次构建时 VITE_LEARNING_ENTRY；
 * - 都没有时使用 `auto`：由后端 `/rollout` 的稳定分桶决定新版/旧版。
 *   后端目标版本为 P3 时仍显示旧工作台，不会把未放量的运行时误当默认。
 */
export function resolveLearningEntry(queryValue: unknown, envValue: unknown): LearningEntry {
  return normalizeLearningEntry(queryValue)
    ?? normalizeLearningEntry(envValue)
    ?? 'auto'
}

/** 后端分桶结果到入口：P3 对照版本回到旧工作台，P4/P5 进入新版工作台。 */
export function runtimeEntryForAssignedVersion(version: unknown): boolean {
  return typeof version === 'string' && version.trim() !== '' && version.trim() !== 'p3'
}
