import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.doUnmock('vue'); vi.resetModules() })

it('切号卸载不把A的时长批次改用B令牌上报，B的新段仍正常上报', async () => {
  vi.resetModules()
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-10-15T10:00:00Z'))
  let token = 'account-A'
  vi.stubGlobal('localStorage', { getItem: () => token })
  vi.stubGlobal('document', { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })
  vi.stubGlobal('window', { setInterval: globalThis.setInterval, clearInterval: globalThis.clearInterval })
  const mounted: (() => void)[] = [], unmounted: (() => void)[] = []
  vi.doMock('vue', () => ({
    onMounted: (fn: () => void) => mounted.push(fn),
    onUnmounted: (fn: () => void) => unmounted.push(fn),
  }))
  const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
  vi.stubGlobal('fetch', fetcher)
  const session = await import('../accountSession')
  const { useStudyTimer } = await import('@/composables/useStudyTimer')
  useStudyTimer('practice')
  mounted[0]()
  vi.setSystemTime(new Date('2026-10-15T10:00:20Z'))
  session.changeAccountSession('account-B'); token = 'account-B'
  unmounted[0]()
  expect(fetcher).not.toHaveBeenCalled()
  useStudyTimer('practice'); mounted[1]()
  vi.setSystemTime(new Date('2026-10-15T10:00:40Z'))
  unmounted[1]()
  expect(fetcher).toHaveBeenCalledOnce()
  expect(fetcher.mock.calls[0][1].headers.Authorization).toBe('Bearer account-B')
  expect(JSON.parse(fetcher.mock.calls[0][1].body).logs).toHaveLength(1)
})
