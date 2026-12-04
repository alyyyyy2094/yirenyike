/**
 * 节点学习状态明细的纯展示映射（2026-10-17）。
 *
 * 图谱节点角标点开后的列表要用：题型/来源中文标签、复习条目标题、到期文案。
 * 纯函数、无副作用，便于单测与在多个组件间复用同一口径。
 */
import type { ReviewStateItem } from '@/api/knowledge'
import { questionTypeLabel } from '@/constants/questionTypes'

/** 题型码 → 中文（与题库/试卷/记录共用 constants/questionTypes 的唯一映射）。 */
export function stateTypeLabel(type?: string | null): string {
  return questionTypeLabel(type)
}

/** 来源码 → 中文（卡点/共性条目展示用） */
const STATE_SOURCE_LABELS: Record<string, string> = {
  manual: '手动',
  chat: '题目问答',
  feedback: '反馈',
  review: '复习',
  operation: '操作题错步',
  insight: 'AI 归纳',
}

export function stateSourceLabel(source?: string | null): string {
  if (!source) return ''
  return STATE_SOURCE_LABELS[source] ?? source
}

/** 到期复习条目的标题：题目显示题干（截断由样式控制），概念卡/知识点复习显示挂接节点名 */
export function reviewItemTitle(item: ReviewStateItem, nodeName: string): string {
  const stem = (item.question_stem || '').trim()
  if (item.target_type === 'question') return stem || '题目复习'
  if (item.target_type === 'card') return `概念卡 · ${nodeName}`
  return `知识点复习 · ${nodeName}`
}

/** 到期文案 */
export function overdueText(days: number): string {
  const d = Number.isFinite(days) ? Math.floor(days) : 0
  if (d <= 0) return '今天到期'
  return `逾期 ${d} 天`
}
