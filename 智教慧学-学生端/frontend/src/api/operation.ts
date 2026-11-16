import type { LearningWriteReceipt } from './learningReliability'
import request from '@/utils/request'

/** 结构操作交互题（过程性知识载体 M1：栈/队列），判分以后端状态机复算为准 */

export interface OpAction {
  op: string
  value?: string | null
  pos?: number | null
}

export interface TreeNode {
  value: string
  left: TreeNode | null
  right: TreeNode | null
}

export interface OperationState {
  type: 'stack' | 'queue' | 'linked_list' | 'tree_traversal'
  slots?: (string | null)[]
  top?: number
  front?: number
  rear?: number
  traversal?: 'preorder' | 'inorder' | 'postorder'
  tree?: TreeNode | null
}

export interface OperationQuestionItem {
  id: number
  course_id: number | null
  structure_type: string
  title: string
  /** 题面陈述（模拟执行型：明示完整操作序列/目标，照题面执行零猜测） */
  description: string | null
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

/** 错步卡点候选（确认制）：前端点「记入」才走 createStuckPoint 落库 */
export interface StuckCandidatePayload {
  kg_id: number
  kg_node_uid?: string | null
  kg_node_name: string | null
  description: string
  evidence: string | null
  source: 'operation'
}

export interface OperationSubmitResult {
  receipt?: LearningWriteReceipt
  record_id: number
  is_correct: boolean
  perfect: boolean
  first_wrong_idx: number | null
  steps: OperationStepResult[]
  overflow_actions: string[]
  final_state: OperationState
  mastery_recorded: boolean
  stuck_candidates: StuckCandidatePayload[]
}

/** AI 出题草稿（不入库；确认制由前端勾选 + ingest 二次校验承载） */
export interface OperationDraft {
  title: string
  description?: string | null
  structure_type: 'linked_list' | 'tree_traversal'
  initial_state: OperationState
  expected_ops: OpAction[]
  values_pool?: string[] | null
  hint?: string | null
  difficulty?: number
  kg_node_name?: string | null
}

export const fetchOperationQuestions = (): Promise<{ questions: OperationQuestionItem[] }> => {
  return request.get<{ questions: OperationQuestionItem[] }>('/operation/questions')
}

export const fetchOperationStatus = (): Promise<OperationStatus> => {
  return request.get<OperationStatus>('/operation/status')
}

export const submitOperation = (questionId: number, actions: OpAction[], requestId?: string): Promise<OperationSubmitResult> => {
  return request.post<OperationSubmitResult>(`/operation/questions/${questionId}/submit`, { actions }, requestId ? { headers: { 'Idempotency-Key': requestId } } : undefined)
}

/** AI 出题草稿（确认制第一步：草稿不入库；LLM 生成约需 1~2 分钟） */
export const generateOperationQuestions = (
  structureType: 'linked_list' | 'tree_traversal',
  count: number,
): Promise<{ drafts: OperationDraft[]; skipped: number; invalid_reasons: string[] }> => {
  return request.post('/operation/questions/generate', { structure_type: structureType, count }, { timeout: 200000 })
}

/** 草稿确认入库（确认制第二步：服务端再过校验器，防直灌坏题） */
export const ingestOperationQuestions = (
  drafts: OperationDraft[],
): Promise<{ inserted: number; ids: number[]; skipped: number }> => {
  return request.post('/operation/questions/ingest', { drafts })
}
