import type { LearningWriteReceipt } from './learningReliability'
import request from '@/utils/request'

// ==================== 卡点本（P1 巩固闭环） ====================

export interface StuckPointItem {
  id: number
  kg_node_name: string | null
  kg_id: number | null
  description: string
  evidence: string | null
  status: 'open' | 'resolved'
  source: 'chat' | 'review' | 'manual' | 'feedback' | 'operation'
  created_at: string
}

export const fetchStuckPoints = (params?: { status?: 'open' | 'resolved'; kg_node_name?: string; item_id?: number }): Promise<StuckPointItem[]> => {
  return request.get('/stuck-points', { params }).then((res: any) => res.items)
}

export const createStuckPoint = (data: { kg_id?: number; kg_node_name?: string; description: string; evidence?: string; source?: 'chat' | 'review' | 'operation' }): Promise<StuckPointItem> => {
  return request.post('/stuck-points', { ...data, confirmed: true,
    kg_node_name: data.kg_id ? data.kg_node_name : undefined })
}

export const updateStuckPoint = (id: number, data: { status?: 'open' | 'resolved'; description?: string }): Promise<StuckPointItem> => {
  return request.put(`/stuck-points/${id}`, data)
}

export const deleteStuckPoint = (id: number): Promise<{ deleted: boolean }> => {
  return request.delete(`/stuck-points/${id}`).then(() => ({ deleted: true }))
}

/** 卡点重做：该知识点下的题目 id 列表（前端带 idList 进练习面板） */
export const redoStuckPoint = (id: number): Promise<{ kg_node_name: string | null; question_ids: number[]; total: number }> => {
  return request.post(`/stuck-points/${id}/redo`)
}

// ==================== 卡点提炼（题目问答 → 候选卡点，确认制） ====================

export interface StuckCandidate {
  description: string
  evidence: string
}

/** 从做题问答会话提炼候选卡点——只出候选不落库，用户在候选卡上点「记入」才走 createStuckPoint */
export const extractStuckCandidates = (data: {
  kg_node_name?: string
  question_context: string
  chat_history: { role: 'user' | 'assistant'; content: string }[]
}): Promise<{ stuck_points: StuckCandidate[] }> => {
  return request.post('/ai/analysis/stuck_extract', data)
}

// ==================== 卡点归并（stuck distill，同点多条归并为一条） ====================

export interface StuckDistillPreview {
  kg_node_name: string
  kg_id: number | null
  card_count: number
  merged_description: string
  merged_evidence: string
  source_ids: number[]
}

/** 同点多条卡点归并预览（ai 建议，确认制不落库）；失败降级空建议 */
export const previewStuckDistill = (): Promise<{ previews: StuckDistillPreview[]; group_count: number }> => {
  return request.post('/stuck-points/distill/preview')
}

/** 执行归并：确认的组旧条目 resolved + 新建归并条目 */
export const confirmStuckDistill = (items: {
  kg_node_name: string
  merged_description: string
  merged_evidence: string
  source_ids: number[]
}[]): Promise<{ groups_merged: number; cards_resolved: number }> => {
  return request.post('/stuck-points/distill/confirm', { items })
}

// ==================== SM-2 复习队列（P1 巩固闭环） ====================

export interface ReviewCardMeta {
  description: string | null
  chapter_path: string | null
  source: string | null
  kind?: 'learning_recall' | 'method_recall'
  title?: string
  verified_at?: string
  preferred_label?: string | null
}

export interface ReviewItem {
  receipt?: LearningWriteReceipt
  id: number
  target_type: 'question' | 'node' | 'card'
  question_id: number | null
  kg_node_name: string | null
  question_stem: string | null
  /** 概念闪卡内容快照（target_type='card' 时有值，生成时点定格） */
  card_meta: ReviewCardMeta | null
  interval_days: number
  reps: number
  ease_factor: number
  due_date: string
  last_result: string | null
  overdue_days: number
}

export const fetchReviewDue = (limit = 100): Promise<{ items: ReviewItem[]; total: number }> => {
  return request.get('/review/due', { params: { limit } })
}

export const fetchReviewForecast = (days = 7): Promise<{ date: string; count: number }[]> => {
  return request.get('/review/forecast', { params: { days } })
}

/** 三档回忆自评：forget=忘了重置明天 / hard=费劲间隔微增 / good=顺利进阶（EF 下限 1.3） */
export const gradeReviewItem = (id: number, rating: 'forget' | 'hard' | 'good', submission?: { requestId: string; expectedDueDate: string }): Promise<ReviewItem> => {
  return request.post(`/review/${id}/grade`, { rating, ...(submission ? { expected_due_date: submission.expectedDueDate } : {}) },
    submission ? { headers: { 'Idempotency-Key': submission.requestId } } : undefined)
}

export interface RecallFocus { requested?: string | null; actual: string; matched: boolean }
export interface RecallQuestion {
  attempt_id: string
  question: string
  options: Record<string, string>
  answer_fields?: string[] | null
  field_input?: 'integer' | null
  focus?: RecallFocus | null
}
export interface RecallReceipt { attempt_id: string; answer: string; correct: boolean; expected: string; explanation: string; due_date: string; focus?: RecallFocus | null; diagnostic_skill?: string | null; course_id?: number | null }
export const enterReviewRecall = (id: number): Promise<RecallQuestion> => request.post(`/review/${id}/recall/enter`)
export const submitReviewRecall = (id: number, attempt_id: string, answer: string): Promise<RecallReceipt> =>
  request.post(`/review/${id}/recall/submit`, { attempt_id, answer })

export const removeReviewItem = (id: number): Promise<{ deleted: boolean }> => {
  return request.delete(`/review/${id}`)
}

export type CardSkipReason =
  | 'not_in_graph'
  | 'exists'
  | 'identity_conflict'
  | 'ambiguous_or_missing_node'

export interface CardSkipItem {
  kg_node_name: string
  reason: CardSkipReason
}

/** 知识点闪卡批量生成（单次上限 10；节点存在性以 ai 图数据为准，模板组卡零 LLM） */
export interface CardGenerateResult {
  created: string[]
  skipped: CardSkipItem[]
  omitted: number
}

export const generateReviewCards = (kgNodeNames: string[], graphName?: string): Promise<CardGenerateResult> => {
  return request.post('/review/cards/generate', {
    kg_node_names: kgNodeNames,
    graph_name: graphName || null,
  })
}

// ==================== 偏好设置（P1 巩固闭环） ====================

export interface Preference {
  exam_date: string | null
  goal: string | null
  explanation_style: 'neutral' | 'example' | 'exam'
  strictness: 'direct' | 'socratic'
  answer_policy: 'full' | 'hints_only'
  examples_first: boolean
  pace: 'slow' | 'normal' | 'fast'
  personalization: boolean
  process_recording_enabled: boolean
}

export const fetchPreferences = (): Promise<Preference> => {
  return request.get('/preferences')
}

export const updatePreferences = (data: Partial<Preference>): Promise<Preference> => {
  return request.put('/preferences', data)
}

export interface ReviewStudy {
  item_id: number; stage: 'recall' | 'check' | 'reference_unavailable'; due_date: string
  prompt: string; reference: null | { text?: string; explanation?: string; source?: unknown; chapter_path?: string }
}
export const readReviewStudy = (id: number, reveal = false): Promise<ReviewStudy> =>
  request.get(`/review/${id}/study`, { params: { reveal } })
