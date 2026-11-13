/** 学习工作台的唯一主状态：目标发现 → 目标确认 → 执行 → 复盘 → 完成。 */
export type WorkspaceStage = 'discover' | 'confirm' | 'execute' | 'review' | 'complete' | 'ended'

export interface WorkspaceStageInput {
  hasRun: boolean
  runStatus?: string | null
  hasGoalPlan: boolean
  hasLastResult: boolean
  currentActivityStatus?: string | null
}

/**
 * 只按服务端状态和当前页面证据判断主状态，不猜测学生意图。
 * 复盘只在当前活动已提交且仍显示本次结果时成立；进入新活动后回到执行。
 */
export function resolveWorkspaceStage(input: WorkspaceStageInput): WorkspaceStage {
  if (input.hasRun) {
    if (input.runStatus === 'ended') return 'ended'
    if (input.runStatus === 'completed') return 'complete'
    if (input.runStatus === 'planning' || input.runStatus === 'awaiting_confirmation') return 'confirm'
    // 提交后即使下一活动仍是 pending，也应进入复盘态展示本次结果；进入下一活动后回到执行。
    if (input.hasLastResult && ['active', 'blocked'].includes(input.runStatus ?? '')
      && input.currentActivityStatus !== 'in_progress') return 'review'
    return 'execute'
  }
  if (input.hasGoalPlan) return 'confirm'
  return 'discover'
}

export const WORKSPACE_STAGES: { id: WorkspaceStage; label: string; hint: string }[] = [
  { id: 'discover', label: '说目标', hint: '用自己的话说想学什么' },
  { id: 'confirm', label: '确认', hint: '核对范围、方法与完成依据' },
  { id: 'execute', label: '学习', hint: '专注当前阅读、练习或验证' },
  { id: 'review', label: '复盘', hint: '对照结果与诊断再决定下一步' },
  { id: 'complete', label: '完成', hint: '保留证据，回到路线继续' },
]
