import { STUDENT_PRACTICE_PANEL } from '@/router/paths'
/** 卡点本的纯规则：按知识点分组、未解决过滤、搜索、深链接补组与重做跳转。 */
import type { StuckPointItem } from '@/api/consolidation'
import { formatUtcDate } from '@/utils/datetime'

export interface StuckGroup {
  key: string
  node: string
  items: StuckPointItem[]
}

export interface StuckGroupOptions {
  onlyOpen: boolean
  keyword: string
  focusedId: number | null
}

export const SOURCE_LABEL: Record<string, string> = {
  chat: '对话',
  review: '点评',
  manual: '手动',
  feedback: '反馈',
}

export const STUCK_GROUP_PAGE_SIZE = 10

export function parseFocusedId(value: unknown): number | null {
  return typeof value === 'string' && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value))
    ? Number(value)
    : null
}

export function groupStuckPoints(items: StuckPointItem[], options: StuckGroupOptions): StuckGroup[] {
  const keyword = options.keyword.trim().toLowerCase()
  const filtered = items.filter(item => {
    if (options.onlyOpen && item.status !== 'open' && item.id !== options.focusedId) return false
    if (!keyword) return true
    return (item.kg_node_name ?? '').toLowerCase().includes(keyword)
      || item.description.toLowerCase().includes(keyword)
      || (item.evidence ?? '').toLowerCase().includes(keyword)
  })

  const map = new Map<string, StuckPointItem[]>()
  for (const item of filtered) {
    // 未挂接知识点卡点归"未挂接知识点"兜底组（与题库/错题页口径一致）
    const key = JSON.stringify([item.kg_id, item.kg_node_name])
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(item)
  }

  return Array.from(map.entries())
    .map(([key, list]) => ({ key, node: list[0].kg_node_name || '未挂接知识点', items: list }))
    .sort((a, b) => {
      const openDiff = b.items.filter(item => item.status === 'open').length
        - a.items.filter(item => item.status === 'open').length
      return openDiff || b.items.length - a.items.length
    })
}

/** 深链接命中后续分组时，额外显示目标组，保留常规分段加载。 */
export function visibleStuckGroups(groups: StuckGroup[], limit: number, focusedId: number | null): StuckGroup[] {
  const visible = groups.slice(0, limit)
  if (!focusedId) return visible
  const focusedGroup = groups.find(group => group.items.some(item => item.id === focusedId))
  return focusedGroup && !visible.includes(focusedGroup) ? [focusedGroup, ...visible] : visible
}

export function remainingStuckGroups(groups: StuckGroup[], visible: StuckGroup[]): number {
  return Math.max(0, groups.length - visible.length)
}

export function concentratedStuckGroups(groups: StuckGroup[]): StuckGroup[] {
  return groups.filter(group => group.items.length > 1)
}

export function maxStuckGroupSize(groups: StuckGroup[]): number {
  return Math.max(1, ...groups.map(group => group.items.length))
}

export function openStuckCount(items: StuckPointItem[]): number {
  return items.filter(item => item.status === 'open').length
}

export function resolvedStuckCount(items: StuckPointItem[]): number {
  return items.filter(item => item.status === 'resolved').length
}

export function stuckNodeCount(items: StuckPointItem[]): number {
  return new Set(items.map(item => item.kg_node_name || '未挂接知识点')).size
}

export function formatStuckDate(value: string | null): string {
  return formatUtcDate(value)
}

export function stuckRedoLocation(item: StuckPointItem, questionIds: number[]) {
  return {
    path: STUDENT_PRACTICE_PANEL,
    query: {
      module: String(item.kg_id ?? 1),
      idList: questionIds.join(','),
      randomIndex: '0',
    },
  }
}
