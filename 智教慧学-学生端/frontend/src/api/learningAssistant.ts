import request from '@/utils/request'

export interface AssistantAction {
  id: string; kind: 'task' | 'resume' | 'probe'; label: string
  question?: { question: string; description?: string; graph?: { vertices: string[]; edges: string[][] } }
}
export interface AssistantTurn {
  course_id: number; section_uid: string; section_name: string
  id: string; status: 'running' | 'completed' | 'failed' | 'interrupted'; message: string
  trace: { tool: string; arguments: Record<string, unknown> }[]
  actions: AssistantAction[]; selected_action_id: string | null; model_requests: number; tool_calls: number
  close_reason?: 'model' | 'model_budget' | 'time_budget' | 'summary_unavailable'
  gaps?: string[]
  probes?: AssistantProbe[]
}
export interface AssistantProbe {
  id: string; action_id: string; counted: false; question: string
  feedback: { correct: boolean; expected: string }
}
export interface AssistantAsk {
  request_id: string; course_id: number; section_uid: string; question: string; previous_probe?: string
}
const path = (id: string) => `/learning/assistant/turns/${encodeURIComponent(id)}`
export const assistantApi = {
  ask: (body: AssistantAsk) => request.post<AssistantTurn>('/learning/assistant/turns', body, { timeout: 115000 }),
  read: (id: string) => request.get<AssistantTurn>(path(id)),
  adopt: (id: string, actionId: string) => request.post<{ route: { path: string; query: Record<string, string> } }>(
    `${path(id)}/adopt`, { action_id: actionId }),
  probe: (id: string, body: { request_id: string; action_id: string; prediction: string }) =>
    request.post<{ id: string; counted: false; question: string; feedback: { correct: boolean; expected: string } }>(`${path(id)}/probe`, body),
}
