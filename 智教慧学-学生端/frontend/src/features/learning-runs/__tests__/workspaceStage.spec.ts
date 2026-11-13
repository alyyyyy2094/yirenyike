import { describe, expect, it } from 'vitest'
import { resolveWorkspaceStage, WORKSPACE_STAGES } from '../workspaceStage'

describe('resolveWorkspaceStage', () => {
  it('没有任务和目标草案时处于目标发现', () => {
    expect(resolveWorkspaceStage({ hasRun: false, hasGoalPlan: false, hasLastResult: false })).toBe('discover')
  })

  it('目标草案已生成时进入确认', () => {
    expect(resolveWorkspaceStage({ hasRun: false, hasGoalPlan: true, hasLastResult: false })).toBe('confirm')
  })

  it('进行中任务进入执行', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'active', hasGoalPlan: false, hasLastResult: false, currentActivityStatus: 'in_progress',
    })).toBe('execute')
  })

  it('任务等待确认或规划时仍处于确认', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'awaiting_confirmation', hasGoalPlan: false, hasLastResult: false, currentActivityStatus: null,
    })).toBe('confirm')
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'planning', hasGoalPlan: false, hasLastResult: false, currentActivityStatus: null,
    })).toBe('confirm')
  })

  it('区分完成和主动结束，未完成任务不能高亮完成', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'completed', hasGoalPlan: false, hasLastResult: true, currentActivityStatus: 'completed',
    })).toBe('complete')
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'ended', hasGoalPlan: false, hasLastResult: false, currentActivityStatus: null,
    })).toBe('ended')
  })

  it('当前活动已提交且仍在看结果时进入复盘', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'active', hasGoalPlan: false, hasLastResult: true, currentActivityStatus: 'completed',
    })).toBe('review')
  })

  it('提交后下一活动仍是 pending 时仍展示复盘', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'active', hasGoalPlan: false, hasLastResult: true, currentActivityStatus: 'pending',
    })).toBe('review')
  })

  it('进入新活动后从复盘回到执行', () => {
    expect(resolveWorkspaceStage({
      hasRun: true, runStatus: 'active', hasGoalPlan: false, hasLastResult: true, currentActivityStatus: 'in_progress',
    })).toBe('execute')
  })

  it('阶段轨道保持五步顺序', () => {
    expect(WORKSPACE_STAGES.map(item => item.id)).toEqual(['discover', 'confirm', 'execute', 'review', 'complete'])
  })
})
