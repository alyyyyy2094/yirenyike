import { describe, expect, it } from 'vitest'
import {
  primaryNavigation,
  secondaryNavigation,
  secondaryNavigationGroups,
  studentNavigation,
} from '../studentNavigation'

describe('学生端导航', () => {
  it('二级导航按组展开，且不向学生暴露运行时实验', () => {
    const flat = secondaryNavigationGroups.flatMap(group => group.items)
    expect(flat).toEqual(secondaryNavigation)
    expect(secondaryNavigation.some(item => item.path === '/student/runtime')).toBe(false)
    expect(studentNavigation.some(item => item.path === '/student/runtime')).toBe(false)
  })

  it('一级导航保持 6 项，二级导航均可在更多工具中找到', () => {
    expect(primaryNavigation).toHaveLength(6)
    for (const item of secondaryNavigation) {
      expect(studentNavigation).toContainEqual(item)
    }
  })
})
