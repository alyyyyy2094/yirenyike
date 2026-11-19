import type { LearningActivity, LearningRun, LearningTutoring } from '@/api/learningRuns'

export type TutoringMode = 'reading' | 'hint' | 'submitted'

export function tutoringMode(run: LearningRun, activity: LearningActivity): TutoringMode | null {
  if (activity.attempt?.status === 'synced' && activity.answer_format !== 'fields'
    && ['active', 'completed', 'blocked'].includes(run.status)) return 'submitted'
  if (run.status !== 'active' || run.current_activity_id !== activity.id || activity.status !== 'in_progress') return null
  if (activity.attempt?.status === 'open') return 'hint'
  return activity.mode === 'learn' && !activity.attempt ? 'reading' : null
}

export function matchesTutoringMode(record: LearningTutoring, activity: LearningActivity, mode: TutoringMode | null): boolean {
  if (!mode || record.activity_id !== activity.id || record.attempt_id !== (activity.attempt?.id ?? null)) return false
  return record.target_kind === (mode === 'submitted' ? 'submitted_attempt' : 'current_activity')
    && record.request_kind === (mode === 'hint' ? 'hint' : 'explanation')
}

export function tutoringAvailability(run: LearningRun | null, activityId: string): string {
  if (!run) return '请先读取任务。'
  if (run.status === 'paused') return '任务已暂停，继续任务后可请求辅导。'
  if (!['active', 'completed', 'blocked'].includes(run.status)) return '当前任务状态不能请求辅导，仍可查看已保存记录。'
  if (run.agent_budget && !run.agent_budget.unlimited && ((run.agent_budget.remaining ?? 1) <= 0 || (run.agent_budget.roles.tutoring ?? 1) <= 0)) return '本任务的模型总额或辅导额度已用完，仍可继续原活动并查看已保存回答。'
  const budget = run.tutoring_budget
  if (!budget || budget.unlimited) return ''
  if ((budget.remaining ?? 1) <= 0) return '本任务的 AI 辅导次数已用完，仍可继续学习、作答及查看已有讲解。'
  if ((budget.remaining_by_activity[activityId] ?? 1) <= 0) return '本活动的 AI 辅导次数已用完，提示和提交后讲解共用次数；仍可继续原活动。'
  const remaining = budget.remaining_by_activity[activityId]
  return remaining == null ? '' : `本活动还可请求 ${remaining} 次辅导，提示和提交后讲解共用次数。`
}

export function tutoringUnavailable(run: LearningRun | null, activityId: string): boolean {
  return !run || !['active', 'completed', 'blocked'].includes(run.status)
    || (!run.agent_budget?.unlimited && ((run.agent_budget?.remaining ?? 1) <= 0
      || (run.agent_budget?.roles.tutoring ?? 1) <= 0))
    || (!run.tutoring_budget?.unlimited && ((run.tutoring_budget?.remaining ?? 1) <= 0
      || (run.tutoring_budget?.remaining_by_activity[activityId] ?? 1) <= 0))
}
