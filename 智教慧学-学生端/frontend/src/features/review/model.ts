import { STUDENT_PRACTICE, STUDENT_PRACTICE_PANEL } from '@/router/paths'
/**
 * 今日复习的纯领域规则：分区、逾期分层、搜索、定位、文案与跳转。
 * 页面和组件只消费这里的结果，不再各自写阈值或分支。
 */
import type { ReviewItem } from '@/api/consolidation'

export type ReviewRating = 'forget' | 'hard' | 'good'
export type DueFilter = 'urgent' | 'week' | 'recent' | 'all'
export type DueBucket = Exclude<DueFilter, 'all'>

/** 到期列表默认分段加载数量。 */
export const DUE_PAGE_SIZE = 12
/** 逾期分层阈值：30 天及以上为紧急，7～29 天为本周，7 天以下为近期。 */
export const URGENT_OVERDUE_DAYS = 30
export const WEEK_OVERDUE_DAYS = 7
/** 未来排期默认展示天数。 */
export const FORECAST_DAYS = 7
/** 明确未落库的 4xx：换请求号重试；网络超时和 409 保留原请求号。 */
export const REVIEW_GRADE_RENEW_STATUSES = [400, 401, 403, 404, 422] as const

export interface ReviewPartition {
  practice: ReviewItem[]
  cards: ReviewItem[]
  recalls: ReviewItem[]
}

export interface DueGroup {
  urgent: ReviewItem[]
  week: ReviewItem[]
  recent: ReviewItem[]
}

export interface ForecastDay {
  date: string
  count: number
}

export interface ReviewRouteLocation {
  path: string
  query?: Record<string, string>
}

function overdueDays(item: ReviewItem): number {
  return item.overdue_days || 0
}

/** 独立复习卡：换一组操作复验，不参与普通闪卡翻面。 */
export function isRecallItem(item: ReviewItem): boolean {
  return item.card_meta?.kind === 'learning_recall' || item.card_meta?.kind === 'method_recall'
}

/** 拍板：题/知识点去做题，普通概念卡翻面，独立复习卡单独成区。 */
export function partitionReviewItems(items: ReviewItem[]): ReviewPartition {
  return {
    practice: items.filter(item => item.target_type !== 'card'),
    cards: items.filter(item => item.target_type === 'card' && !isRecallItem(item)),
    recalls: items.filter(isRecallItem),
  }
}

export function dueBucket(item: ReviewItem): DueBucket {
  const days = overdueDays(item)
  if (days >= URGENT_OVERDUE_DAYS) return 'urgent'
  if (days >= WEEK_OVERDUE_DAYS) return 'week'
  return 'recent'
}

export function groupDueItems(practiceItems: ReviewItem[]): DueGroup {
  const group: DueGroup = { urgent: [], week: [], recent: [] }
  for (const item of practiceItems) group[dueBucket(item)].push(item)
  return group
}

/** 首次加载默认停在最需要处理的一层；没有到期项时显示全部。 */
export function defaultDueFilter(practiceItems: ReviewItem[]): DueFilter {
  const group = groupDueItems(practiceItems)
  if (group.urgent.length) return 'urgent'
  if (group.week.length) return 'week'
  if (group.recent.length) return 'recent'
  return 'all'
}

export function reviewItemTitle(item: ReviewItem): string {
  if (item.target_type === 'question') return item.question_stem || `题目 #${item.question_id}`
  return item.kg_node_name || '未知知识点'
}

export function reviewItemBadge(item: ReviewItem): string {
  if (item.target_type === 'question') return '题'
  if (item.target_type === 'card') return '概念卡'
  return '知识点'
}

export function reviewItemMeta(item: ReviewItem): string {
  const round = item.reps > 0 ? `第 ${item.reps + 1} 轮` : '首轮'
  const overdue = item.overdue_days > 0 ? ` · 逾期 ${item.overdue_days} 天` : ''
  return `隔 ${item.interval_days} 天 · ${round}${overdue}`
}

/** 搜索优先于分层筛选；搜索范围为题干/知识点名。 */
export function filterDueItems(items: ReviewItem[], filter: DueFilter, keyword: string): ReviewItem[] {
  const normalized = keyword.trim().toLowerCase()
  if (normalized) {
    return items.filter(item =>
      reviewItemTitle(item).toLowerCase().includes(normalized)
      || (item.kg_node_name ?? '').toLowerCase().includes(normalized),
    )
  }
  if (filter === 'all') return items
  return items.filter(item => dueBucket(item) === filter)
}

/**
 * 深链接定位：显式 focus_items 优先；否则按小节名做包含匹配，
 * 兼容“6.3 图的遍历”与“图的遍历”两种写法。
 */
export function focusReviewIds(
  items: ReviewItem[],
  focusIds: string[],
  sectionName: string,
): Set<string> {
  if (focusIds.length) return new Set(focusIds)
  if (!sectionName) return new Set()
  const code = sectionName.split(/\s+/)[0]
  return new Set(items
    .filter(item => item.kg_node_name && (
      item.kg_node_name === sectionName
      || item.kg_node_name.includes(sectionName)
      || sectionName.includes(item.kg_node_name)
      || item.kg_node_name.startsWith(code)))
    .map(item => String(item.id)))
}

/** 定位到第 N 个到期项时至少展开到它；默认仍保留一页。 */
export function focusItemLimit(
  practiceItems: ReviewItem[],
  focusSet: Set<string>,
  fallback = DUE_PAGE_SIZE,
): number {
  return practiceItems.reduce(
    (limit, item, index) => focusSet.has(String(item.id)) ? Math.max(limit, index + 1) : limit,
    fallback,
  )
}

export function forecastTotal(forecast: ForecastDay[]): number {
  return forecast.reduce((sum, day) => sum + day.count, 0)
}

export function forecastMaxCount(forecast: ForecastDay[]): number {
  return Math.max(1, ...forecast.map(day => day.count))
}

/** 0 也用最小可见高度；正数至少 16%，避免柱形贴地看不见。 */
export function forecastBarHeight(count: number, max: number): string {
  return `${Math.max(count > 0 ? 16 : 5, Math.round((count / max) * 100))}%`
}

export function reviewGradeLabel(rating: ReviewRating): string {
  if (rating === 'forget') return '忘了'
  if (rating === 'hard') return '费劲'
  return '顺利'
}

export function reviewGradeSuccessMessage(rating: ReviewRating): string {
  return `「${reviewGradeLabel(rating)}」已记录——${rating === 'forget' ? '明天重来' : '已排入下一间隔'}`
}

export function shouldRenewReviewGradeRequest(status: number | undefined): boolean {
  return status !== undefined && (REVIEW_GRADE_RENEW_STATUSES as readonly number[]).includes(status)
}

/** 学习弹层里的换题方向：题目回任务，知识点去刷同类题。 */
export function studySwapLabel(item: ReviewItem): string {
  return item.target_type === 'question' ? '带入学习任务，换题验证' : '去练该知识点的同类题'
}

/** 到期项「去做」：题目直达练习面板，知识点按名称进入练习。 */
export function reviewPracticeLocation(item: ReviewItem): ReviewRouteLocation | null {
  if (item.target_type === 'question' && item.question_id) {
    return { path: STUDENT_PRACTICE_PANEL, query: { questionId: String(item.question_id) } }
  }
  if (item.kg_node_name) {
    return { path: STUDENT_PRACTICE, query: { kg_node_name: item.kg_node_name } }
  }
  return null
}
