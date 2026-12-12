import request from './learningWorkspaceRequest'
import type { ExampleGraph, ExampleStep } from './learningTools'

export interface DrawingTarget {
  vertex: string
  event: 'enqueue' | 'dequeue'
  occurrence: number
}

export interface DrawingResult {
  status: 'ok' | 'clarify' | 'rejected'
  reply: string
  clarification: string
  target?: DrawingTarget | null
  description: string
  graph?: ExampleGraph | null
  steps: ExampleStep[]
  target_index?: number | null
}

export interface ShortestGraph {
  nodes: string[]
  edges: { source: string; target: string; weight: number }[]
  directed: boolean
  start: string
  target: string | null
}

export interface ShortestStep {
  label: string
  selected: string | null
  changed: string[]
  distances: Record<string, number | null>
  predecessors: Record<string, string | null>
  matrix?: Record<string, Record<string, number | null>>
}

export interface ResolveDrawingBody {
  message: string
  run_id?: string
  activity_id?: string
}

export const resolveDrawing = (body: ResolveDrawingBody) =>
  request.post<DrawingResult>('/learning/examples/resolve', body, { timeout: 45000 })
