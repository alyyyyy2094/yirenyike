/**
 * utils/datetime 单测 — 锁"无时区标记按 UTC 解释"的核心语义。
 * 断言全部基于 getTime / 回退形态，不依赖测试机时区。
 */
import { describe, expect, it } from 'vitest'
import { formatUtcDate, formatUtcDateTime, parseUtcIso } from '../datetime'

describe('parseUtcIso', () => {
  it('无时区标记的 ISO 串按 UTC 解释（追加 Z）', () => {
    // 若按本地时区解析，getTime 会随测试机时区漂移；按 UTC 则恒等于该 UTC 时间戳
    expect(parseUtcIso('2026-10-10T08:29:00')?.getTime()).toBe(Date.UTC(2026, 9, 10, 8, 29, 0))
    expect(parseUtcIso('2026-10-10 08:29:00')?.getTime()).toBe(Date.UTC(2026, 9, 10, 8, 29, 0))
  })

  it('带时区标记的原样解析', () => {
    expect(parseUtcIso('2026-10-10T16:29:00Z')?.getTime()).toBe(Date.UTC(2026, 9, 10, 16, 29, 0))
    expect(parseUtcIso('2026-10-10T16:29:00+00:00')?.getTime()).toBe(Date.UTC(2026, 9, 10, 16, 29, 0))
    // 非 UTC 偏移也按标记本身解释（不追加 Z）
    expect(parseUtcIso('2026-10-10T00:00:00+08:00')?.getTime()).toBe(Date.UTC(2026, 9, 9, 16, 0, 0))
  })

  it('空值与无效串返回 null', () => {
    expect(parseUtcIso(null)).toBeNull()
    expect(parseUtcIso(undefined)).toBeNull()
    expect(parseUtcIso('')).toBeNull()
    expect(parseUtcIso('not-a-date')).toBeNull()
  })
})

describe('formatUtcDateTime / formatUtcDate', () => {
  it('输出与"显式 UTC 解析后的本地格式化"逐字段一致（幂等恒等）', () => {
    const d = parseUtcIso('2026-10-10T16:29:00')!
    const expected = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
    expect(formatUtcDateTime('2026-10-10T16:29:00')).toBe(expected)
  })

  it('有无 Z 标记的同刻串格式化结果相同（Z 追加语义贯通到展示）', () => {
    expect(formatUtcDateTime('2026-10-10T00:30:00')).toBe(formatUtcDateTime('2026-10-10T00:30:00Z'))
    expect(formatUtcDate('2026-10-10T00:30:00')).toBe(formatUtcDate('2026-10-10T00:30:00Z'))
  })

  it('无效值：datetime 返回空串、date 回退原串前 10 位', () => {
    expect(formatUtcDateTime('garbage')).toBe('')
    expect(formatUtcDateTime(null)).toBe('')
    expect(formatUtcDate('garbage')).toBe('garbage'.slice(0, 10))
    expect(formatUtcDate(null)).toBe('')
  })
})
