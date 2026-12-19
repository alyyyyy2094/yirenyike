import request from '@/utils/request'

export interface LearningWriteReceipt {
  request_id: string
  kind: 'practice' | 'operation' | 'review_grade' | 'visual_review' | 'assistant' | 'assistant_probe'
  status: 'synced' | 'pending' | 'blocked'
  effects: Record<string, 'success' | 'pending' | 'blocked' | 'not_applicable'>
  reason?: 'source_changed' | null
}

interface SavedResult<T> {
  result: T
  receipt: LearningWriteReceipt
}

const receiptPath = (id: string) => `/learning/receipts/${encodeURIComponent(id)}`
export const readLearningReceipt = <T>(id: string) => request.get<SavedResult<T>>(receiptPath(id))
export const recoverLearningReceipt = <T>(id: string) => request.post<SavedResult<T>>(`${receiptPath(id)}/recover`, {})

export interface MasteryEvidence {
  course_id: number
  kg_id: number
  node_uid: string
  node_name: string
  mastery: { mastery: number; mastery_status: string; answered_count: number; correct_count: number; confidence: string } | null
  answered_question_coverage: number
  independent_passes: number
  review_count: number
  last_evidence_at: string | null
  verification_scopes: string[]
  limit_per_source: number
  pending_receipts: Pick<LearningWriteReceipt, 'request_id' | 'effects'>[]
  exercises: { record_id: number; question_id: number; correct: boolean | null; score: number | null;
    difficulty: number | null; assisted: boolean | null; first_recorded_at: string }[]
  task_attempts: { attempt_id: string; run_id: string; mode: string; status: string; correct: boolean | null;
    score: number | null; assisted: boolean; submitted_at: string; effects: LearningWriteReceipt['effects'] }[]
  operation_attempts: { record_id: number; question_id: number; correct: boolean; retried: boolean; created_at: string }[]
}

export const readMasteryEvidence = (courseId: number, nodeUid: string, limit = 20) =>
  request.get<MasteryEvidence>('/learning/mastery/evidence', { params: { course_id: courseId, node_uid: nodeUid, limit } })
