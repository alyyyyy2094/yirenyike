import { STUDENT_PRACTICE_PANEL } from '@/router/paths'
/** 错题共性的纯规则：严重度分层、集中度排序、搜索、共性本幂等键与行内文案。 */
import type { MistakeInsightItem, MistakePattern, MistakePatternEntry } from '@/api/mistakes'
import { stateTypeLabel } from '@/utils/stateDetails'
import { formatUtcDate } from '@/utils/datetime'

export type MistakeFilter = 'high' | 'medium' | 'low' | 'all'
export type MistakeSeverity = Exclude<MistakeFilter, 'all'>

/** 当前不同错题数：3 道及以上为重点，2 道需关注，1 道单次。 */
export const HIGH_WRONG_THRESHOLD = 3
export const MEDIUM_WRONG_THRESHOLD = 2
/** 集中度排行默认展示条数。 */
export const CHART_ITEM_LIMIT = 8
/** 列表默认分段数量。 */
export const PATTERN_PAGE_SIZE = 24

export interface MistakeGroups {
  high: MistakePattern[]
  medium: MistakePattern[]
  low: MistakePattern[]
}

export function severityOf(count: number): MistakeSeverity {
  if (count >= HIGH_WRONG_THRESHOLD) return 'high'
  if (count >= MEDIUM_WRONG_THRESHOLD) return 'medium'
  return 'low'
}

export function severityClass(count: number): string {
  return severityOf(count)
}

export function groupMistakes(items: MistakePattern[]): MistakeGroups {
  const groups: MistakeGroups = { high: [], medium: [], low: [] }
  for (const item of items) groups[severityOf(item.wrong_question_count)].push(item)
  return groups
}

/** 首次加载默认只看重点；重点为空时退到需关注/全部。 */
export function defaultMistakeFilter(groups: MistakeGroups): MistakeFilter {
  if (groups.high.length) return 'high'
  if (groups.medium.length) return 'medium'
  return 'all'
}

export function chartItems(items: MistakePattern[], limit = CHART_ITEM_LIMIT): MistakePattern[] {
  return [...items]
    .sort((a, b) => b.wrong_question_count - a.wrong_question_count)
    .slice(0, limit)
}

export function maxWrongCount(items: MistakePattern[]): number {
  return Math.max(1, ...items.map(item => item.wrong_question_count))
}

export function barWidth(count: number, max: number): string {
  return `${Math.max(8, Math.round((count / max) * 100))}%`
}

/** 搜索优先于严重度筛选；搜索范围为知识点名。 */
export function filterMistakes(
  items: MistakePattern[],
  filter: MistakeFilter,
  keyword: string,
): MistakePattern[] {
  const normalized = keyword.trim().toLowerCase()
  if (normalized) {
    return items.filter(item => (item.node_name ?? '').toLowerCase().includes(normalized))
  }
  if (filter === 'all') return items
  return items.filter(item => severityOf(item.wrong_question_count) === filter)
}

/** 条目主粒度＝知识点×题型；题型取该知识点当前错题里最多的那类。 */
export function dominantType(pattern: MistakePattern): string | null {
  const entries = Object.entries(pattern.question_type_counts)
  if (!entries.length) return null
  return entries.sort((a, b) => b[1] - a[1])[0][0]
}

/** 与后端 active_entries 的幂等键一致的展示键（图+知识点+题型）。 */
export function entryKey(kgId: number | null, nodeName: string | null, questionType: string | null): string {
  return `${kgId ?? ''}:${nodeName ?? ''}:${questionType ?? ''}`
}

export function patternKey(pattern: MistakePattern): string {
  return entryKey(pattern.kg_id, pattern.node_name, dominantType(pattern))
}

export function bookHasPattern(pattern: MistakePattern, bookItems: MistakePatternEntry[]): boolean {
  const key = patternKey(pattern)
  return bookItems.some(item =>
    item.status === 'active'
    && entryKey(item.kg_id, item.kg_node_name, item.question_type) === key)
}

export function insightFor(
  pattern: MistakePattern,
  insights: Map<string, MistakeInsightItem>,
): MistakeInsightItem | undefined {
  return pattern.node_name ? insights.get(pattern.node_name) : undefined
}

export function typeChips(pattern: MistakePattern): string {
  return Object.entries(pattern.question_type_counts)
    .map(([type, count]) => `${stateTypeLabel(type)} ${count}`)
    .join(' · ')
}

/** 接口明确该字段不可用于推断趋势；created_at 为 UTC 存储，转本地日期。 */
export function formatRecordedAt(iso: string | null): string {
  return formatUtcDate(iso)
}

export function extractError(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item: any) => item.msg || JSON.stringify(item)).join('；')
  }
  return error?.message || fallback
}

export function practiceLocation(pattern: MistakePattern) {
  if (!pattern.node_name || !pattern.course_id) return null
  return {
    path: STUDENT_PRACTICE_PANEL,
    query: { mode: 'flow', module: String(pattern.course_id), names: pattern.node_name },
  }
}
