import { describe, expect, it } from 'vitest'
import { ReplayGuard } from '../sourceLifecycle'

describe('入口异步复看守卫', () => {
  it('快速切换后只有最后一次请求可以写回', () => {
    const guard = new ReplayGuard()
    const first = guard.begin()
    const second = guard.begin()
    expect(guard.isCurrent(first)).toBe(false)
    expect(guard.isCurrent(second)).toBe(true)
    expect(guard.isCurrent(guard.begin())).toBe(true)
    expect(guard.isCurrent(second)).toBe(false)
  })

  it('删除、收起或切号会作废尚未返回的旧请求', () => {
    const guard = new ReplayGuard()
    const pending = guard.begin()
    guard.invalidate()
    expect(guard.isCurrent(pending)).toBe(false)

    const after = guard.begin()
    guard.invalidate()
    expect(guard.isCurrent(after)).toBe(false)
    expect(guard.isCurrent(guard.begin())).toBe(true)
  })

  it('旧响应晚到不能顶替新请求', () => {
    const guard = new ReplayGuard()
    const slow = guard.begin()
    const fast = guard.begin()
    // fast 先返回，slow 随后返回：slow 必须被丢弃。
    expect(guard.isCurrent(fast)).toBe(true)
    expect(guard.isCurrent(slow)).toBe(false)
  })
})
