/** Knowledge graph node type → color mapping */
export const TYPE_COLORS: Record<string, string> = {
  Concept: '#7C3AED',
  Algorithm: '#F59E0B',
  DataStructure: '#10B981',
  Protocol: '#3B82F6',
  Principle: '#EC4899',
  Term: '#94A3B8',
  Technology: '#06B6D4',
  Model: '#F97316',
}

export const HIT_NODE_COLOR = '#FF8C00'

/** 关系方向色（前置/后继/双向）——KnowledgeCard 与 SubgraphChart 共用，改动两处同步生效 */
export const RELATION_COLORS: Record<string, string> = {
  upstream: '#7C3AED',   // 紫色 — 前置知识
  downstream: '#10B981', // 绿色 — 后继知识
  both: '#06B6D4',       // 青色 — 双向关联
}
