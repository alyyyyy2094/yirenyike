import type { RuntimeToolResult } from '../runtimeChat'
import { answerBlocks, type Block } from '../answerBlocks'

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
