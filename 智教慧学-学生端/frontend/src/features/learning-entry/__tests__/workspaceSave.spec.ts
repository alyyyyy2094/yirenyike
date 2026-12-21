import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import request from '@/utils/request'
import { liveFrame, registerFrame } from '../../visual-apps/liveFrames'
import { useWorkspaceLabs } from '../useWorkspaceLabs'
import type { WorkspaceCandidate } from '../workspaceTarget'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

const getMock = request.get as unknown as Mock
const postMock = request.post as unknown as Mock
let requestSeq = 0

function errorStatus(status: number) {
  return { response: { status } }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function detail(
  sourceTurn: string,
  appId: string,
  version: number,
  headVersion = version,
  stateRevision: number | null = 0,
  title = '共享栈',
) {
  return {
    app_id: appId,
    version,
    head_version: headVersion,
    title,
    source: { kind: 'workspace', id: sourceTurn },
    state: stateRevision === null ? null : {
      schema: 'shared.stack.v1',
      revision: stateRevision,
      last_seq: 0,
      snapshot: {},
    },
  }
}

function candidate(
  sourceTurn: string,
  appId: string,
  version: number,
  options: { headVersion?: number; title?: string; stateRevision?: number } = {},
): WorkspaceCandidate {
  return {
    sourceTurn,
    appId,
    version,
    headVersion: options.headVersion ?? version,
    title: options.title ?? '共享栈',
    stateRevision: options.stateRevision ?? 0,
  }
}

function setup() {
  let scope = 0
  let enabled = true
  const legacy = {
    manual: vi.fn(),
    auto: vi.fn(),
    retry: vi.fn(),
    reset: vi.fn(),
    clearFallback: vi.fn(),
  }
  const storageMap = new Map<string, string>()
  const key = 'workspace-target:save-test'
  const storage = {
    getItem: (name: string) => storageMap.get(name) ?? null,
    setItem: (name: string, value: string) => { storageMap.set(name, value) },
    removeItem: (name: string) => { storageMap.delete(name) },
  }
  const labs = useWorkspaceLabs(legacy, () => scope, () => enabled, {
    targetStorageKey: () => key,
    storage: () => storage,
    pollMs: 1,
    requestId: () => `req-${++requestSeq}`,
  })
  return {
    ...labs,
    legacy,
    storageMap,
    key,
    switchScope: () => { scope += 1 },
    setEnabled: (value: boolean) => { enabled = value },
  }
}

async function waitFor(check: () => boolean, timeout = 1200): Promise<void> {
  const started = Date.now()
  while (Date.now() - started < timeout) {
    if (check()) return
    await new Promise(done => setTimeout(done, 5))
  }
  throw new Error('等待条件超时')
}

async function microtasks(rounds = 12): Promise<void> {
  for (let index = 0; index < rounds; index += 1) await Promise.resolve()
}

function fakeFrame(initialRevision: number) {
  let current = initialRevision
  const flush = vi.fn(async () => current)
  const settled = vi.fn(() => true)
  return {
    frame: { flush, settled, revision: () => current },
    flush,
    settled,
    setRevision(value: number) { current = value },
  }
}

beforeEach(() => {
  vi.resetAllMocks()
  requestSeq = 0
})

describe('挂载实验保存注册', () => {
  it('同应用同版本多实例修订不同时不触发保存也不返回共同修订', async () => {
    const first = fakeFrame(3)
    const second = fakeFrame(2)
    const releaseFirst = registerFrame('app-x', 2, first.frame)
    const releaseSecond = registerFrame('app-x', 2, second.frame)
    try {
      const live = liveFrame('app-x', 2)!
      expect(await live.save()).toBeNull()
      expect(first.flush).not.toHaveBeenCalled()
      expect(second.flush).not.toHaveBeenCalled()
      expect(live.settled(3)).toBe(false)
    } finally {
      releaseFirst()
      releaseSecond()
    }
  })

  it('保存后实例修订变化时不再视为已同步', async () => {
    const first = fakeFrame(2)
    const second = fakeFrame(2)
    const releaseFirst = registerFrame('app-y', 2, first.frame)
    const releaseSecond = registerFrame('app-y', 2, second.frame)
    try {
      const live = liveFrame('app-y', 2)!
      expect(await live.save()).toBe(2)
      expect(first.flush).toHaveBeenCalledOnce()
      expect(second.flush).toHaveBeenCalledOnce()
      expect(live.settled(2)).toBe(true)
      first.setRevision(3)
      expect(live.settled(2)).toBe(false)
    } finally {
      releaseFirst()
      releaseSecond()
    }
  })

  it('保存过程中卸载实例返回空修订', async () => {
    const gate = deferred<number>()
    const first = { flush: vi.fn(() => gate.promise), settled: () => true, revision: () => 2 }
    const second = fakeFrame(2)
    const releaseFirst = registerFrame('app-unmount', 1, first)
    const releaseSecond = registerFrame('app-unmount', 1, second.frame)
    try {
      const live = liveFrame('app-unmount', 1)!
      const saving = live.save()
      releaseFirst()
      gate.resolve(2)
      expect(await saving).toBeNull()
      expect(live.settled(2)).toBe(false)
    } finally {
      releaseFirst()
      releaseSecond()
    }
  })

  it('不同应用同版本和同应用不同版本互不串用', async () => {
    const a2 = fakeFrame(2)
    const b2 = fakeFrame(5)
    const a1 = fakeFrame(1)
    const offA2 = registerFrame('app-a', 2, a2.frame)
    const offB2 = registerFrame('app-b', 2, b2.frame)
    const offA1 = registerFrame('app-a', 1, a1.frame)
    try {
      expect(await liveFrame('app-a', 2)!.save()).toBe(2)
      expect(a2.flush).toHaveBeenCalledOnce()
      expect(b2.flush).not.toHaveBeenCalled()
      expect(a1.flush).not.toHaveBeenCalled()
      expect(await liveFrame('app-b', 2)!.save()).toBe(5)
      expect(b2.flush).toHaveBeenCalledOnce()
      expect(await liveFrame('app-a', 1)!.save()).toBe(1)
      expect(a1.flush).toHaveBeenCalledOnce()
    } finally {
      offA2()
      offB2()
      offA1()
    }
  })

  it('未提供修订读取器的旧注册对象保持兼容', async () => {
    const flush = vi.fn(async () => 4)
    const release = registerFrame('app-legacy', 1, { flush, settled: () => true })
    try {
      const live = liveFrame('app-legacy', 1)!
      expect(await live.save()).toBe(4)
      expect(live.settled()).toBe(true)
      expect(live.settled(4)).toBe(true)
    } finally {
      release()
    }
  })
})

describe('工作台连续修改保存竞态', () => {
  it('保存完成后又操作导致修订变化时阻断修改', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    try {
      getMock.mockImplementationOnce(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)

      const detailGate = deferred<unknown>()
      let detailStarted = false
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') {
          detailStarted = true
          return detailGate.promise
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })

      const submitting = h.submitWorkspaceModification('把容量改成 12')
      await waitFor(() => detailStarted)
      frame.setRevision(3)
      detailGate.resolve(detail('t1', 'app-a', 2, 2, 2))
      const outcome = await submitting
      expect(outcome.status).toBe('error')
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceError.value).toContain('未同步')
      expect(h.workspaceRetryable.value).toBe(true)
    } finally {
      release()
    }
  })

  it('保存失败阻断修改并保留可重试状态，重试后按最新修订提交', async () => {
    const h = setup()
    let flushCount = 0
    const flush = vi.fn(async () => {
      flushCount += 1
      if (flushCount === 1) throw new Error('offline')
      return 2
    })
    const release = registerFrame('app-a', 2, { flush, settled: () => true, revision: () => 2 })
    const posts: Array<Record<string, unknown>> = []
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 1)
        if (url === '/visual-apps/jobs/j1') {
          return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
        if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
        posts.push(JSON.parse(JSON.stringify(body)))
        return { job_id: 'j1' }
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)

      const failed = await h.submitWorkspaceModification('增加栈满判断')
      expect(failed.status).toBe('error')
      expect(posts).toHaveLength(0)
      expect(h.workspaceRetryable.value).toBe(true)
      expect(h.workspaceError.value).toContain('未同步')

      const retried = await h.retryWorkspaceModification()
      expect(retried.status).toBe('submitted')
      expect(posts).toHaveLength(1)
      expect(posts[0]).toMatchObject({
        source: { kind: 'workspace', id: 't1' },
        app_id: 'app-a',
        base_version: 2,
        state_revision: 2,
        instruction: '增加栈满判断',
      })
      await waitFor(() => h.workspaceTarget.value?.version === 3)
    } finally {
      release()
    }
  })

  it('保存中卸载实例会阻断修改且不提交任务', async () => {
    const h = setup()
    const gate = deferred<number>()
    const flush = vi.fn(() => gate.promise)
    const release = registerFrame('app-a', 2, { flush, settled: () => true, revision: () => 2 })
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const submitting = h.submitWorkspaceModification('增加栈满判断')
      await waitFor(() => flush.mock.calls.length === 1)
      release()
      gate.resolve(2)
      const outcome = await submitting
      expect(outcome.status).toBe('error')
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceError.value).toContain('未同步')
    } finally {
      release()
    }
  })

  it('详情重读期间切号不提交修改也不写回目标', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    try {
      getMock.mockImplementationOnce(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const detailGate = deferred<unknown>()
      let detailStarted = false
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') {
          detailStarted = true
          return detailGate.promise
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })

      const submitting = h.submitWorkspaceModification('增加栈满判断')
      await waitFor(() => detailStarted)
      h.switchScope()
      h.resetLabs(true)
      detailGate.resolve(detail('t1', 'app-a', 2, 2, 2))
      const outcome = await submitting
      await microtasks()
      expect(outcome.status).toBe('error')
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceTarget.value).toBeNull()
      expect(h.storageMap.size).toBe(0)
      expect(h.workspaceError.value).toBe('')
      expect(h.workspaceNotice.value).toBe('')
    } finally {
      release()
    }
  })

  it('自动解析目标期间用户改选目标后不覆盖且不提交原解析目标', async () => {
    const h = setup()
    const listGate = deferred<unknown>()
    let listStarted = false
    const posts: Array<Record<string, unknown>> = []
    getMock.mockImplementation(async (url: string, config?: { params?: { source_id?: string } }) => {
      if (url === '/visual-apps' && config?.params?.source_id === 't1') {
        listStarted = true
        return listGate.promise
      }
      if (url === '/visual-apps/app-b/versions/2') return detail('t2', 'app-b', 2, 2, 4, '循环队列')
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 1, '双栈共享')
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      return { job_id: 'j1' }
    })

    const submitting = h.submitWorkspaceModification('把容量改成 12', { turns: ['t1'] })
    await waitFor(() => listStarted)
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't2', appId: 'app-b', version: 2 })).toBe(true)
    listGate.resolve({ items: [{ ...detail('t1', 'app-a', 2, 2, 1), state: undefined }], cursor: null })
    const outcome = await submitting
    expect(outcome.status).toBe('error')
    expect(posts).toHaveLength(0)
    expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't2', appId: 'app-b', version: 2, stateRevision: 4 })
    expect(JSON.parse(h.storageMap.get(h.key) || '')).toEqual({ sourceTurn: 't2', appId: 'app-b', version: 2 })
  })

  it('修改进行中切换目标后完成结果不覆盖新目标', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    const postGate = deferred<unknown>()
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2, '双栈共享')
        if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 1, '双栈共享')
        if (url === '/visual-apps/app-b/versions/2') return detail('t2', 'app-b', 2, 2, 4, '循环队列')
        if (url === '/visual-apps/jobs/j1') {
          return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockImplementation(async (url: string) => {
        if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
        return postGate.promise
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const submitting = h.submitWorkspaceModification('增加栈满判断')
      await waitFor(() => postMock.mock.calls.length === 1)
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't2', appId: 'app-b', version: 2 })).toBe(true)
      postGate.resolve({ job_id: 'j1' })
      expect((await submitting).status).toBe('submitted')
      await waitFor(() => h.workspaceNotice.value.includes('修改已发布'))
      expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't2', appId: 'app-b', version: 2 })
      expect(JSON.parse(h.storageMap.get(h.key) || '')).toEqual({ sourceTurn: 't2', appId: 'app-b', version: 2 })
    } finally {
      release()
    }
  })

  it('切换目标清除旧目标的失败重试状态', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2, '双栈共享')
        if (url === '/visual-apps/app-b/versions/2') return detail('t2', 'app-b', 2, 2, 4, '循环队列')
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockRejectedValue(errorStatus(409))
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const failed = await h.submitWorkspaceModification('增加栈满判断')
      expect(failed.status).toBe('error')
      expect(h.workspaceRetryable.value).toBe(true)

      expect(await h.selectWorkspaceTarget({ sourceTurn: 't2', appId: 'app-b', version: 2 })).toBe(true)
      expect(h.workspaceRetryable.value).toBe(false)
      const retry = await h.retryWorkspaceModification()
      expect(retry.status).toBe('error')
      expect(postMock).toHaveBeenCalledOnce()
    } finally {
      release()
    }
  })

  it('冲突刷新详情期间取消不会复活错误与重试', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    try {
      getMock.mockImplementationOnce(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const refreshGate = deferred<unknown>()
      let refreshStarted = false
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') {
          refreshStarted = true
          return refreshGate.promise
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockRejectedValue(errorStatus(409))

      const submitting = h.submitWorkspaceModification('增加栈满判断')
      await waitFor(() => refreshStarted)
      h.cancelWorkspaceModification()
      refreshGate.resolve(detail('t1', 'app-a', 2, 2, 3))
      const outcome = await submitting
      await microtasks()
      expect(outcome.status).toBe('error')
      expect(h.workspaceTarget.value).toBeNull()
      expect(h.storageMap.size).toBe(0)
      expect(h.workspaceError.value).toBe('')
      expect(h.workspaceRetryable.value).toBe(false)
      expect(h.workspaceNotice.value).toContain('已取消')
    } finally {
      release()
    }
  })

  it('保存期间取消清理目标且迟到保存不提交修改', async () => {
    const h = setup()
    const gate = deferred<number>()
    const flush = vi.fn(() => gate.promise)
    const release = registerFrame('app-a', 2, { flush, settled: () => true, revision: () => 2 })
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const submitting = h.submitWorkspaceModification('增加栈满判断')
      await waitFor(() => flush.mock.calls.length === 1)
      h.cancelWorkspaceModification()
      gate.resolve(2)
      expect((await submitting).status).toBe('error')
      await microtasks()
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceTarget.value).toBeNull()
      expect(h.storageMap.size).toBe(0)
      expect(h.workspaceError.value).toBe('')
      expect(h.workspaceRetryable.value).toBe(false)
      expect(h.workspaceNotice.value).toBe('已取消修改目标与当前修改，原实验保持原版本。')
    } finally {
      release()
    }
  })

  it('提交任务后取消会请求远端取消并忽略迟到结果', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    const pollGate = deferred<unknown>()
    const posts: Array<{ url: string; body: unknown }> = []
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        if (url === '/visual-apps/jobs/j1') return pollGate.promise
        if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 1)
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
        posts.push({ url, body })
        if (url === '/visual-apps/jobs') return { job_id: 'j1' }
        if (url === '/visual-apps/jobs/j1/cancel') return { status: 'cancelled' }
        throw new Error(`未模拟的 POST ${url}`)
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      expect((await h.submitWorkspaceModification('增加栈满判断')).status).toBe('submitted')
      await waitFor(() => getMock.mock.calls.some(([url]) => url === '/visual-apps/jobs/j1'))
      h.cancelWorkspaceModification()
      await waitFor(() => posts.some(item => item.url === '/visual-apps/jobs/j1/cancel'))
      pollGate.resolve({ status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] })
      await microtasks()
      expect(h.workspaceTarget.value).toBeNull()
      expect(h.storageMap.size).toBe(0)
      expect(h.workspaceError.value).toBe('')
      expect(h.workspaceNotice.value).toContain('已取消')
    } finally {
      release()
    }
  })

  it('同版本多实例修订不一致时不触发保存并阻断修改', async () => {
    const h = setup()
    const first = fakeFrame(2)
    const second = fakeFrame(1)
    const releaseFirst = registerFrame('app-a', 2, first.frame)
    const releaseSecond = registerFrame('app-a', 2, second.frame)
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const outcome = await h.submitWorkspaceModification('增加栈满判断')
      expect(outcome.status).toBe('error')
      expect(first.flush).not.toHaveBeenCalled()
      expect(second.flush).not.toHaveBeenCalled()
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceError.value).toContain('未同步')
    } finally {
      releaseFirst()
      releaseSecond()
    }
  })

  it('同版本多实例修订一致时共同保存并按共同修订提交', async () => {
    const h = setup()
    const first = fakeFrame(2)
    const second = fakeFrame(2)
    const releaseFirst = registerFrame('app-a', 2, first.frame)
    const releaseSecond = registerFrame('app-a', 2, second.frame)
    const posts: Array<Record<string, unknown>> = []
    try {
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 1)
        if (url === '/visual-apps/jobs/j1') {
          return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
        }
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
        if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
        posts.push(JSON.parse(JSON.stringify(body)))
        return { job_id: 'j1' }
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      const outcome = await h.submitWorkspaceModification('增加栈满判断')
      expect(outcome.status).toBe('submitted')
      expect(first.flush).toHaveBeenCalledOnce()
      expect(second.flush).toHaveBeenCalledOnce()
      expect(posts).toHaveLength(1)
      expect(posts[0]).toMatchObject({ app_id: 'app-a', base_version: 2, state_revision: 2 })
    } finally {
      releaseFirst()
      releaseSecond()
    }
  })

  it('冲突失败后重试先恢复原修改，再按更新版本继续队列', async () => {
    const h = setup()
    let revision = 2
    const posts: Array<Record<string, unknown>> = []
    const firstPost = deferred<unknown>()
    let postCount = 0
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, revision)
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 0)
      if (url === '/visual-apps/app-a/versions/4') return detail('t1', 'app-a', 4, 4, 0)
      if (url === '/visual-apps/jobs/j2') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      if (url === '/visual-apps/jobs/j3') {
        return { status: 'ready', slots: [{ slot_id: 's2', status: 'ready', app_id: 'app-a', version: 4 }] }
      }
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      if (postCount === 1) return firstPost.promise
      return { job_id: postCount === 2 ? 'j2' : 'j3' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const first = h.submitWorkspaceModification('把容量改成 12')
    await waitFor(() => posts.length === 1)
    const queued = await h.submitWorkspaceModification('增加栈满判断')
    expect(queued.status).toBe('queued')

    revision = 3
    firstPost.reject(errorStatus(409))
    const failed = await first
    expect(failed.status).toBe('error')
    expect(h.workspaceRetryable.value).toBe(true)

    const retry = await h.retryWorkspaceModification()
    expect(retry.status).toBe('submitted')
    expect(posts).toHaveLength(2)
    expect(posts[1]).toMatchObject({
      instruction: '把容量改成 12',
      app_id: 'app-a',
      base_version: 2,
      state_revision: 3,
    })
    expect(posts[1].request_id).not.toBe(posts[0].request_id)

    await waitFor(() => posts.length === 3)
    expect(posts[2]).toMatchObject({
      instruction: '增加栈满判断',
      app_id: 'app-a',
      base_version: 3,
      state_revision: 0,
    })
    await waitFor(() => h.workspaceTarget.value?.version === 4)
    expect(h.workspaceQueuedCount.value).toBe(0)
  })

  it('队列在等待或归档期间不提交，恢复后按新版本继续', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    const jobGate = deferred<unknown>()
    let postCount = 0
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 2)
      if (url === '/visual-apps/app-a/versions/4') return detail('t1', 'app-a', 4, 4, 0)
      if (url === '/visual-apps/jobs/j1') return jobGate.promise
      if (url === '/visual-apps/jobs/j2') {
        return { status: 'ready', slots: [{ slot_id: 's2', status: 'ready', app_id: 'app-a', version: 4 }] }
      }
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      return { job_id: postCount === 1 ? 'j1' : 'j2' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    expect((await h.submitWorkspaceModification('把容量改成 12')).status).toBe('submitted')
    const queued = await h.submitWorkspaceModification('增加栈满判断')
    expect(queued.status).toBe('queued')
    h.setEnabled(false)
    jobGate.resolve({
      status: 'ready',
      slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }],
    })
    await waitFor(() => !h.workspaceBusy.value)
    await microtasks()
    expect(posts).toHaveLength(1)
    expect(h.workspaceQueuedCount.value).toBe(1)
    expect(h.workspaceError.value).toContain('后续修改暂未提交')

    h.setEnabled(true)
    h.resumeWorkspaceQueue()
    await waitFor(() => posts.length === 2)
    expect(posts[1]).toMatchObject({
      instruction: '增加栈满判断',
      base_version: 3,
      state_revision: 2,
    })
    await waitFor(() => h.workspaceTarget.value?.version === 4)
  })

  it('旧版目标在最新版本推进后拒绝修改且不提交任务', async () => {
    const h = setup()
    const frame = fakeFrame(2)
    const release = registerFrame('app-a', 2, frame.frame)
    try {
      getMock.mockImplementationOnce(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
      getMock.mockImplementation(async (url: string) => {
        if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 3, 2)
        throw new Error(`未模拟的 GET ${url}`)
      })
      postMock.mockResolvedValue({ job_id: 'j1' })
      const outcome = await h.submitWorkspaceModification('增加栈满判断')
      expect(outcome.status).toBe('error')
      expect(postMock).not.toHaveBeenCalled()
      expect(h.workspaceError.value).toContain('v3')
      expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't1', appId: 'app-a', version: 2 })
    } finally {
      release()
    }
  })
})
