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

/** 技能树视图章归属色板（M2）：刻意避开掌握度档位色（绿/黄/红/灰），
 *  防止"章色点"被误读成掌握程度；按章名 zh-CN 序循环取色保证确定性。 */
export const SKILL_CHAPTER_COLORS: string[] = [
  '#818CF8', // 靛
  '#38BDF8', // 天蓝
  '#2DD4BF', // 青
  '#F472B6', // 品牌粉近邻
  '#A78BFA', // 紫
  '#FB923C', // 橙
  '#22D3EE', // 亮青
  '#E879F9', // 品红
]

/** 章名 → 稳定章色（按章名排序取索引，新章加入不改变既有章色） */
export function chapterColorOf(chapterNames: string[], chapterName: string): string {
  const sorted = [...chapterNames].sort((a, b) => a.localeCompare(b, 'zh-CN'))
  const idx = sorted.indexOf(chapterName)
  if (idx < 0) return SKILL_CHAPTER_COLORS[0]
  return SKILL_CHAPTER_COLORS[idx % SKILL_CHAPTER_COLORS.length]
}
