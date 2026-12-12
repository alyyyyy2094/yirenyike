import { describe, expect, it } from 'vitest'
import { isAgentArtsDemoEnabled } from '../agentarts'

describe('AgentArts 演示开关', () => {
  it('默认关闭，只接受显式真值', () => {
    expect(isAgentArtsDemoEnabled(undefined)).toBe(false)
    expect(isAgentArtsDemoEnabled('')).toBe(false)
    expect(isAgentArtsDemoEnabled('false')).toBe(false)
    for (const value of ['true', 'TRUE', '1', 'yes', 'on']) {
      expect(isAgentArtsDemoEnabled(value)).toBe(true)
    }
  })
})
