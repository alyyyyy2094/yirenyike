import { describe, expect, it } from 'vitest'
import {
  agentArtsErrorMessage,
  isAgentArtsDemoEnabled,
  newAgentArtsSessionId,
} from '../agentarts'

describe('AgentArts 演示开关与会话', () => {
  it('默认关闭，只接受显式真值', () => {
    expect(isAgentArtsDemoEnabled(undefined)).toBe(false)
    expect(isAgentArtsDemoEnabled('')).toBe(false)
    expect(isAgentArtsDemoEnabled('false')).toBe(false)
    for (const value of ['true', 'TRUE', '1', 'yes', 'on']) {
      expect(isAgentArtsDemoEnabled(value)).toBe(true)
    }
  })

  it('会话名符合后端白名单且可重复生成', () => {
    const first = newAgentArtsSessionId()
    const second = newAgentArtsSessionId()
    expect(first).toMatch(/^[A-Za-z0-9._:-]{1,48}$/)
    expect(second).toMatch(/^[A-Za-z0-9._:-]{1,48}$/)
    expect(first).not.toBe(second)
  })
})

describe('AgentArts 错误文案', () => {
  it('保留后端可读 detail，并处理未开启入口', () => {
    expect(agentArtsErrorMessage({
      isAxiosError: true,
      response: { status: 503, data: { detail: '运行时暂不可用，请稍后重试。' } },
    })).toBe('运行时暂不可用，请稍后重试。')
    expect(agentArtsErrorMessage({
      isAxiosError: true,
      response: { status: 404, data: {} },
    })).toBe('AgentArts 竞赛演示入口未开启。')
  })
})
