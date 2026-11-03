import request from '@/utils/request'

export interface LearningReceipt {
  id: string
  activity_id: string
  status: 'open' | 'graded' | 'synced'
  answer_saved: boolean
  correct: boolean | null
  assisted: boolean
  effects: Record<string, 'success' | 'pending'>
}
export interface LearningActivity {
  id: string
  position: number
  mode: 'learn' | 'practice' | 'independent_check'
  status: 'pending' | 'in_progress' | 'completed' | 'replaced'
  title: string
  resource_version: string
  attempt: LearningReceipt | null
}
export interface LearningRun {
  id: string
  course_id: number
  goal: string
  scope: string
  minutes: number
  version: number
  status: 'planning' | 'awaiting_confirmation' | 'active' | 'paused' | 'completed' | 'ended' | 'blocked'
  phase: string
  gaps: string[]
  created_at: string
  updated_at: string
  planning_requests: number
  completion_policy: { required_distinct_new_trees: number; require_unassisted: true }
  current_activity_id: string | null
  independent_passed: number
  proposal: { decision_id: string; goal_summary: string; activities: { mode: string; title: string }[] } | null
  activities: LearningActivity[]
}
export interface LearningCatalog {
  course_id: number
  course_name: string
  catalog_version: number
  scope: 'binary_tree.inorder'
  scope_label: string
}
export interface ActivityContent { body?: string; question_description?: string; question_options?: string[] }
export interface LearningMutationResult {
  run: LearningRun
  content?: ActivityContent | null
  notice?: string
  hint?: string
  receipt?: LearningReceipt
  explanation?: string
}

export const learningRunsApi = {
  catalogs: () => request.get<LearningCatalog[]>('/learning/catalogs'),
  list: () => request.get<LearningRun[]>('/learning/runs'),
  read: (id: string) => request.get<LearningRun>(`/learning/runs/${encodeURIComponent(id)}`),
  // 同一次操作的 request_id 与请求体由调用方保留；网络重试不能生成新标识。
  mutate: (path: string, body: Record<string, unknown>) => request.post<LearningRun | LearningMutationResult>(path, body, { timeout: 65000 }),
}
