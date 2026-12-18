/** EP-1：过程记录偏好默认开、关闭后事件上报安静丢弃。 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  isProcessRecordingEnabled, resetProcessRecordingPreference, setProcessRecordingEnabled,
} from '../processRecording'

afterEach(() => {
  resetProcessRecordingPreference()
  vi.unstubAllGlobals()
})

describe('processRecording preference', () => {
  it('默认开启，可一键关闭并恢复', () => {
    expect(isProcessRecordingEnabled()).toBe(true)
    setProcessRecordingEnabled(false)
    expect(isProcessRecordingEnabled()).toBe(false)
    setProcessRecordingEnabled(true)
    expect(isProcessRecordingEnabled()).toBe(true)
  })

  it('关闭后 emitProcessEvent 不上报', async () => {
    vi.resetModules()
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    vi.stubGlobal('localStorage', { getItem: () => 'token-A' })
    const mod = await import('../processRecording')
    mod.setProcessRecordingEnabled(false)
    const api = await import('@/api/learningProcess')
    api.emitProcessEvent({ event_type: 'question_opened', source_type: 'practice', source_id: 1 })
    expect(fetcher).not.toHaveBeenCalled()
  })
})
