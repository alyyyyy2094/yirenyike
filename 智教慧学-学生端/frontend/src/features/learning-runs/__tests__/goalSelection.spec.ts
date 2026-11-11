import { describe, expect, it } from 'vitest'
import { MAX_GOAL_SELECTIONS, allGoalOptionsSelected, selectAllGoalOptions, toggleGoalSelection } from '../goalSelection'

describe('goalSelection', () => {
  it('默认最多选择三项', () => {
    expect(MAX_GOAL_SELECTIONS).toBe(3)
  })

  it('可以勾选和取消同一项', () => {
    expect(toggleGoalSelection([], 'a')).toEqual(['a'])
    expect(toggleGoalSelection(['a', 'b'], 'a')).toEqual(['b'])
  })

  it('超过上限时保持原选择，不静默丢弃', () => {
    expect(toggleGoalSelection(['a', 'b', 'c'], 'd')).toEqual(['a', 'b', 'c'])
  })

  it('全选按候选顺序截取前三项', () => {
    expect(selectAllGoalOptions(['wpl', 'code', 'third', 'fourth'])).toEqual(['wpl', 'code', 'third'])
    expect(selectAllGoalOptions(['wpl', 'code'])).toEqual(['wpl', 'code'])
  })

  it('判断全选时只看前三个候选', () => {
    expect(allGoalOptionsSelected(['a', 'b', 'c', 'd'], ['a', 'b', 'c'])).toBe(true)
    expect(allGoalOptionsSelected(['a', 'b', 'c', 'd'], ['a', 'b'])).toBe(false)
    expect(allGoalOptionsSelected([], [])).toBe(false)
  })
})
