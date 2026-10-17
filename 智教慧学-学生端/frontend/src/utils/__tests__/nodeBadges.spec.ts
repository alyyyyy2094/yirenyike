import { describe, expect, it } from 'vitest'
import { NODE_BADGE_DEFS, buildNodeBadges, hasNodeBadges } from '../nodeBadges'

describe('图谱节点学习状态角标', () => {
  it('无状态或计数为 0 时不产出角标', () => {
    expect(buildNodeBadges({})).toEqual([])
    expect(buildNodeBadges({ stuck_open: 0, mistake_active: 0, review_due: 0 })).toEqual([])
    expect(hasNodeBadges({ stuck_open: 0 })).toBe(false)
  })

  it('仅产出 >0 的角标，顺序固定为 卡点 → 共性 → 到期复习', () => {
    const badges = buildNodeBadges({ review_due: 2, stuck_open: 3, mistake_active: 1 })
    expect(badges.map((b) => b.key)).toEqual(['stuck', 'mistake', 'due'])
    expect(badges.map((b) => b.count)).toEqual([3, 1, 2])
    expect(badges.map((b) => b.label)).toEqual(['未解决卡点', '活跃错题共性', '到期复习'])
  })

  it('只挂个别状态时只产出对应角标', () => {
    expect(buildNodeBadges({ mistake_active: 4 }).map((b) => b.key)).toEqual(['mistake'])
    expect(hasNodeBadges({ review_due: 1 })).toBe(true)
  })

  it('计数向下取整，负数与非法值视为无', () => {
    const badges = buildNodeBadges({ stuck_open: 2.9, mistake_active: -1, review_due: Number.NaN })
    expect(badges).toEqual([expect.objectContaining({ key: 'stuck', count: 2 })])
  })

  it('定义表本身颜色与图标齐备（图例与角标共用）', () => {
    for (const def of NODE_BADGE_DEFS) {
      expect(def.color).toMatch(/^#[0-9A-Fa-f]{6}$/)
      expect(def.icon.length).toBeGreaterThan(10)
      expect(def.label.length).toBeGreaterThan(0)
    }
    // 颜色必须互不相同，且避开掌握度档位色（绿/黄/红/灰）
    expect(new Set(NODE_BADGE_DEFS.map((d) => d.color)).size).toBe(NODE_BADGE_DEFS.length)
    for (const band of ['#10B981', '#F59E0B', '#EF4444', '#94A3B8']) {
      expect(NODE_BADGE_DEFS.some((d) => d.color.toUpperCase() === band)).toBe(false)
    }
  })
})
