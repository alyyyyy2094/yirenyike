/**
 * 掌握度量纲转换的唯一入口：
 * - 图谱节点 / RAG 展示为 0～1 ratio；
 * - 掌握度账本与学情为 0～5 score。
 * 不改变任何后端字段，只在前端展示和阈值判断处显式转换。
 */
export const MASTERY_SCORE_MAX = 5
export type MasteryScale = '0-1' | '0-5'

export function masteryRatio(value: number | null | undefined, scale: MasteryScale): number | null {
  if (value == null || !Number.isFinite(value)) return null
  const ratio = scale === '0-5' ? value / MASTERY_SCORE_MAX : value
  return Math.max(0, Math.min(1, ratio))
}

export function masteryPercent(value: number | null | undefined, scale: MasteryScale): string {
  const ratio = masteryRatio(value, scale)
  return ratio == null ? '—' : `${Math.round(ratio * 100)}%`
}

export function masteryScore(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value * 10) / 10} / ${MASTERY_SCORE_MAX}`
}

/** 0～5 掌握度在进度条上的百分比宽度；null 按 0 处理，由调用方决定是否显示。 */
export function masteryWidthPercent(value: number | null | undefined): number {
  const ratio = masteryRatio(value, '0-5')
  return Math.round((ratio ?? 0) * 100)
}
