import request from '@/utils/request'
import type { LearningTreeDiagram } from './learningRuns'

export type Algorithm = 'huffman' | 'bfs' | 'circular_queue' | 'tree_inorder' | 'tree_traversal'
  | 'stack' | 'quick_partition' | 'binary_search' | 'shortest_path'
  | 'dfs' | 'prim' | 'topological' | 'critical_path'
export type ExampleInput = { algorithm: 'huffman'; weights: number[] }
  | { algorithm: 'bfs'; edges: [string, string][]; start: string; comparison?: 'late_marking'; challenge?: 'next_vertex' | 'queue_state' | 'discovery' }
  | { algorithm: 'circular_queue'; capacity: number; operations: (number | null)[] }
export interface PublicReference {
  title: string; original_title: string; url: string; guide: string; publisher: string; language: string
}
export interface ReferenceResult { sources: PublicReference[]; clarification?: string }
export interface ExampleGraph { vertices: string[]; edges: [string, string][] }
export interface ExampleStep {
  text: string; queue?: string[]; diagram?: LearningTreeDiagram; codes?: Record<string, string>
  order?: string[]; active?: string
  front?: number; rear?: number; count?: number; slots?: (number | null)[]
}
export interface ExampleResult {
  description: string; graph?: ExampleGraph; steps?: ExampleStep[]; question?: string
  feedback?: { correct: boolean; expected: string }
}

let sequence = 0
let initialized: Promise<string> | undefined
const transport = { Accept: 'application/json, text/event-stream' }
const path = '/learning/mcp'
type Envelope<T> = { id: number; result?: T; error?: { message: string } }

async function rpc<T>(method: string, params: object, version?: string): Promise<T> {
  const id = ++sequence
  const response = await request.post<Envelope<T>>(path, { jsonrpc: '2.0', id, method, params }, {
    timeout: 6000, headers: version ? { ...transport, 'MCP-Protocol-Version': version } : transport,
  })
  if (response?.id !== id || response.result === undefined) {
    throw new Error(response?.error?.message ?? '暂时没有收到学习工具的结果。')
  }
  return response.result
}

function connect() {
  return initialized ??= (async () => {
    const { protocolVersion } = await rpc<{ protocolVersion: string }>('initialize', {
      protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 'learning-workbench', version: '0.1.0' },
    })
    await request.post(path, { jsonrpc: '2.0', method: 'notifications/initialized' }, {
      timeout: 6000, headers: { ...transport, 'MCP-Protocol-Version': protocolVersion },
    })
    return protocolVersion
  })().catch((error: unknown) => { initialized = undefined; throw error })
}

async function call<T>(name: string, args: object) {
  const result = await rpc<{ structuredContent?: T; content?: { text: string }[]; isError?: boolean }>(
    'tools/call', { name, arguments: args }, await connect(),
  )
  if (result.isError || result.structuredContent === undefined) {
    throw new Error(result.content?.[0]?.text ?? '暂时没有收到学习工具的结果。')
  }
  return result.structuredContent
}

export const findReference = (query: string) => call<ReferenceResult>('find_reference', { query })
export const simulateExample = (input: ExampleInput, mode: 'demonstrate' | 'practice', prediction?: string) =>
  call<ExampleResult>('simulate_example', { ...input, mode, prediction })
