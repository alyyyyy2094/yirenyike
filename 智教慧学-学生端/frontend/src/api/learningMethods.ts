import request from '@/utils/request'

export interface MethodSummary {
  method: string
  section_code: string
  label: string
  diagram: string
  limitations: string
}

export interface MethodNode { id: string; label: string }
export interface MethodEdge { from: string; to: string; label: string }
export interface MethodDiagram {
  kind: string
  root?: string
  nodes?: MethodNode[]
  edges?: MethodEdge[]
  headers?: string[]
  rows?: (string | number)[][]
  events?: { label: string; value: string | number }[]
}

export interface MethodDetail {
  method: string
  section_code: string
  label: string
  capability_id: string
  rule_id: string | null
  diagram_type: string
  limitations: string
  boundary_cases: string[]
  description: string
  summary: string
  steps: Record<string, unknown>[]
  diagram: MethodDiagram
}

export function listMethods() {
  return request.get<{ methods: MethodSummary[] }>('/learning/methods')
}

export function getMethod(method: string) {
  return request.get<MethodDetail>(`/learning/methods/${encodeURIComponent(method)}`)
}
