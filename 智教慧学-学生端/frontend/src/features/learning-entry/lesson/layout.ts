import type { RuntimeToolResult } from '../runtimeChat'
import { answerBlocks, type Block } from '../answerBlocks'

export interface CodeRef {
  template: string
  version: string
  label: string
  lines: string[]
}

export interface PartitionFrame {
  id: string
  slots: (number | null)[]
  label: string
  note: string
  lo: number
  hi: number
  line: number | null
  pivot_position?: number
}
export interface Partition {
  kind: 'partition'
  artifact_id: string
  values: number[]
  pivot: number
  scheme?: 'pit' | 'swap' | 'lomuto'
  frames: PartitionFrame[]
  code?: CodeRef
}
export interface TraversalFrame {
  id: string
  queue: string[]
  path: string[]
  active_bfs: string
  active_dfs: string
  label: string
  line_bfs: number | null
  line_dfs: number | null
}
export interface Traversal {
  kind: 'traversal'
  also?: string[]
  artifact_id: string
  nodes: string[]
  edges: [string, string][]
  bfs: string[]
  dfs: string[]
  frames: TraversalFrame[]
  codes?: { bfs?: CodeRef; dfs?: CodeRef }
}
export interface PathFrame {
  id: string
  selected: string | null
  distances: Record<string, number | null>
  predecessors: Record<string, string | null>
  changed: string[]
  label: string
  line: number | null
}
export interface PathEdge { source: string; target: string; weight: number }
export interface PathTie { via: string | null; route: string[]; distance: number; primary?: boolean }
export interface PathScene {
  kind: 'path'
  artifact_id: string
  method: string
  directed: boolean
  nodes: string[]
  edges: PathEdge[]
  start: string
  target: string | null
  routes: Record<string, string[]>
  distance: number | null
  distances: Record<string, number | null>
  ties: Record<string, PathTie[]>
  frames: PathFrame[]
  code?: CodeRef
}
export interface QuickSortFrame {
  id: string
  slots: (number | null)[]
  array: number[]
  lo: number
  hi: number
  label: string
  note: string
  pivot?: number
  pivot_position?: number
  sorting: [number, number][]
  done: number[]
  phase: string
  line: number | null
}
export interface QuickSort {
  kind: 'quicksort'
  artifact_id: string
  values: number[]
  frames: QuickSortFrame[]
  code?: CodeRef
}
export interface StepsFrame {
  id: string
  label: string
  note: string
  line?: number | null
}
export interface Steps {
  kind: 'steps'
  artifact_id: string
  algorithm: string
  frames: StepsFrame[]
  parameters?: Record<string, unknown>
  values?: unknown[]
  code?: CodeRef
}
export type Diagram = Partition | Traversal | PathScene | QuickSort | Steps
const STEP_ALGORITHMS = [
  'binary_search', 'stack', 'queue', 'circular_queue', 'linked_list', 'sequential_list',
  'complexity_growth', 'tree_inorder', 'tree_traversal', 'tree_iterative', 'avl_rotate',
  'heap_sort', 'selection_sort', 'shell_sort', 'binary_insert', 'bubble_sort', 'insertion_sort',
  'merge_sort_full', 'radix_sort_full',
  'shortest_path', 'prim', 'kruskal', 'bst', 'topological', 'critical_path', 'bfs_shortest',
  'kmp_next', 'hash_trace', 'huffman', 'huffman_decode',
  'doubly_linked', 'btree_insert', 'bplus_insert', 'bracket_match', 'expression_eval',
  'number_base_in', 'number_base_out', 'sparse_triple', 'sparse_cross', 'generalized_list',
  'union_find', 'multiway_merge', 'two_way_merge', 'replacement_selection', 'loser_tree',
  'forest_traversal',
  'bplus_order', 'btree_order', 'hash_chain', 'hash_double', 'hash_quadratic', 'hash_rehash',
  'huffman_optimality', 'inorder_iterative', 'postorder_iterative', 'preorder_iterative',
  'threaded_inorder', 'traversal_space', 'binary_number',
]
export interface KnowledgeVisual {
  kind: 'knowledge'
  query: string
  node_id?: string
  graph_name?: string
  node_name?: string
}
export interface GeneratedScene {
  kind: 'generated'
  artifact_id: string
  title: string
  html: string
  height: number
  defaultOpen: boolean
  illustrative: boolean
  anchor_quote?: string
}
export interface GeneratedVisualRef {
  kind: 'generated'
  artifact_id: string
  title?: string
  height?: number
  default_open?: boolean
  anchor_quote?: string
  illustrative?: boolean
}
export interface LessonBlock extends Block {
  diagram?: Diagram
  generated?: GeneratedScene
  query?: string
  nodeId?: string
  graphName?: string
  nodeName?: string
  controlsOnly?: boolean
  visualId?: string
}
export interface VisualFocus {
  artifact_id: string
  frame_id?: string
  entity_ids?: string[]
}
export interface EditField {
  key: string
  label: string
  value: string
  options?: string[]
  hint?: string
}

function validCode(code?: CodeRef) {
  return !code || (typeof code.template === 'string' && typeof code.version === 'string'
    && Array.isArray(code.lines) && code.lines.length > 0 && code.lines.length <= 40
    && code.lines.every(line => typeof line === 'string' && line.length <= 160))
}

function valid(v: Diagram, tool: RuntimeToolResult) {
  if (!tool.raw || !['simulate_example', 'example_comparison', 'demonstrate_method'].includes(tool.type)
    || !Array.isArray(v.frames) || !v.frames.length || v.frames.length > 120) return false
  const ids = new Set(v.frames.map(frame => frame.id))
  if (ids.size !== v.frames.length || [...ids].some(id => typeof id !== 'string' || !id)) return false
  if (v.kind === 'partition') {
    const size = v.values.length
    const index = (n: unknown) => Number.isInteger(n) && (n as number) >= 0 && (n as number) < size
    const scheme = v.scheme ?? 'pit'
    const codeOk = validCode(v.code)
    return codeOk && ['pit', 'swap', 'lomuto'].includes(scheme) && tool.algorithm === 'quick_partition'
      && size >= 2 && size <= 12 && v.values.every(Number.isInteger) && index(v.pivot)
      && v.frames.every((f, i) => index(f.lo) && index(f.hi) && f.lo <= f.hi
        && typeof f.note === 'string' && typeof f.label === 'string'
        && (f.line === null || Number.isInteger(f.line))
        && f.slots.length === size && new Set(f.slots).size === size
        && f.slots.every(n => n === null || index(n))
        && (i === v.frames.length - 1
          ? !f.slots.includes(null) && f.slots.includes(v.pivot)
          : scheme === 'pit'
            ? f.slots.includes(null) && !f.slots.includes(v.pivot)
            : !f.slots.includes(null)))
  }
  if (v.kind === 'traversal') {
    const vertex = (id: string) => typeof id === 'string' && v.nodes.includes(id)
    return ['bfs', 'dfs'].includes(tool.algorithm || '')
      && v.nodes.length <= 6 && new Set(v.nodes).size === v.nodes.length && v.nodes.every(vertex)
      && v.edges.every(([a, b]) => vertex(a) && vertex(b))
      && [v.bfs, v.dfs].every(order => order.length === v.frames.length && order.every(vertex))
      && v.frames.every(f => f.path.every(vertex) && f.queue.every(vertex)
        && vertex(f.active_bfs) && vertex(f.active_dfs))
  }
  if (v.kind === 'path') {
    const vertex = (id: unknown) => typeof id === 'string' && v.nodes.includes(id)
    return tool.algorithm === 'shortest_path' && v.method === 'dijkstra'
      && v.nodes.length >= 2 && v.nodes.length <= 12 && new Set(v.nodes).size === v.nodes.length
      && v.nodes.every(vertex) && v.edges.every(e => vertex(e.source) && vertex(e.target)
        && Number.isInteger(e.weight) && e.weight >= 1 && e.weight <= 99)
      && v.frames.every(f => (f.selected === null || vertex(f.selected))
        && v.nodes.every(n => f.distances[n] === undefined || f.distances[n] === null
          || (typeof f.distances[n] === 'number' && f.distances[n]! >= 0))
        && v.nodes.every(n => f.predecessors[n] === undefined || f.predecessors[n] === null
          || vertex(f.predecessors[n])))
      && validCode(v.code)
  }
  if (v.kind === 'quicksort') {
    const size = v.values.length
    return size >= 2 && size <= 12 && v.values.every(Number.isInteger)
      && v.frames.every(f => f.array.length === size && f.slots.length === size
        && f.slots.every(n => n === null || (Number.isInteger(n) && n >= 0 && n < size))
        && f.array.every(Number.isInteger) && f.done.every(n => Number.isInteger(n) && n >= 0 && n < size)
        && f.sorting.every(([lo, hi]) => lo >= 0 && hi >= lo && hi < size)
        && f.lo >= 0 && f.hi < size && f.lo <= f.hi)
      && validCode(v.code)
  }
  if (v.kind === 'steps') {
    const demoMethod = typeof tool.raw === 'object' && tool.raw
      ? (tool.raw as Record<string, unknown>).method : undefined
    return STEP_ALGORITHMS.includes(v.algorithm)
      && (tool.algorithm === v.algorithm || demoMethod === v.algorithm)
      && validCode(v.code)
      && v.frames.every(f => typeof f.label === 'string' && typeof f.note === 'string'
        && (f.line === undefined || f.line === null || Number.isInteger(f.line)))
  }
  return false
}

const MAX_GENERATED_HTML_BYTES = 24576
const GENERATED_DOC_TAG = /<!doctype\b|<\/?(?:html|head|body)\b/i

function htmlByteLength(html: string) {
  if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(html).length
  return new Blob([html]).size
}

function buildGeneratedVisual(v: GeneratedVisualRef, tools: RuntimeToolResult[],
  used: Set<string>): LessonBlock[] | undefined {
  const tool = tools.find(item => item.id === v.artifact_id && item.type === 'generated_visual')
  if (!tool || used.has(tool.id) || !tool.raw || typeof tool.raw !== 'object') return undefined
  const raw = tool.raw as Record<string, unknown>
  if (raw.schema_version !== 'generated-visual.v1') return undefined
  const html = raw.html
  const title = raw.title
  const height = raw.height
  if (typeof html !== 'string' || !html.trim() || htmlByteLength(html) > MAX_GENERATED_HTML_BYTES
    || GENERATED_DOC_TAG.test(html)) return undefined
  if (typeof title !== 'string' || !title.trim() || title.length > 80) return undefined
  if (typeof height !== 'number' || !Number.isInteger(height) || height < 180 || height > 640) return undefined
  used.add(tool.id)
  return [{
    key: 'generated-' + tool.id,
    generated: {
      kind: 'generated',
      artifact_id: tool.id,
      title,
      html,
      height,
      defaultOpen: raw.default_open === true,
      illustrative: raw.illustrative === true,
      anchor_quote: typeof raw.anchor_quote === 'string' ? raw.anchor_quote : undefined,
    },
    tools: [],
  }]
}

function buildVisual(v: Diagram | KnowledgeVisual | GeneratedVisualRef, tools: RuntimeToolResult[],
  used: Set<string>): LessonBlock[] | undefined {
  if (v.kind === 'generated') {
    return buildGeneratedVisual(v, tools, used)
  }
  if (v.kind === 'knowledge') {
    if (typeof v.query !== 'string' || v.query.length > 40) return undefined
    if (v.node_id !== undefined && (typeof v.node_id !== 'string' || !v.node_id || v.node_id.length > 64)) return undefined
    if (v.graph_name !== undefined && (typeof v.graph_name !== 'string' || !v.graph_name || v.graph_name.length > 120)) return undefined
    return [{
      key: 'course-map', query: v.query, tools: [],
      ...(v.node_id && v.graph_name ? { nodeId: v.node_id, graphName: v.graph_name } : {}),
      ...(v.node_name ? { nodeName: v.node_name.slice(0, 120) } : {}),
    }]
  }
  const tool = tools.find(t => t.id === v.artifact_id)
  if (!tool || used.has(tool.id) || !valid(v, tool)) return undefined
  used.add(tool.id)
  const blocks: LessonBlock[] = [{ key: 'diagram-' + tool.id, diagram: v, tools: [tool] }]
  if (v.kind === 'traversal') {
    for (const id of v.also ?? []) {
      const other = tools.find(t => t.id === id)
      if (!other || used.has(id) || !valid(v, other)) return undefined
      used.add(id)
      blocks.push({ key: 'actions-' + id, controlsOnly: true, tools: [other] })
    }
  }
  return blocks
}

// 服务端给出码点位置，任何损坏的引用都回到原版正文和工具展示。
export function layout(text: string, tools: RuntimeToolResult[] = [], hints?: unknown): LessonBlock[] {
  const legacy = () => answerBlocks(text, tools)
  if (!hints || typeof hints !== 'object') return legacy()
  if ('text_only' in hints && hints.text_only === true) {
    return [{ key: 'plain', text, tools: tools.filter(t => !t.process && !['simulate_example', 'demonstrate_method'].includes(t.type)) }]
  }
  if (!('lesson' in hints) || !hints.lesson) return legacy()
  try {
    const view = hints.lesson as {
      version: number
      after?: number
      length: number
      visuals: (Diagram | KnowledgeVisual | GeneratedVisualRef)[]
      blocks?: { id: string; kind: 'text'; start: number; end: number }[]
        | { id: string; kind: 'visual'; visual: number }[]
      links?: { block_id: string; visual_id: string; frame_id: string; entities: string[] }[]
    }
    const chars = Array.from(text)
    if (view.length !== chars.length || !Array.isArray(view.visuals) || !view.visuals.length) return legacy()
    const used = new Set<string>()
    const blocks: LessonBlock[] = []
    if (view.version === 2 && Array.isArray(view.blocks)) {
      let cursor = 0
      const visualKeys: Record<string, string> = {}
      for (const block of view.blocks) {
        if (block.kind === 'text') {
          if (!Number.isInteger(block.start) || !Number.isInteger(block.end)
            || block.start !== cursor || block.end <= block.start || block.end > chars.length) return legacy()
          blocks.push({ key: block.id, text: chars.slice(block.start, block.end).join(''), tools: [] })
          cursor = block.end
        } else {
          const visual = view.visuals[block.visual]
          if (!visual) return legacy()
          const built = buildVisual(visual, tools, used)
          if (!built) return legacy()
          if (built.length && built[0].diagram) visualKeys[block.id] = built[0].key
          blocks.push(...built)
        }
      }
      if (cursor !== chars.length) return legacy()
      for (const link of view.links ?? []) {
        const key = visualKeys[link.visual_id]
        const textBlock = blocks.find(block => block.key === link.block_id && block.text !== undefined)
        if (key && textBlock) textBlock.visualId = key
      }
    } else {
      if (view.version !== 1 || !Number.isInteger(view.after)
        || view.after! <= 0 || view.after! > chars.length) return legacy()
      blocks.push({ key: 'intro', text: chars.slice(0, view.after).join(''), tools: [] })
      for (const visual of view.visuals) {
        const built = buildVisual(visual, tools, used)
        if (!built) return legacy()
        blocks.push(...built)
      }
      blocks.push({ key: 'rest', text: chars.slice(view.after).join(''), tools: tools.filter(t => !used.has(t.id)) })
      return blocks
    }
    blocks.push({ key: 'rest', text: '', tools: tools.filter(t => !used.has(t.id)) })
    return blocks
  } catch {
    return legacy()
  }
}
