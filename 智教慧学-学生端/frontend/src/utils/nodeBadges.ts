/**
 * 图谱节点「学习状态角标」纯函数（2026-10-17）。
 *
 * 与掌握度染色并列的个人状态层：把挂在知识点上的卡点 / 错题共性 / 到期复习
 * 计数转成可渲染的角标模型。只做展示映射，不产生任何账本、不影响判分。
 *
 * 数据来自 `GET /api/kg/graph/data?with_states=true`（后端按节点名合入三个计数，
 * 仅 >0 才挂字段）。颜色刻意避开掌握度档位色（绿/黄/红/灰）与依赖边蓝。
 */
import type { GraphNode } from '@/api/knowledge'

export type NodeBadgeKey = 'stuck' | 'mistake' | 'due'

export interface NodeBadge {
  key: NodeBadgeKey
  /** 完整说明（tooltip 用，如"未解决卡点"） */
  label: string
  /** 图例短名（如"卡点"） */
  short: string
  count: number
  color: string
  /** 24×24 viewBox 的描边图标 path d */
  icon: string
}

interface BadgeDef {
  key: NodeBadgeKey
  field: 'stuck_open' | 'mistake_active' | 'review_due'
  label: string
  short: string
  color: string
  icon: string
}

/** 角标定义顺序即展示顺序（卡点 → 共性 → 到期复习） */
export const NODE_BADGE_DEFS: readonly BadgeDef[] = [
  {
    key: 'stuck',
    field: 'stuck_open',
    label: '未解决卡点',
    short: '卡点',
    color: '#F472B6',
    icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z',
  },
  {
    key: 'mistake',
    field: 'mistake_active',
    label: '活跃错题共性',
    short: '共性',
    color: '#A78BFA',
    icon: 'M12 2 2 7l10 5 10-5-10-5zM2 12l10 5 10-5M2 17l10 5 10-5',
  },
  {
    key: 'due',
    field: 'review_due',
    label: '到期复习',
    short: '到期复习',
    color: '#22D3EE',
    icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6',
  },
]

type StateFields = Pick<GraphNode, 'stuck_open' | 'mistake_active' | 'review_due'>

/** 把节点上的状态计数转成角标列表（仅 count>0 才产出，顺序固定） */
export function buildNodeBadges(node: StateFields): NodeBadge[] {
  const badges: NodeBadge[] = []
  for (const def of NODE_BADGE_DEFS) {
    const raw = node[def.field]
    const count = typeof raw === 'number' && raw > 0 ? Math.floor(raw) : 0
    if (count > 0) {
      badges.push({ key: def.key, label: def.label, short: def.short, count, color: def.color, icon: def.icon })
    }
  }
  return badges
}

/** 该节点是否有任一学习状态角标 */
export function hasNodeBadges(node: StateFields): boolean {
  return NODE_BADGE_DEFS.some((def) => {
    const raw = node[def.field]
    return typeof raw === 'number' && raw > 0
  })
}
