import { describe, it, expect } from 'vitest'
import {
  bumpStreak,
  isStreakMilestone,
  crossedMasteryLine,
  pickFreshlyDone,
  MASTERED_LINE,
  STREAK_STEP,
} from '../shaderMilestones'

describe('连对计数', () => {
  it('答对 +1，答错清零', () => {
    expect(bumpStreak(0, true)).toBe(1)
    expect(bumpStreak(4, true)).toBe(5)
    expect(bumpStreak(4, false)).toBe(0)
  })

  it('里程碑每满 5 触发一次', () => {
    expect(STREAK_STEP).toBe(5)
    expect(isStreakMilestone(4)).toBe(false)
    expect(isStreakMilestone(5)).toBe(true)
    expect(isStreakMilestone(6)).toBe(false)
    expect(isStreakMilestone(10)).toBe(true)
    expect(isStreakMilestone(0)).toBe(false)
  })
})

describe('掌握度跨越已掌握线', () => {
  it('档位线与图谱染色绿档同线 0.7', () => {
    expect(MASTERED_LINE).toBe(0.7)
  })

  it('只有向上跨越才触发', () => {
    expect(crossedMasteryLine(0.65, 0.75)).toBe(true)
    expect(crossedMasteryLine(0.69, 0.7)).toBe(true)
    // 已在线上继续涨不算"突破"
    expect(crossedMasteryLine(0.75, 0.8)).toBe(false)
    // 向下跌破更不算
    expect(crossedMasteryLine(0.75, 0.6)).toBe(false)
    // 0.69 vs 0.70 边界：严格小于 before / 大于等于 after
    expect(crossedMasteryLine(0.7, 0.9)).toBe(false)
  })

  it('缺对照不触发（before/after 为 null：无记录或查询失败）', () => {
    expect(crossedMasteryLine(null, 0.9)).toBe(false)
    expect(crossedMasteryLine(0.5, null)).toBe(false)
    expect(crossedMasteryLine(null, null)).toBe(false)
  })
})

describe('计划新核销对比', () => {
  const items = [
    { id: 1, status: 'done' },
    { id: 2, status: 'done' },
    { id: 3, status: 'pending' },
    { id: 4, status: 'done' },
  ]

  it('首次见到计划（prevDoneIds=null）只初始化不触发——换新计划不闪一片', () => {
    expect(pickFreshlyDone(null, items)).toEqual([])
  })

  it('只返回新变为 done 的 id', () => {
    expect(pickFreshlyDone([1, 2], items)).toEqual([4])
    expect(pickFreshlyDone([1, 2, 4], items)).toEqual([])
  })

  it('一次最多闪 2 个，防核销瞬间闪一片', () => {
    expect(pickFreshlyDone([], items)).toEqual([1, 2])
  })
})
