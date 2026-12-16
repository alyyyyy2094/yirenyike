import { marked } from 'marked'
import type { RuntimeToolResult } from './runtimeChat'

export interface Block {
  key: string
  text?: string
  tools: RuntimeToolResult[]
  step?: number
}

const aliases: Record<string, string[]> = {
  bfs: ['广度优先', '宽度优先'], dfs: ['深度优先'], shortest_path: ['最短路径', 'dijkstra'],
  topological: ['拓扑排序'], critical_path: ['关键路径'], tree_traversal: ['二叉树遍历'],
  tree_inorder: ['中序遍历'], huffman: ['哈夫曼'], circular_queue: ['循环队列'],
  queue: ['队列'], stack: ['栈'], quick_partition: ['快排', '快速排序'],
  merge_sort_full: ['归并排序'], binary_search: ['折半查找', '二分查找'],
  linked_list: ['链表'], kmp_next: ['kmp'],
}

function locate(tool: RuntimeToolResult, paragraphs: string[]) {
  const algorithm = String(tool.algorithm || tool.raw?.method || '').toLowerCase()
  const names = [algorithm, tool.title, tool.process?.title, ...(aliases[algorithm] || [])]
    .map(name => name?.toLowerCase()).filter(Boolean)
  const recursive = algorithm === 'merge_sort_full' && tool.raw?.presentation !== 'table'
    && Array.isArray(tool.raw?.process_steps)
  const frames = tool.process?.steps ?? tool.trace ?? (recursive ? tool.raw?.process_steps : tool.raw?.steps)
  const steps: unknown[] = Array.isArray(frames) ? frames : []
  let best = { score: 0, at: paragraphs.length, step: 0 }
  paragraphs.forEach((text, at) => {
    const named = names.some(name => name && text.includes(name))
    const matched = steps.findIndex(frame => {
      const row = frame as Record<string, unknown> | null
      const label = String(row?.title || row?.text || '').trim().toLowerCase()
      return label.length >= 2 && !/^第\s*\d+\s*步$/.test(label) && text.includes(label)
    })
    const ordinal = text.match(/第\s*(\d+|[一二三四五六七八九十])\s*步/)?.[1]
    const index = ordinal ? (Number(ordinal) || ' 一二三四五六七八九十'.indexOf(ordinal)) - 1 : -1
    const numbered = named && index >= 0 && index < steps.length
    const score = (named ? 2 : 0) + (matched >= 0 ? 4 : numbered ? 3 : 0)
    if (score > best.score) best = { score, at, step: matched >= 0 ? matched : numbered ? index : 0 }
  })
  return best
}

export function answerBlocks(text: string, tools: RuntimeToolResult[] = []): Block[] {
  const visuals = tools.filter(t => t.process || (t.raw && ['simulate_example', 'demonstrate_method'].includes(t.type)))
  const fallback = [{ key: 'answer', text, tools }]
  if (!text || !visuals.length) return fallback
  // 只在完整 Markdown 块后插入，跨段引用和公式保持整篇渲染。
  const tokens = marked.lexer(text)
  if (Object.keys(tokens.links).length || text.includes('$$')) return fallback
  let heading = ''
  const paragraphs = tokens.map(token => {
    if (token.type === 'heading') heading = token.text
    if (token.type !== 'paragraph' && token.type !== 'list') return ''
    const paragraph = (heading + '\n' + token.raw).toLowerCase()
    heading = ''
    return paragraph
  })
  const placements = visuals.map(tool => ({ tool, ...locate(tool, paragraphs) }))
    .filter(p => p.score).sort((a, b) => a.at - b.at)
  if (!placements.length) return fallback
  const blocks: Block[] = []
  let start = 0
  function appendText(end: number) {
    const part = tokens.slice(start, end).map(t => t.raw).join('').trim()
    if (part) blocks.push({ key: 'text-' + start, text: part, tools: [] })
    start = end
  }
  for (const { tool, at, step } of placements) {
    appendText(at + 1)
    blocks.push({ key: 'visual-' + tool.id, tools: [tool], step })
  }
  appendText(tokens.length)
  blocks.push({ key: 'remaining', tools: tools.filter(t => !placements.some(p => p.tool === t)) })
  return blocks
}
