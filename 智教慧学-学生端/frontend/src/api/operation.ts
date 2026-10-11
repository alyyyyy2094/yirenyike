import request from '@/utils/request'

/** 结构操作交互题（过程性知识载体 M1：栈/队列），判分以后端状态机复算为准 */

export interface OpAction {
  op: string
  value?: string | null
}

export interface OperationState {
  type: 'stack' | 'queue'
  slots: (string | null)[]
  top?: number
  front?: number
  rear?: number
}

export interface OperationQuestionItem {
  id: number
  course_id: number | null
  structure_type: string
  title: string
  initial_state: OperationState
  expected_ops: OpAction[]
  values_pool: string[]
  hint: string | null
  difficulty: number
  kg_node_name: string | null
}

export interface OperationStatus {
  total: number
  right: number
  wrong: number
  untouched: number
  per_question: Record<string, 'right' | 'wrong'>
}

export interface OperationStepResult {
  step_idx: number
  expected: OpAction
  ok: boolean
  attempts: number
  error: string | null
}

export interface OperationSubmitResult {
  record_id: number
  is_correct: boolean
  perfect: boolean
  first_wrong_idx: number | null
  steps: OperationStepResult[]
  overflow_actions: string[]
  final_state: OperationState
}

export const fetchOperationQuestions = (): Promise<{ questions: OperationQuestionItem[] }> => {
  return request.get<{ questions: OperationQuestionItem[] }>('/operation/questions')
}

export const fetchOperationStatus = (): Promise<OperationStatus> => {
  return request.get<OperationStatus>('/operation/status')
}

export const submitOperation = (questionId: number, actions: OpAction[]): Promise<OperationSubmitResult> => {
  return request.post<OperationSubmitResult>(`/operation/questions/${questionId}/submit`, { actions })
}
