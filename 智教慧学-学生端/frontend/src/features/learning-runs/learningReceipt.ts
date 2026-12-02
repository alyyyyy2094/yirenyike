/** 学习结果回执的前端辅助：稳定请求号、待同步状态与本机恢复入口。 */
import type { LearningWriteReceipt } from '@/api/learningReliability'
import { accountStorageKey } from '@/utils/accountSession'

export type ReceiptKind = LearningWriteReceipt['kind']

const EFFECT_LABELS: Record<string, string> = {
  answer_saved: '答案保存',
  grading: '判分',
  mastery: '掌握度',
  review: '复习队列',
  profile: '学习画像',
  plan: '学习计划',
  task_progress: '任务进度',
}

export function effectLabel(effect: string): string {
  return EFFECT_LABELS[effect] ?? effect
}

export function effectStateLabel(state: string): string {
  if (state === 'success') return '已同步'
  if (state === 'pending') return '待同步'
  if (state === 'blocked') return '题源变化'
  return '不适用'
}

export function receiptNeedsAttention(receipt?: LearningWriteReceipt | null): boolean {
  return Boolean(receipt && receipt.status !== 'synced')
}

export function receiptTitle(receipt: LearningWriteReceipt): string {
  if (receipt.status === 'blocked') return '题源或归属已变化，部分记录未同步'
  return '答案已保存，部分学习记录待同步'
}

export function receiptReason(receipt: LearningWriteReceipt): string {
  if (receipt.reason === 'source_changed') {
    return '题目或课程归属已变化；已保存的答案和判分保留，未同步效果不会写到其他题目或课程。'
  }
  if (receipt.status === 'blocked') return '当前来源不可继续写入；请返回原题或课程核对。'
  return '恢复只补齐缺失的学习记录与进度，不会重新判分。'
}

/** 生成跨标签页可重试的请求号；crypto 不可用时退回时间戳 + 随机数。 */
export function newReceiptRequestId(): string {
  const cryptoObject = typeof globalThis.crypto !== 'undefined' ? globalThis.crypto : undefined
  if (cryptoObject && typeof cryptoObject.randomUUID === 'function') return cryptoObject.randomUUID()
  const random = Math.random().toString(36).slice(2, 12)
  return `req-${Date.now().toString(36)}-${random}`
}

function storageKey(kind: ReceiptKind, scope: string | number): string | null {
  const base = accountStorageKey(`learning-receipt:${kind}:${scope}`)
  return base ? `${base}:pending` : null
}

/** 记住尚未确认同步的请求号；账号切换后不会串号读取。 */
export function rememberPendingReceipt(kind: ReceiptKind, scope: string | number, requestId: string): void {
  const key = storageKey(kind, scope)
  if (!key) return
  try {
    localStorage.setItem(key, JSON.stringify({ requestId, at: Date.now() }))
  } catch {
    /* 隐私模式或配额不足时只保留内存态 */
  }
}

export function pendingReceiptId(kind: ReceiptKind, scope: string | number): string | null {
  const key = storageKey(kind, scope)
  if (!key) return null
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { requestId?: unknown }
    return typeof parsed.requestId === 'string' && parsed.requestId.length >= 8 ? parsed.requestId : null
  } catch {
    return null
  }
}

export function forgetPendingReceipt(kind: ReceiptKind, scope: string | number): void {
  const key = storageKey(kind, scope)
  if (!key) return
  try {
    localStorage.removeItem(key)
  } catch {
    /* 忽略本机存储失败 */
  }
}

/** 同一次提交重试复用请求号；新作答或明确改评分时才换号。 */
export function reuseOrCreateReceiptId(kind: ReceiptKind, scope: string | number): string {
  return pendingReceiptId(kind, scope) ?? newReceiptRequestId()
}
