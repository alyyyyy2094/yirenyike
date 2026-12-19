/** EP-1：题目级有效计时 composable 测试：总停留/有效分离、空闲暂停、提交暂停、封顶、关闭偏好不报有效时间。 */
import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.doUnmock('vue')
  vi.resetModules()
})

function setupEnv() {
  vi.resetModules()
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-18T10:00:00Z'))
  const listeners: Record<string, Array<(...args: unknown[]) => void>> = {}
  const doc = {
    hidden: false,
    addEventListener: vi.fn((name: string, fn: (...args: unknown[]) => void) => {
      ;(listeners[name] ||= []).push(fn)
    }),
    removeEventListener: vi.fn(),
  }
  vi.stubGlobal('localStorage', { getItem: () => 'token-A' })
  vi.stubGlobal('document', doc)
  vi.stubGlobal('window', {
    setInterval: globalThis.setInterval,
    clearInterval: globalThis.clearInterval,
  })
  const mounted: Array<() => void> = []
  const unmounted: Array<() => void> = []
  vi.doMock('vue', () => ({
    onMounted: (fn: () => void) => mounted.push(fn),
    onUnmounted: (fn: () => void) => unmounted.push(fn),
  }))
  return { doc, listeners, mounted, unmounted }
}

function sentLogs(fetcher: ReturnType<typeof vi.fn>) {
  return fetcher.mock.calls.flatMap(call => JSON.parse(call[1].body).logs)
}

describe('useStudyTimer question-level effective time', () => {
  it('题目级计时记录总停留与有效时间，pauseQuestion 后不再累计有效时间', async () => {
    const env = setupEnv()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const { useStudyTimer } = await import('@/composables/useStudyTimer')
    const timer = useStudyTimer('practice', { questionId: () => 101 })
    env.mounted[0]()
    vi.setSystemTime(new Date('2026-12-18T10:00:20Z'))
    for (const listener of env.listeners.pointerdown || []) listener()
    vi.setSystemTime(new Date('2026-12-18T10:00:40Z'))
    timer.pauseQuestion()
    timer.flush()
    await Promise.resolve()
    const questionLog = sentLogs(fetcher)[0]
    expect(questionLog).toMatchObject({
      scene: 'practice',
      question_id: 101,
      duration_seconds: 40,
      effective_seconds: 40,
      effective_capped: false,
    })
    // 提交后继续停留只记总停留，不带题目有效时间
    vi.setSystemTime(new Date('2026-12-18T10:01:40Z'))
    env.unmounted[0]()
    await Promise.resolve()
    const allLogs = sentLogs(fetcher)
    const laterLog = allLogs[allLogs.length - 1]!
    expect(laterLog.duration_seconds).toBe(60)
    expect(laterLog.question_id).toBeUndefined()
    expect('effective_seconds' in laterLog).toBe(false)
  })

  it('60 秒无操作暂停有效计时：长时间停留只记总停留与小段有效时间', async () => {
    const env = setupEnv()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const { useStudyTimer } = await import('@/composables/useStudyTimer')
    useStudyTimer('practice', { questionId: () => 102 })
    env.mounted[0]()
    vi.setSystemTime(new Date('2026-12-18T10:05:00Z'))
    env.unmounted[0]()
    await Promise.resolve()
    const log = sentLogs(fetcher)[0]
    expect(log.duration_seconds).toBe(300)
    expect(log.effective_seconds).toBe(60)
    expect(log.question_id).toBe(102)
  })

  it('单题有效时间 600 秒封顶并标 effective_capped', async () => {
    const env = setupEnv()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const { useStudyTimer } = await import('@/composables/useStudyTimer')
    useStudyTimer('practice', { questionId: () => 103 })
    env.mounted[0]()
    for (let i = 1; i <= 13; i += 1) {
      vi.setSystemTime(new Date(Date.UTC(2026, 11, 18, 10, 0, 0) + i * 50_000))
      for (const listener of env.listeners.pointerdown || []) listener()
    }
    env.unmounted[0]()
    await Promise.resolve()
    const log = sentLogs(fetcher)[0]
    expect(log.effective_seconds).toBe(600)
    expect(log.effective_capped).toBe(true)
    expect(log.duration_seconds).toBe(650)
  })

  it('关闭过程记录后不报题目有效时间，仅保留页面总停留', async () => {
    const env = setupEnv()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const recording = await import('@/utils/processRecording')
    recording.setProcessRecordingEnabled(false)
    const { useStudyTimer } = await import('@/composables/useStudyTimer')
    useStudyTimer('practice', { questionId: () => 104 })
    env.mounted[0]()
    vi.setSystemTime(new Date('2026-12-18T10:01:10Z'))
    env.unmounted[0]()
    await Promise.resolve()
    const log = sentLogs(fetcher)[0]
    expect(log.duration_seconds).toBe(70)
    expect(log.question_id).toBeUndefined()
    expect('effective_seconds' in log).toBe(false)
  })

  it('同题重做 reset 重新累计，不继承上一轮封顶', async () => {
    const env = setupEnv()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const { useStudyTimer } = await import('@/composables/useStudyTimer')
    const timer = useStudyTimer('practice', { questionId: () => 105 })
    env.mounted[0]()
    vi.setSystemTime(new Date('2026-12-18T10:00:30Z'))
    timer.setQuestion(105, { reset: true })
    vi.setSystemTime(new Date('2026-12-18T10:00:50Z'))
    env.unmounted[0]()
    await Promise.resolve()
    const logs = sentLogs(fetcher)
    expect(logs[0]).toMatchObject({ question_id: 105, duration_seconds: 30, effective_seconds: 30 })
    const lastLog = logs[logs.length - 1]!
    expect(lastLog).toMatchObject({ question_id: 105, duration_seconds: 20, effective_seconds: 20 })
    expect(lastLog.effective_capped).toBe(false)
  })
})
