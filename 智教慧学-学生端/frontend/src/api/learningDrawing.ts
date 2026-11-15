import request from '@/utils/request'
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

export interface ResolveDrawingBody {
  message: string
  run_id?: string
  activity_id?: string
}

export const resolveDrawing = (body: ResolveDrawingBody) =>
  request.post<DrawingResult>('/learning/examples/resolve', body, { timeout: 45000 })
