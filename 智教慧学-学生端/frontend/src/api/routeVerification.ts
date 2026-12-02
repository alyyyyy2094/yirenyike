import request from '@/utils/request'
import type { StudyPlanRead } from '@/api/studyPlan'

export type RouteVerificationStatus =
  | 'open' | 'passed' | 'failed' | 'assisted' | 'exited' | 'stale'

export interface RouteVerificationOption {
  id: string
  label: string
}

export interface RouteVerificationQuestion {
  verification_id: string
  plan_id: number
  plan_version: number
  step_id: number
  section_uid: string
  section_name: string
  method: string | null
  method_label: string
  basis: string
  scope: string
  prompt: string
  options: RouteVerificationOption[]
  allow_free_text: boolean
  hint_available: boolean
  expires_at: string | null
  completion_standard: string
  note: string
}

export interface RouteVerificationHint {
  verification_id: string
  hint: string
  hinted: boolean
}

export interface RouteVerificationResult {
  verification_id: string
  status: RouteVerificationStatus
  correct: boolean | null
  independent: boolean
  message: string
  basis: string
  completion_standard: string
  meets_original_standard: boolean
  verified_forms: string[]
  remaining_forms: number
  evidence_ref: string
  explanation: string
  adjustment: StudyPlanRead | null
}

export const routeVerificationApi = {
  issue: (planId: number, body: { request_id: string; step_id: number }) =>
    request.post<RouteVerificationQuestion>(
      `/learning/study-plans/${planId}/verification`, body, { timeout: 30000 }),
  hint: (planId: number, verificationId: string, body: { request_id: string }) =>
    request.post<RouteVerificationHint>(
      `/learning/study-plans/${planId}/verification/${encodeURIComponent(verificationId)}/hint`,
      body, { timeout: 30000 }),
  submit: (
    planId: number,
    verificationId: string,
    body: { request_id: string; answer?: string; used_hint?: boolean; exited?: boolean },
  ) => request.post<RouteVerificationResult>(
    `/learning/study-plans/${planId}/verification/${encodeURIComponent(verificationId)}/submit`,
    body, { timeout: 30000 }),
}
