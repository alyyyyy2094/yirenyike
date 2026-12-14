import type { RuntimeToolResult } from '../runtimeChat'
import { answerBlocks, type Block } from '../answerBlocks'

export interface Partition {
  kind: 'partition'
  artifact_id: string
  values: number[]
  pivot: number
  frames: { slots:(number|null)[]; label:string; note:string; lo:number; hi:number }[]
}
export interface Traversal {
  kind: 'traversal'
  also?: string[]
  artifact_id: string
  nodes: string[]
  edges: [string,string][]
  bfs: string[]
  dfs: string[]
  frames: { queue:string[]; path:string[] }[]
}
export type Diagram = Partition | Traversal
export interface LessonBlock extends Block {
  diagram?: Diagram
  query?: string
  controlsOnly?: boolean
}

function valid(v:Diagram, tool:RuntimeToolResult) {
  if (!tool.raw || tool.type !== 'simulate_example' || !Array.isArray(v.frames)
    || !v.frames.length || v.frames.length > 120) return false
  if (v.kind === 'partition') {
    const size = v.values.length
    const index = (n:number) => Number.isInteger(n) && n >= 0 && n < size
    return tool.algorithm === 'quick_partition' && size >= 2 && size <= 12
      && v.values.every(Number.isInteger) && index(v.pivot)
      && v.frames.every((f,i) => index(f.lo) && index(f.hi) && f.lo <= f.hi
        && typeof f.note === 'string' && typeof f.label === 'string'
        && f.slots.length === size && new Set(f.slots).size === size
        && f.slots.every(n => n === null || index(n))
        && (i === v.frames.length-1 ? !f.slots.includes(null) : f.slots.includes(null) && !f.slots.includes(v.pivot)))
  }
  if (v.kind !== 'traversal' || !['bfs','dfs'].includes(tool.algorithm || '')) return false
  const vertex = (id:string) => typeof id === 'string' && v.nodes.includes(id)
  return v.nodes.length <= 6 && new Set(v.nodes).size === v.nodes.length && v.nodes.every(vertex)
    && v.edges.every(([a,b]) => vertex(a) && vertex(b))
    && [v.bfs,v.dfs].every(order => order.length === v.frames.length && order.every(vertex))
    && v.frames.every(f => f.path.every(vertex) && f.queue.every(vertex))
}

// 服务端给出码点位置，任何损坏的引用都回到原版正文和工具展示。
export function layout(text:string, tools:RuntimeToolResult[] = [], hints?:unknown):LessonBlock[] {
  const legacy = () => answerBlocks(text,tools)
  if (!hints || typeof hints !== 'object') return legacy()
  if ('text_only' in hints && hints.text_only === true) {
    return [{key:'plain',text,tools:tools.filter(t=> !t.process && !['simulate_example','demonstrate_method'].includes(t.type))}]
  }
  if (!('lesson' in hints) || !hints.lesson) return legacy()
  try {
    const view = hints.lesson as { version:number; after:number; length:number; visuals:(Diagram | {kind:'knowledge';query:string})[] }
    const chars = Array.from(text)
    if (view.version !== 1 || view.length !== chars.length || !Number.isInteger(view.after)
      || view.after <= 0 || view.after > chars.length || !Array.isArray(view.visuals) || !view.visuals.length) return legacy()
    const blocks:LessonBlock[] = [{key:'intro',text:chars.slice(0,view.after).join(''),tools:[]}]
    const used = new Set<string>()
    for (const visual of view.visuals) {
      if (visual.kind === 'knowledge') {
        if (typeof visual.query !== 'string' || visual.query.length > 40) return legacy()
        blocks.push({key:'course-map',query:visual.query,tools:[]})
        continue
      }
      const tool = tools.find(t=>t.id===visual.artifact_id)
      if (!tool || used.has(tool.id) || !valid(visual,tool)) return legacy()
      used.add(tool.id)
      blocks.push({key:'diagram-'+tool.id,diagram:visual,tools:[tool]})
      if (visual.kind==='traversal') {
        for (const id of visual.also ?? []) {
          const other = tools.find(t=>t.id===id)
          if (!other || used.has(id) || !valid(visual,other)) return legacy()
          used.add(id)
          blocks.push({key:'actions-'+id,controlsOnly:true,tools:[other]})
        }
      }
    }
    blocks.push({key:'rest',text:chars.slice(view.after).join(''),tools:tools.filter(t=>!used.has(t.id))})
    return blocks
  } catch {
    return legacy()
  }
}
