export type LearningEntry = 'legacy' | 'runtime'

const ENTRIES: LearningEntry[] = ['legacy', 'runtime']

export function normalizeLearningEntry(value: unknown): LearningEntry | null {
  if (typeof value !== 'string') return null
  const normalized = value.trim().toLowerCase()
  return (ENTRIES as string[]).includes(normalized) ? normalized as LearningEntry : null
}

/**
 * 默认入口迁移的开关解析：
 * - 查询参数优先（方便测试/灰度单次预览）；
 * - 其次构建时 VITE_LEARNING_ENTRY；
 * - 都没有时保持旧工作台，避免未完成迁移时误切默认入口。
 */
export function resolveLearningEntry(queryValue: unknown, envValue: unknown): LearningEntry {
  return normalizeLearningEntry(queryValue)
    ?? normalizeLearningEntry(envValue)
    ?? 'legacy'
}
