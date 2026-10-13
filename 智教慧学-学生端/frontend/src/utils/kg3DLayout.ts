import type { GraphData, GraphNode } from '@/api/knowledge'
import { parseHierarchy } from './kgHierarchy'
import { chapterOrderOf } from './skillTree'

/** 三维章节星群：节点身份/边不改，位置只用于本地展示。 */
export const UNIVERSE_COLORS = ['#8aa9d6', '#b2a0ce', '#ceb38e', '#8ebdb0', '#ce9dad', '#a4a7cf', '#a1b98c', '#bea1c6', '#c7bd91', '#86b6be', '#bc9b86', '#91a1b8']

export function buildKnowledgeUniverse(data: GraphData, source: GraphData = data) {
  const h = parseHierarchy(source)
  const roots = h.topLevelChapters
  const anchors = [...(roots.length === 1 ? h.chapterChildren.get(roots[0].id) || roots : roots)]
    .sort((a, b) => chapterOrderOf(a.name) - chapterOrderOf(b.name) || a.name.localeCompare(b.name, 'zh-CN'))
  const owner = new Map<string, number>()
  anchors.forEach((anchor, group) => {
    const stack = [anchor.id], visited = new Set<string>()
    while (stack.length) {
      const id = stack.pop()!
      if (visited.has(id)) continue
      visited.add(id)
      if (!owner.has(id)) owner.set(id, group)
      for (const n of h.chapterChildren.get(id) || []) stack.push(n.id)
      for (const n of h.chapterKnowledgePoints.get(id) || []) if (!owner.has(n.id)) owner.set(n.id, group)
    }
  })
  const groups = new Map<number, GraphNode[]>()
  for (const node of source.nodes) {
    const group = owner.get(node.id) ?? anchors.length
    const bucket = groups.get(group) || []
    bucket.push(node)
    groups.set(group, bucket)
  }
  const visible = new Set(data.nodes.map(n => n.id))
  const displayNodes = new Map(data.nodes.map(n => [n.id, n]))
  const nodes = [...groups].flatMap(([group, bucket]) => {
    const angle = group * 2.399963
    const latitude = 1 - 2 * (group + 0.5) / Math.max(1, groups.size)
    const radial = Math.sqrt(Math.max(0, 1 - latitude * latitude))
    const center = { x: 255 * radial * Math.cos(angle), y: 180 * latitude, z: 255 * radial * Math.sin(angle) }
    // 主章锚点放在星群中心，不依赖API返回顺序；其它点围绕中心留出主球空间。
    const anchorId = anchors[group]?.id
    const ordered = [...bucket].sort((a, b) => Number(b.id === anchorId) - Number(a.id === anchorId) || a.id.localeCompare(b.id))
    return ordered.map((raw, index) => {
      const phi = index * 2.399963
      const vertical = 1 - 2 * (index + 0.5) / bucket.length
      const spread = Math.sqrt(Math.max(0, 1 - vertical * vertical))
      const radius = raw.id === anchorId ? 0 : 36 + 48 * Math.cbrt((index + 1) / bucket.length)
      const x = center.x + radius * spread * Math.cos(phi)
      const y = center.y + radius * vertical
      const z = center.z + radius * spread * Math.sin(phi)
      return { id: raw.id, raw: displayNodes.get(raw.id) || raw, group, x, y, z, fx: x, fy: y, fz: z }
    })
  }).filter(n => visible.has(n.id))
  const ids = new Set(nodes.map(n => n.id))
  const links = data.edges.filter(e => ids.has(e.source) && ids.has(e.target)).map(e => ({ ...e }))
  return { nodes, links }
}

export function universeChapters(data: GraphData) {
  const h = parseHierarchy(data)
  const roots = h.topLevelChapters
  const anchors = [...(roots.length === 1 ? h.chapterChildren.get(roots[0].id) || roots : roots)]
    .sort((a, b) => chapterOrderOf(a.name) - chapterOrderOf(b.name) || a.name.localeCompare(b.name, 'zh-CN'))
  return [...anchors.map((node, group) => ({ group, id: node.id, name: node.name, color: UNIVERSE_COLORS[group % UNIVERSE_COLORS.length] })),
    { group: anchors.length, id: null, name: '课程根与未归属', color: UNIVERSE_COLORS[anchors.length % UNIVERSE_COLORS.length] }]
}
