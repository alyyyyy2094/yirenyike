import type {
  LearningMemoryCoverage, LearningMemoryNode, MemoryAnchor, MemoryNodeStatus,
} from '@/api/studyPlan'
import { formatUtcDateTime } from '@/utils/datetime'

export const memoryTypeLabels: Record<string, string> = {
  evidence: '证据',
  fact: '事实',
  abstract: '抽象',
}

export const memoryStatusLabels: Record<MemoryNodeStatus, string> = {
  active: '有效',
  superseded: '已替代',
  deleted: '已删除',
}

export const memoryConfidenceLabels: Record<string, string> = {
  low: '低',
  medium: '中',
  high: '高',
}

export const memoryMethodLabels: Record<string, string> = {
  bfs: 'BFS',
  quick_partition: '快速排序',
  circular_queue: '循环队列',
  kmp_next: 'KMP',
}

const methodOrder = ['bfs', 'quick_partition', 'circular_queue', 'kmp_next']

export function memoryMethodLabel(method: string | null | undefined): string {
  if (!method) return '未标注方法'
  return memoryMethodLabels[method] ?? method
}

export function memoryAnchorLabel(
  detailKey: string | null | undefined, anchors: MemoryAnchor[],
): string {
  if (!detailKey) return '未标注检查点'
  return anchors.find(item => item.detail_key === detailKey)?.label ?? detailKey
}

export function memoryNodeEvidenceCount(node: LearningMemoryNode): number {
  return node.evidence_refs?.length ?? 0
}

export function memoryNodeTime(node: LearningMemoryNode): string {
  return formatUtcDateTime(node.updated_at) || formatUtcDateTime(node.created_at)
}

export interface MemoryNodeFilter {
  status?: 'active' | 'all'
  method?: string
  query?: string
}

export function filterMemoryNodes(
  nodes: LearningMemoryNode[], anchors: MemoryAnchor[], filter: MemoryNodeFilter = {},
): LearningMemoryNode[] {
  const status = filter.status ?? 'active'
  const query = (filter.query ?? '').trim().toLowerCase()
  return nodes.filter(node => {
    if (status === 'active' && node.status !== 'active') return false
    if (filter.method && node.method !== filter.method) return false
    if (!query) return true
    const haystack = [
      node.claim,
      node.detail_key ?? '',
      node.section_uid ?? '',
      memoryMethodLabel(node.method),
      memoryAnchorLabel(node.detail_key, anchors),
    ].join(' ').toLowerCase()
    return haystack.includes(query)
  })
}

export interface MemoryNodeGroup {
  method: string
  label: string
  items: LearningMemoryNode[]
}

export function groupMemoryNodes(
  nodes: LearningMemoryNode[], anchors: MemoryAnchor[],
): MemoryNodeGroup[] {
  const groups = new Map<string, LearningMemoryNode[]>()
  for (const node of nodes) {
    const method = node.method ?? ''
    const items = groups.get(method) ?? []
    items.push(node)
    groups.set(method, items)
  }
  return [...groups.entries()]
    .map(([method, items]) => ({
      method,
      label: memoryMethodLabel(method),
      items: items.sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || '')),
    }))
    .sort((a, b) => {
      const left = methodOrder.indexOf(a.method)
      const right = methodOrder.indexOf(b.method)
      return (left < 0 ? 99 : left) - (right < 0 ? 99 : right) || a.label.localeCompare(b.label)
    })
}

export function coveragePercent(coverage: LearningMemoryCoverage | null): string {
  if (!coverage || !coverage.registered) return '0%'
  return `${Math.round(coverage.ratio * 100)}%`
}

export function coverageMethodText(item: { covered: number; registered: number }): string {
  return `${item.covered}/${item.registered}`
}
