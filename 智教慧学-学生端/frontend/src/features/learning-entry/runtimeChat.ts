import type { RuntimeCommand, RuntimeTurnSnapshot } from '@/api/teachingRuntime'

export type RuntimeChatKind = 'auto' | 'note'

export type RuntimeFormalAction = 'help' | 'replace' | 'retry_practice' | 'pause' | 'resume' | 'end'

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

/**
 * P5 正式命令参数：attempt 动作沿用旧服务的 expected_version 口径（任务版本），
 * run 动作只带 run_id。调用前必须确认学生已点二次确认。
 */
export function formalCommandForAction(
  action: RuntimeFormalAction,
  context: RuntimeTaskContext,
): RuntimeCommand | null {
  if (['help', 'replace', 'retry_practice'].includes(action)) {
    if (!context.attemptId) return null
    return {
      kind: 'formal',
      arguments: {
        action,
        attempt_id: context.attemptId,
        expected_version: context.runVersion,
      },
    }
  }
  return {
    kind: 'formal',
    arguments: {
      action,
      run_id: context.runId,
      expected_version: context.runVersion,
    },
  }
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
  const effect = result.formal_effect as Record<string, unknown> | undefined
  const error = snapshot.error
  const waiting = snapshot.status === 'waiting' && !!snapshot.wait
  if (effect) {
    const status = String(effect.status || 'unknown')
    const action = String(effect.action || 'formal')
    const message = effect.error_message
      || (status === 'unknown' ? '效果未知，请刷新原任务核对' : effect.error_code)
    return {
      text: `正式命令 ${action}：${status}`,
      waiting: false,
      waitId: null,
      waitPrompt: '',
      error: status === 'failed' || status === 'unknown'
        ? String(message || (status === 'unknown' ? '效果未知，请刷新原任务核对' : '正式命令失败'))
        : '',
      turnId: snapshot.turn_id,
    }
  }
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
