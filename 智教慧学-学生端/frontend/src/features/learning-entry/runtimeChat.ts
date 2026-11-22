import type { RuntimeTurnSnapshot } from '@/api/teachingRuntime'

export type RuntimeChatKind = 'auto' | 'note'

export interface RuntimeTaskContext {
  runId: string
  goal: string
  status: string
  activityId: string | null
  activityTitle: string | null
  activityMode: string | null
  attemptId: string | null
  sectionUid: string | null
  runVersion: number
  attemptVersion: number | null
}

export interface RuntimeChatReply {
  text: string
  waiting: boolean
  waitId: string | null
  waitPrompt: string
  error: string
  turnId: string
}

export function runtimeChatCommand(kind: RuntimeChatKind, text: string) {
  return kind === 'note'
    ? { kind: 'note' as const, arguments: { text } }
    : { kind: 'auto' as const, arguments: {} }
}

function artifactText(snapshot: RuntimeTurnSnapshot): string {
  for (const artifact of snapshot.artifacts) {
    const data = artifact.data || {}
    for (const key of ['text', 'reply', 'message']) {
      const value = data[key]
      if (typeof value === 'string' && value.trim()) return value.trim()
    }
  }
  return ''
}

/**
 * 运行时回合 -> 学生可读回复。等待和错误分开返回，调用方不能把
 * “等待补充”当成答案，也不能把失败吞成空回复。
 */
export function extractRuntimeReply(snapshot: RuntimeTurnSnapshot): RuntimeChatReply {
  const result = snapshot.result || {}
  const resultText = typeof result.text === 'string' ? result.text.trim() : ''
  const error = snapshot.error
  const waiting = snapshot.status === 'waiting' && !!snapshot.wait
  return {
    text: resultText || artifactText(snapshot),
    waiting,
    waitId: snapshot.wait?.wait_id ?? null,
    waitPrompt: snapshot.wait?.prompt ?? '',
    error: error ? String(error.message || error.code || '运行时执行失败') : '',
    turnId: snapshot.turn_id,
  }
}

export function runtimeStatusLabel(status: RuntimeTurnSnapshot['status']): string {
  return {
    accepted: '已接收',
    running: '执行中',
    waiting: '等待补充',
    finished: '已完成',
    failed: '失败',
    cancelled: '已取消',
  }[status] || status
}
