import { describe, expect, it, vi } from 'vitest'
import { isAgentArtsDemoEnabled } from '@/api/agentarts'
import { STUDENT_AGENTARTS_CHAT } from '@/router/paths'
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

  it('默认关闭时不注册 AgentArts 竞赛版入口', () => {
    expect(isAgentArtsDemoEnabled()).toBe(false)
    expect(studentNavigation.some(item => item.path === STUDENT_AGENTARTS_CHAT)).toBe(false)
  })

  it('显式打开开关后才出现 AgentArts 竞赛版入口', async () => {
    vi.stubEnv('VITE_AGENTARTS_DEMO_ENABLED', 'true')
    vi.resetModules()
    try {
      const navigation = await import('../studentNavigation')
      expect(navigation.studentNavigation).toContainEqual({
        path: STUDENT_AGENTARTS_CHAT,
        label: 'AgentArts 竞赛版',
        icon: 'runtime',
      })
    } finally {
      vi.unstubAllEnvs()
      vi.resetModules()
    }
  })
})
