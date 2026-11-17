import request from '@/utils/request'
import type { PublicReference } from './learningTools'

export type CopilotProposal =
  | { kind: 'resume'; run_id: string; goal: string }
  | { kind: 'confirm_goal'; goal: string }

export interface CopilotResult {
  status: 'clarify' | 'answered' | 'proposed' | 'unavailable' | 'unsupported'
  reply: string
  sources: PublicReference[]
  proposal: CopilotProposal | null
}

export const askCopilot = (body: {
  message: string; history: string[]; course_id: number; run_id?: string; attempt_id?: string
}) => request.post<CopilotResult>('/learning/workspace/copilot', body, { timeout: 35000 })
