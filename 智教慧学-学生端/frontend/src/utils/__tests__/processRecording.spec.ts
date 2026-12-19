/** EP-1：过程记录偏好默认开、关闭/切号/加载竞态下不误上报。 */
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

  it('读取本人关闭偏好后，偏好就绪前缓冲的事件不上报', async () => {
    vi.resetModules()
    const calls: string[] = []
    const fetcher = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      calls.push(url)
      if (url === '/api/preferences') {
        return new Response(JSON.stringify({ process_recording_enabled: false }), { status: 200 })
      }
      return new Response('{}', { status: 200 })
    })
    vi.stubGlobal('fetch', fetcher)
    vi.stubGlobal('localStorage', { getItem: () => 'token-A' })
    const mod = await import('../processRecording')
    const api = await import('@/api/learningProcess')
    const pending = mod.loadProcessRecordingPreference('token-A')
    api.emitProcessEvent({ event_type: 'question_opened', source_type: 'practice', source_id: 1 })
    await pending
    expect(mod.isProcessRecordingEnabled()).toBe(false)
    expect(calls).toEqual(['/api/preferences'])
  })

  it('切号重新读取偏好，旧账号的迟到响应不覆盖新账号', async () => {
    vi.resetModules()
    let token = 'token-A'
    let resolveOld!: (value: Response) => void
    const fetcher = vi.fn()
      .mockImplementationOnce(() => new Promise<Response>(resolve => { resolveOld = resolve }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ process_recording_enabled: true }), { status: 200 }))
    vi.stubGlobal('fetch', fetcher)
    vi.stubGlobal('localStorage', { getItem: () => token })
    const mod = await import('../processRecording')
    const first = mod.loadProcessRecordingPreference('token-A')
    token = 'token-B'
    await mod.loadProcessRecordingPreference('token-B')
    expect(mod.isProcessRecordingEnabled()).toBe(true)
    resolveOld(new Response(JSON.stringify({ process_recording_enabled: false }), { status: 200 }))
    await first
    expect(mod.isProcessRecordingEnabled()).toBe(true)
  })
})
