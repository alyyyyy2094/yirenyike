import type { RuntimeToolResult } from '../runtimeChat'
import { answerBlocks, type Block } from '../answerBlocks'

export interface KnowledgeVisual {
  kind: 'knowledge'
  query: string
  node_id?: string
  graph_name?: string
  node_name?: string
}

export interface GeneratedSubStep {
  detail: string
  state?: string[]
}

export interface GeneratedStep {
  title: string
  detail: string
  state?: string[]
  branch?: string
  substeps?: GeneratedSubStep[]
}

export interface GeneratedScene {
  kind: 'generated'
  artifact_id: string
  title: string
  presentation?: 'steps' | 'canvas'
  steps?: GeneratedStep[]
  html?: string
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
  presentation?: 'steps' | 'canvas'
  steps?: unknown
}

export interface LessonBlock extends Block {
  generated?: GeneratedScene
  query?: string
  nodeId?: string
  graphName?: string
  nodeName?: string
  controlsOnly?: boolean
  visualId?: string
}

export const LEGACY_VISUAL_TOOLS = new Set([
  'simulate_example', 'example_comparison', 'demonstrate_method', 'demonstrate_process', 'licensed_example',
])

const LEGACY_VISUAL_KINDS = new Set(['partition', 'traversal', 'path', 'quicksort', 'steps'])

const MAX_GENERATED_HTML_BYTES = 24576
const GENERATED_DOC_TAG = /<!doctype\b|<\/?(?:html|head|body)\b/i
const PLACEHOLDER_TITLES = new Set(['开始', '读取输入', '执行核心计算', '输出结果', '结束', '处理'])

function htmlByteLength(html: string) {
  if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(html).length
  return new Blob([html]).size
}

function recordValue(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined
}

function cleanState(value: unknown): string[] | undefined {
  if (value === undefined) return undefined
  if (!Array.isArray(value) || value.length > 4) return undefined
  const out: string[] = []
  for (const item of value) {
    if (typeof item !== 'string' || !item.trim() || item.trim().length > 60) return undefined
    out.push(item.trim())
  }
  return out.length ? out : undefined
}

export function normalizeGeneratedSteps(value: unknown): GeneratedStep[] | undefined {
  if (!Array.isArray(value) || !value.length || value.length > 24) return undefined
  const result: GeneratedStep[] = []
  for (const raw of value) {
    const item = recordValue(raw)
    if (!item) return undefined
    const title = typeof item.title === 'string' ? item.title.trim() : ''
    if (!title || title.length > 40) return undefined
    const detail = typeof item.detail === 'string' ? item.detail.trim() : ''
    if (detail.length > 160) return undefined
    const branch = typeof item.branch === 'string' ? item.branch.trim() : ''
    if (branch.length > 40) return undefined
    const state = cleanState(item.state)
    const rawSubs = item.substeps
    if (rawSubs !== undefined && (!Array.isArray(rawSubs) || rawSubs.length > 4)) return undefined
    const substeps: GeneratedSubStep[] = []
    for (const subRaw of (rawSubs ?? [])) {
      const sub = recordValue(subRaw)
      if (!sub) return undefined
      const subDetail = typeof sub.detail === 'string' ? sub.detail.trim() : ''
      if (!subDetail || subDetail.length > 100) return undefined
      const subState = cleanState(sub.state)
      if (sub.state !== undefined && !subState) return undefined
      substeps.push({ detail: subDetail, ...(subState ? { state: subState } : {}) })
    }
    if (!detail && !substeps.length) return undefined
    if (state === undefined && item.state !== undefined && !(Array.isArray(item.state) && item.state.length === 0)) return undefined
    result.push({
      title,
      detail,
      ...(state ? { state } : {}),
      ...(branch ? { branch } : {}),
      ...(substeps.length ? { substeps } : {}),
    })
  }
  if (result.every(step => PLACEHOLDER_TITLES.has(step.title))) return undefined
  return result
}

function buildGeneratedVisual(v: GeneratedVisualRef, tools: RuntimeToolResult[],
  used: Set<string>): LessonBlock[] | undefined {
  const tool = tools.find(item => item.id === v.artifact_id && item.type === 'generated_visual')
  if (!tool || used.has(tool.id) || !tool.raw || typeof tool.raw !== 'object') return undefined
  const raw = tool.raw as Record<string, unknown>
  if (raw.schema_version !== 'generated-visual.v1') return undefined
  const title = raw.title
  if (typeof title !== 'string' || !title.trim() || title.length > 80) return undefined
  const presentation = raw.presentation === 'steps' || (raw.presentation === undefined && Array.isArray(raw.steps) && raw.steps.length)
    ? 'steps' : 'canvas'
  if (presentation === 'steps') {
    const steps = normalizeGeneratedSteps(raw.steps)
    if (!steps) return undefined
    const height = typeof raw.height === 'number' && Number.isFinite(raw.height) ? raw.height : 360
    used.add(tool.id)
    return [{
      key: 'generated-' + tool.id,
      generated: {
        kind: 'generated',
        artifact_id: tool.id,
        title,
        presentation: 'steps',
        steps,
        height,
        defaultOpen: raw.default_open === true,
        illustrative: raw.illustrative === true,
        anchor_quote: typeof raw.anchor_quote === 'string' ? raw.anchor_quote : undefined,
      },
      tools: [],
    }]
  }
  const html = raw.html
  const height = raw.height
  if (typeof html !== 'string' || !html.trim() || htmlByteLength(html) > MAX_GENERATED_HTML_BYTES
    || GENERATED_DOC_TAG.test(html)) return undefined
  if (typeof height !== 'number' || !Number.isInteger(height) || height < 180 || height > 640) return undefined
  used.add(tool.id)
  return [{
    key: 'generated-' + tool.id,
    generated: {
      kind: 'generated',
      artifact_id: tool.id,
      title,
      presentation: 'canvas',
      html,
      height,
      defaultOpen: raw.default_open === true,
      illustrative: raw.illustrative === true,
      anchor_quote: typeof raw.anchor_quote === 'string' ? raw.anchor_quote : undefined,
    },
    tools: [],
  }]
}

function buildVisual(v: Record<string, unknown>, tools: RuntimeToolResult[],
  used: Set<string>): LessonBlock[] | undefined {
  const kind = String(v.kind || '')
  if (kind === 'generated') {
    return buildGeneratedVisual(v as unknown as GeneratedVisualRef, tools, used)
  }
  if (kind === 'knowledge') {
    if (typeof v.query !== 'string' || v.query.length > 40) return undefined
    if (v.node_id !== undefined && (typeof v.node_id !== 'string' || !v.node_id || v.node_id.length > 64)) return undefined
    if (v.graph_name !== undefined && (typeof v.graph_name !== 'string' || !v.graph_name || v.graph_name.length > 120)) return undefined
    return [{
      key: 'course-map', query: v.query, tools: [],
      ...(v.node_id && v.graph_name ? { nodeId: v.node_id, graphName: v.graph_name } : {}),
      ...(typeof v.node_name === 'string' ? { nodeName: v.node_name.slice(0, 120) } : {}),
    }]
  }
  if (LEGACY_VISUAL_KINDS.has(kind)) return []
  return undefined
}

// 服务端给出码点位置，任何无法呈现的引用都回到原版正文和工具展示。
export function layout(text: string, tools: RuntimeToolResult[] = [], hints?: unknown): LessonBlock[] {
  const legacy = () => answerBlocks(text, tools)
  if (!hints || typeof hints !== 'object') return legacy()
  if ('text_only' in hints && hints.text_only === true) {
    return [{ key: 'plain', text, tools: tools.filter(t => !t.process && !LEGACY_VISUAL_TOOLS.has(t.type)) }]
  }
  if (!('lesson' in hints) || !hints.lesson) return legacy()
  try {
    const view = hints.lesson as {
      version: number
      after?: number
      length: number
      visuals: Array<Record<string, unknown>>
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
          if (built.length && built[0].generated) visualKeys[block.id] = built[0].key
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
