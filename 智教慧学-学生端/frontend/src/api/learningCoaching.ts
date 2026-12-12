import request from './learningWorkspaceRequest'

export interface TraversalPreview {
  question: string
  options: { value: string; text: string }[]
}

export type CheckpointMethod = 'circular_queue' | 'kmp_next' | 'hash_probe' | 'quick_partition'

export interface CoachingTurn {
  id: string
  attempt_id: string
  message: string
  created_at: string
  reply: string
  focus: 'receipt' | 'preview'
  evidence: {
    resource_id: string
    version: string
    question: string
    selected: string[]
    position: number | null
    method: 'bfs' | 'inorder' | CheckpointMethod
    checkpoint?: string
    observation?: string
  }
  repair?: { label: string; correct: boolean | null }
  preview?: TraversalPreview
  proposal?: 'retry_practice'
}

export const readCoaching = (runId: string) =>
  request.get<{ turns: CoachingTurn[] }>(`/learning/runs/${encodeURIComponent(runId)}/workspace-coaching`)

export const askCoaching = (attemptId: string, message: string, requestId: string) =>
  request.post<CoachingTurn>(`/learning/attempts/${encodeURIComponent(attemptId)}/workspace-coaching`, {
    message, request_id: requestId,
  })
