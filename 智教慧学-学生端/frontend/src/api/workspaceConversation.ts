import request from '@/utils/request'
import type { GoalSession } from './learningRuns'
import type { CoachingTurn } from './learningCoaching'
import type { DiscussionTurn } from './learningDiscussion'
import type { DrawingResult } from './learningDrawing'
import type { AssistantTurn } from './learningAssistant'
import type { PublicReference } from './learningTools'

export interface ProblemAnswer {
  algorithm: 'hash_probe' | 'circular_queue' | 'kmp_next' | 'shortest_path'
  status: 'answered' | 'hint' | 'clarify' | 'unsupported'
  reply: string
  missing?: string
  parts?: string[]
  graph?: ShortestGraph
  trace?: ShortestStep[]
}

export interface ShortestGraph {
  nodes: string[]; edges: { source: string; target: string; weight: number }[]
  directed: boolean; start: string; target: string | null
}
export interface ShortestStep {
  label: string; selected: string | null; changed: string[]
  distances: Record<string, number | null>; predecessors: Record<string, string | null>
  matrix?: Record<string, Record<string, number | null>>
}

/** 旧学习副驾留下的历史检查点；新请求不再写入，只保留展示与只读恢复。 */
export interface LegacyCheckpointResult {
  status: 'clarify' | 'answered' | 'proposed' | 'unavailable' | 'unsupported'
  reply: string
  sources: PublicReference[]
}

export type WorkspaceArtifact = {
  id: string; run_id: string | null; message: string; created_at: string
} & ({ type: 'checkpoint'; result: LegacyCheckpointResult } | { type: 'drawing'; result: DrawingResult }
  | { type: 'problem_answer'; result: ProblemAnswer } | { type: 'assistant'; result: AssistantTurn })

export interface WorkspaceFocus {
  run_id: string | null
  attempt_id: string | null
  goal_session_id: string | null
}

interface WorkspaceHistory {
  discussion: DiscussionTurn[]
  coaching: CoachingTurn[]
  artifacts: WorkspaceArtifact[]
  focus: WorkspaceFocus | null
  restricted: boolean
}

type WorkspaceReply =
  | { kind: 'unhandled' }
  | { kind: 'goal'; goal_session: GoalSession }
  | { kind: 'coaching'; turn: CoachingTurn }
  | { kind: 'discussion'; turn: DiscussionTurn }
  | { kind: 'discussion'; reply: string }
  | { kind: 'artifact'; artifact: WorkspaceArtifact }

const endpoint = '/learning/workspace/conversation'
export const readWorkspace = (courseId: number, runId?: string) =>
  request.get<WorkspaceHistory>(endpoint, { params: { course_id: courseId, run_id: runId } })

export const askWorkspace = (body: {
  course_id: number; request_id: string; message: string; run_id?: string;
  attempt_id?: string; activity_id?: string; preview_id?: string; coaching_preview_id?: string
  assistant?: { section_uid: string; previous_probe?: string }
}) => request.post<WorkspaceReply>(endpoint, body, { timeout: body.assistant ? 115000 : 35000 })

export const linkWorkspaceAssistant = (turnId: string) =>
  request.post<WorkspaceArtifact>(endpoint + '/assistant', { turn_id: turnId })

export const transitionWorkspace = (courseId: number, turnId: string) =>
  request.post<{ kind: 'resume'; run_id: string } | { kind: 'goal'; goal_session: GoalSession }>(
    endpoint + '/transition', { course_id: courseId, turn_id: turnId }, { timeout: 35000 },
  )
