import { expect, it } from 'vitest'
import type { LearningRun } from '@/api/learningRuns'
import { tutoringAvailability, tutoringUnavailable } from '../tutoringFeedback'

function task(status = 'active', remaining = 3, activityRemaining = 1) {
  return { status, tutoring_budget: { remaining, remaining_by_activity: { activity: activityRemaining } } } as unknown as LearningRun
}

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
