/**
 * 学习时长纯函数测试（node 环境，无 jsdom）。
 * 口径锁定：<5s 噪声丢弃 / 30min 封顶 / ended_at 按封顶后时长推导。
 */
import { describe, expect, it } from 'vitest'
import { SEGMENT_CAP_SECONDS, buildTimeLog } from '../studyTime'

const START = Date.UTC(2026, 9, 11, 2, 0, 0) // 2026-10-11T02:00:00Z

describe('buildTimeLog', () => {
  it('正常时段构造载荷（ISO UTC）', () => {
    const log = buildTimeLog('practice', START, START + 90_000)
    expect(log).not.toBeNull()
    expect(log!.duration_seconds).toBe(90)
    expect(log!.scene).toBe('practice')
    expect(log!.started_at).toBe('2026-10-11T02:00:00.000Z')
    expect(log!.ended_at).toBe('2026-10-11T02:01:30.000Z')
  })

  it('不足 5 秒的噪声段丢弃', () => {
    expect(buildTimeLog('review', START, START + 4_000)).toBeNull()
    expect(buildTimeLog('review', START, START + 5_000)!.duration_seconds).toBe(5)
  })

  it('30 分钟封顶：超长段截断且 ended_at 随封顶推导', () => {
    const log = buildTimeLog('knowledge', START, START + 3 * 3600_000)
    expect(log!.duration_seconds).toBe(SEGMENT_CAP_SECONDS)
    expect(log!.ended_at).toBe('2026-10-11T02:30:00.000Z')
  })

  it('非法时段（倒挂/零长）丢弃', () => {
    expect(buildTimeLog('practice', START, START)).toBeNull()
    expect(buildTimeLog('practice', START + 1000, START)).toBeNull()
  })
})
