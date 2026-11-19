import { expect, it } from 'vitest'
import type { LearningRun } from '@/api/learningRuns'
import { tutoringAvailability, tutoringUnavailable } from '../tutoringFeedback'

function task(status = 'active', remaining = 3, activityRemaining = 1) {
  return { status, tutoring_budget: { remaining, remaining_by_activity: { activity: activityRemaining } } } as unknown as LearningRun
}

it('无累计上限时不再按历史零剩余额度禁用，但暂停保护仍生效', () => {
  const run = { status: 'active', agent_budget: { unlimited: true, remaining: null, roles: { tutoring: null } },
    tutoring_budget: { unlimited: true, remaining: null, remaining_by_activity: { activity: null } } } as unknown as LearningRun
  expect(tutoringUnavailable(run, 'activity')).toBe(false)
  expect(tutoringAvailability(run, 'activity')).toBe('')
  run.status = 'paused'
  expect(tutoringUnavailable(run, 'activity')).toBe(true)
})

it('任务额度和活动额度分别耗尽时说明原因并保留原学习路径', () => {
  expect(tutoringUnavailable(task('active', 0), 'activity')).toBe(true)
  expect(tutoringAvailability(task('active', 0), 'activity')).toContain('本任务')
  expect(tutoringUnavailable(task('active', 3, 0), 'activity')).toBe(true)
  expect(tutoringAvailability(task('active', 3, 0), 'activity')).toContain('提示和提交后讲解共用')
  expect(tutoringAvailability(task(), 'activity')).toContain('1 次')
  expect(tutoringUnavailable(task(), 'activity')).toBe(false)
})

it('暂停及结束说明限制，已完成任务仍允许查看并请求讲解', () => {
  expect(tutoringAvailability(task('paused'), 'activity')).toContain('继续任务')
  expect(tutoringUnavailable(task('ended'), 'activity')).toBe(true)
  expect(tutoringUnavailable(task('completed'), 'activity')).toBe(false)
})

it('兼容无额度字段的旧响应，不虚构剩余次数', () => {
  const legacy = { status: 'active' } as LearningRun
  expect(tutoringAvailability(legacy, 'activity')).toBe('')
  expect(tutoringUnavailable(legacy, 'activity')).toBe(false)
})
it('三角色总额或辅导角色额度耗尽时不能使用活动剩余额度', () => {
  const run = { status: 'active', tutoring_budget: { remaining: 6, remaining_by_activity: { a: 6 } },
    agent_budget: { remaining: 0, roles: { tutoring: 0 } } } as unknown as LearningRun
  expect(tutoringUnavailable(run, 'a')).toBe(true)
  expect(tutoringAvailability(run, 'a')).toContain('模型总额或辅导额度已用完')
})
