/**
 * EP-1 有效计时纯函数测试：空闲暂停/切标签暂停恢复/单题封顶/总停留与有效时间分离。
 */
import { describe, expect, it } from 'vitest'
import {
  EFFECTIVE_CAP_SECONDS, IDLE_PAUSE_SECONDS, EffectiveTimeAccumulator,
  buildQuestionTimeLog, buildTimeLog,
} from '../studyTime'

const T0 = Date.UTC(2026, 11, 18, 2, 0, 0)

describe('EffectiveTimeAccumulator', () => {
  it('持续操作时累计有效时间', () => {
    const acc = new EffectiveTimeAccumulator()
    acc.resume(T0)
    for (let i = 1; i <= 5; i++) acc.activity(T0 + i * 10_000)
    expect(acc.snapshot(T0 + 50_000).effectiveMs).toBe(50_000)
  })

  it('60 秒无操作暂停；新操作开启新有效段', () => {
    const acc = new EffectiveTimeAccumulator()
    acc.resume(T0)
    acc.activity(T0 + 20_000) // 20s 处有动作
    // 到 20+60=80s 后空闲暂停；300s 时有效仍停在 80s
    expect(acc.snapshot(T0 + 300_000).effectiveMs).toBe(80_000)
    expect(acc.snapshot(T0 + 300_000).capped).toBe(false)
    acc.activity(T0 + 300_000)
    // 新动作开启 300s 起的段落；310s 时为 80+10=90s
    expect(acc.snapshot(T0 + 310_000).effectiveMs).toBe(90_000)
  })

  it('切标签 pause 后隐藏时间不计，回来 resume 继续', () => {
    const acc = new EffectiveTimeAccumulator()
    acc.resume(T0)
    acc.activity(T0 + 10_000)
    acc.pause(T0 + 30_000) // 隐藏前有效 30s
    expect(acc.snapshot(T0 + 200_000).effectiveMs).toBe(30_000)
    acc.resume(T0 + 200_000)
    expect(acc.snapshot(T0 + 215_000).effectiveMs).toBe(45_000)
  })

  it('单题有效时间 600 秒封顶并标记 capped', () => {
    const acc = new EffectiveTimeAccumulator({ idlePauseMs: IDLE_PAUSE_SECONDS * 1000 })
    acc.resume(T0)
    for (let i = 1; i <= 12; i++) acc.activity(T0 + i * 55_000) // 不超过空闲阈值
    const snap = acc.snapshot(T0 + 12 * 55_000)
    expect(snap.effectiveMs).toBe(EFFECTIVE_CAP_SECONDS * 1000)
    expect(snap.capped).toBe(true)
  })

  it('reset 清空当前题累计', () => {
    const acc = new EffectiveTimeAccumulator()
    acc.resume(T0)
    acc.activity(T0 + 20_000)
    expect(acc.snapshot(T0 + 20_000).effectiveMs).toBe(20_000)
    acc.reset(T0 + 100_000)
    expect(acc.snapshot(T0 + 110_000).effectiveMs).toBe(10_000)
  })
})

describe('buildQuestionTimeLog', () => {
  it('总停留与有效时间分开：duration_seconds 保留总可见，effective_seconds 另记', () => {
    const log = buildQuestionTimeLog('practice', 101, T0, T0 + 120_000, 50_000)
    expect(log).not.toBeNull()
    expect(log!.duration_seconds).toBe(120)
    expect(log!.effective_seconds).toBe(50)
    expect(log!.effective_capped).toBe(false)
    expect(log!.question_id).toBe(101)
  })

  it('超 600 秒有效时间封顶并标 capped', () => {
    const log = buildQuestionTimeLog('practice', 102, T0, T0 + 900_000, 900_000)
    expect(log!.effective_seconds).toBe(600)
    expect(log!.effective_capped).toBe(true)
  })

  it('显式 capped 标记与无效 question id 处理', () => {
    const log = buildQuestionTimeLog('review', 103, T0, T0 + 60_000, 10_000, { capped: true })
    expect(log!.effective_capped).toBe(true)
    expect(buildQuestionTimeLog('practice', 0, T0, T0 + 60_000, 10_000)).toBeNull()
  })

  it('旧版 buildTimeLog 保持原字段与口径（兼容旧请求）', () => {
    const log = buildTimeLog('knowledge', T0, T0 + 90_000)
    expect(log).not.toBeNull()
    expect(log!.duration_seconds).toBe(90)
    expect('effective_seconds' in log!).toBe(false)
    expect('question_id' in log!).toBe(false)
    expect(buildTimeLog('practice', T0, T0 + 3_000)).toBeNull()
  })
})
