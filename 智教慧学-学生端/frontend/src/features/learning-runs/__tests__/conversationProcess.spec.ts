import { describe, expect, it } from 'vitest'
import {
  answerProcess, drawingProcess, exampleProcess, referenceProcess, tutoringProcess,
} from '../conversationProcess'
import type { LearningTutoring } from '@/api/learningRuns'

const record = (overrides: Partial<LearningTutoring> = {}): LearningTutoring => ({
  id: 't1', activity_id: 'a1', attempt_id: null, target_kind: 'current_activity', request_kind: 'hint',
  student_question: '为什么先入队？', status: 'completed', created_at: new Date().toISOString(), finished_at: null,
  result: {
    text: '先标记再入队。', model: 'deepseek-flash',
    citations: [{ resource_id: 'r1', title: '教材', resource_version: 'v1' }],
  },
  ...overrides,
} as LearningTutoring)

describe('对话思考过程', () => {
  it('BFS 绘图按结果给出不同终态', () => {
    const ok = drawingProcess('ok')
    expect(ok).toHaveLength(5)
    expect(ok[ok.length - 1]?.label).toContain('步骤卡')
    expect(ok.every(item => item.state === 'done')).toBe(true)
    const clarify = drawingProcess('clarify')
    expect(clarify[clarify.length - 1]?.state).toBe('active')
    expect(clarify[clarify.length - 1]?.label).toContain('补充起点')
    const rejected = drawingProcess('rejected')
    expect(rejected[rejected.length - 1]?.state).toBe('error')
  })

  it('教材检索和普通演算保持短流程', () => {
    expect(referenceProcess().map(item => item.label)).toContain('检索公开 OpenDSA 索引')
    expect(exampleProcess('BFS 图')[2]?.detail).toContain('不计入任务进度')
  })

  it('辅导记录展示意图、来源、模型和回复', () => {
    const completed = tutoringProcess(record())
    expect(completed).toHaveLength(4)
    expect(completed[1].detail).toContain('1 条')
    expect(completed[2].detail).toContain('deepseek-flash')
    expect(completed.every(item => item.state === 'done')).toBe(true)
    const failed = tutoringProcess(record({ status: 'failed', result: null }))
    expect(failed[2].state).toBe('error')
    expect(failed[3].state).toBe('error')
  })

  it('作答反馈不暴露原始推理，只列可见处理步骤', () => {
    const steps = answerProcess()
    expect(steps.map(item => item.label)).toEqual(['识别为本题作答', '提交服务端判分', '更新学习证据'])
    expect(steps.some(item => /思维链|推理|prompt/i.test(item.label + (item.detail ?? '')))).toBe(false)
  })
})
