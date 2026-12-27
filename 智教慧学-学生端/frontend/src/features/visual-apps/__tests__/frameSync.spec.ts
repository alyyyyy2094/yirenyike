import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  FrameSync,
  type LatestDetail,
  type SavedState,
  type StatePayload,
  type SyncErrorKind,
} from '../frameSync'

type Deferred<T> = {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

type PutCall = { url: string; payload: StatePayload; deferred: Deferred<{ revision: number }> }

type HarnessOptions = {
  appId?: string
  version?: number
  schema?: string
  state?: { schema: string; revision: number; last_seq: number; snapshot: Record<string, unknown> } | null
  latest?: LatestDetail
  debounceMs?: number
}

function harness(options: HarnessOptions = {}) {
  const appId = options.appId ?? 'a'
  const version = options.version ?? 1
  const schema = options.schema ?? 's'
  const calls: PutCall[] = []
  const acks: number[] = []
  const errors: { message: string; kind: SyncErrorKind }[] = []
  const recovered: SavedState[] = []
  let account = true
  let latest: LatestDetail = options.latest ?? {
    app_id: appId,
    version,
    artifact: { state_schema: schema },
    state: { schema, revision: 3, last_seq: 5, snapshot: { n: 20 } },
  }
  let load: () => Promise<LatestDetail> = async () => latest
  const initial = options.state === undefined
    ? { schema, revision: 1, last_seq: 0, snapshot: { n: 0 } }
    : options.state
  const sync = new FrameSync({
    appId,
    version,
    schema,
    base: '/visual-apps',
    state: initial,
    debounceMs: options.debounceMs ?? 450,
    put: (url, payload) => {
      const result = deferred<{ revision: number }>()
      calls.push({ url, payload, deferred: result })
      return result.promise
    },
    loadLatest: () => load(),
    isCurrentAccount: () => account,
    onAck: revision => acks.push(revision),
    onError: (message, kind) => errors.push({ message, kind }),
    onRecovered: state => recovered.push(state),
  })
  return {
    sync,
    calls,
    acks,
    errors,
    recovered,
    setAccount(value: boolean) {
      account = value
    },
    setLatest(value: LatestDetail) {
      latest = value
    },
    setLoader(value: () => Promise<LatestDetail>) {
      load = value
    },
  }
}

async function tick() {
  for (let i = 0; i < 4; i += 1) await Promise.resolve()
}

async function conflict(h = harness()) {
  h.sync.enqueue({ n: 1 })
  const pending = h.sync.flush()
  h.calls[0].deferred.reject({ response: { status: 409 } })
  await expect(pending).rejects.toBeTruthy()
  expect(h.sync.inConflict).toBe(true)
  return h
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('FrameSync 串行保存队列', () => {
  it('450ms 防抖合并最新有效快照，首次保存兼容迁移快照并递增序号', async () => {
    const h = harness({ state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 0 } } })
    expect(h.sync.enqueue({ n: 1 })).toBe(true)
    await vi.advanceTimersByTimeAsync(300)
    expect(h.calls).toHaveLength(0)
    expect(h.sync.enqueue({ n: 2 })).toBe(true)
    await vi.advanceTimersByTimeAsync(449)
    expect(h.calls).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(1)
    expect(h.calls).toHaveLength(1)
    expect(h.calls[0].url).toBe('/visual-apps/a/versions/1/state')
    expect(h.calls[0].payload).toEqual({
      schema: 's',
      revision: 1,
      last_seq: 1,
      snapshot: { n: 2 },
    })
    h.calls[0].deferred.resolve({ revision: 2 })
    await tick()
    expect(h.acks).toEqual([2])
    expect(h.sync.revision).toBe(2)
    expect(h.sync.lastSeq).toBe(1)
    expect(h.sync.pending).toBeUndefined()
    expect(h.errors).toEqual([])
  })

  it('无历史状态时从 revision 0 与 last_seq 1 开始首次保存', async () => {
    const h = harness({ state: null })
    h.sync.enqueue({ n: 1 })
    await vi.advanceTimersByTimeAsync(450)
    expect(h.calls).toHaveLength(1)
    expect(h.calls[0].payload).toEqual({
      schema: 's',
      revision: 0,
      last_seq: 1,
      snapshot: { n: 1 },
    })
    h.calls[0].deferred.resolve({ revision: 1 })
    await tick()
    expect(h.acks).toEqual([1])
  })

  it('同一实例至多一个 PUT 在途，保存中的更新合并到最新快照，并发 flush 等最终修订', async () => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const first = h.sync.flush()
    expect(h.calls).toHaveLength(1)
    expect(h.calls[0].payload.snapshot).toEqual({ n: 1 })
    h.sync.enqueue({ n: 2 })
    await vi.advanceTimersByTimeAsync(450)
    expect(h.calls).toHaveLength(1)
    h.sync.enqueue({ n: 3 })
    const second = h.sync.flush()
    expect(h.calls).toHaveLength(1)
    h.calls[0].deferred.resolve({ revision: 2 })
    await tick()
    expect(h.calls).toHaveLength(2)
    expect(h.calls[1].payload).toEqual({
      schema: 's',
      revision: 2,
      last_seq: 2,
      snapshot: { n: 3 },
    })
    h.calls[1].deferred.resolve({ revision: 3 })
    await expect(Promise.all([first, second])).resolves.toEqual([3, 3])
    expect(h.acks).toEqual([2, 3])
    expect(h.sync.revision).toBe(3)
    expect(h.sync.lastSeq).toBe(2)
    expect(h.sync.saving).toBe(false)
    expect(h.sync.pending).toBeUndefined()
    await vi.advanceTimersByTimeAsync(1000)
    expect(h.calls).toHaveLength(2)
  })

  it('网络失败保留最新待保存快照，手动重试成功后可继续保存', async () => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const first = h.sync.flush()
    h.sync.enqueue({ n: 2 })
    h.calls[0].deferred.reject(new Error('offline'))
    await expect(first).rejects.toThrow('offline')
    expect(h.errors).toEqual([{ message: '状态未同步，请重试或重新打开最新版本。', kind: 'network' }])
    expect(h.sync.inConflict).toBe(false)
    expect(h.sync.pending).toEqual({ n: 2 })
    expect(h.sync.revision).toBe(1)
    expect(h.calls).toHaveLength(1)

    const retry = h.sync.flush()
    expect(h.calls).toHaveLength(2)
    expect(h.calls[1].payload).toEqual({
      schema: 's',
      revision: 1,
      last_seq: 2,
      snapshot: { n: 2 },
    })
    h.calls[1].deferred.resolve({ revision: 2 })
    await expect(retry).resolves.toBe(2)
    expect(h.acks).toEqual([2])
    expect(h.errors).toHaveLength(1)

    h.sync.enqueue({ n: 3 })
    await vi.advanceTimersByTimeAsync(450)
    expect(h.calls).toHaveLength(3)
    expect(h.calls[2].payload).toEqual({
      schema: 's',
      revision: 2,
      last_seq: 3,
      snapshot: { n: 3 },
    })
  })

  it('网络失败且无更新时恢复失败快照，不递增修订号', async () => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const first = h.sync.flush()
    h.calls[0].deferred.reject(new Error('offline'))
    await expect(first).rejects.toThrow('offline')
    expect(h.sync.pending).toEqual({ n: 1 })
    expect(h.sync.revision).toBe(1)
    const retry = h.sync.flush()
    expect(h.calls[1].payload).toEqual({
      schema: 's',
      revision: 1,
      last_seq: 2,
      snapshot: { n: 1 },
    })
    h.calls[1].deferred.resolve({ revision: 2 })
    await expect(retry).resolves.toBe(2)
  })

  it('409 冲突不无限重发、保留未保存内容，冲突未解决时 flush 拒绝', async () => {
    const h = await conflict()
    expect(h.errors[h.errors.length - 1]).toEqual({
      message: '状态已在其他操作中更新，本地修改尚未保存。请放弃本地修改并重新读取最新状态。',
      kind: 'conflict',
    })
    expect(h.sync.pending).toEqual({ n: 1 })
    expect(h.calls).toHaveLength(1)

    expect(h.sync.enqueue({ n: 2 })).toBe(true)
    expect(h.sync.pending).toEqual({ n: 2 })
    await vi.advanceTimersByTimeAsync(2000)
    expect(h.calls).toHaveLength(1)
    await expect(h.sync.flush()).rejects.toThrow('状态冲突尚未解决')
    expect(h.sync.inConflict).toBe(true)
    expect(h.sync.pending).toEqual({ n: 2 })
  })

  it('恢复时重查身份、版本、schema、快照、revision 与 last_seq，成功后应用新修订并可继续编辑', async () => {
    const h = await conflict()
    h.sync.enqueue({ n: 2 })
    const valid: LatestDetail = {
      app_id: 'a',
      version: 1,
      artifact: { state_schema: 's' },
      state: { schema: 's', revision: 3, last_seq: 5, snapshot: { n: 20 } },
    }
    const invalidCases: LatestDetail[] = [
      { ...valid, app_id: 'other' },
      { ...valid, version: 2 },
      { ...valid, artifact: { state_schema: 'other' } },
      { ...valid, state: { ...valid.state!, schema: 'other' } },
      { ...valid, state: { ...valid.state!, snapshot: { url: 'https://a.b' } } },
      { ...valid, state: { ...valid.state!, revision: 1.5 } },
      { ...valid, state: { ...valid.state!, revision: -1 } },
      { ...valid, state: { ...valid.state!, revision: 1 } },
      { ...valid, state: { ...valid.state!, last_seq: 1.5 } },
      { ...valid, state: { ...valid.state!, last_seq: -1 } },
      { ...valid, state: null },
    ]
    const start = h.errors.length
    for (const latest of invalidCases) {
      h.setLatest(latest)
      await expect(h.sync.reload()).rejects.toBeTruthy()
      expect(h.sync.inConflict).toBe(true)
      expect(h.sync.pending).toEqual({ n: 2 })
      expect(h.recovered).toHaveLength(0)
    }
    expect(h.errors.slice(start).every(error => error.kind === 'recovery')).toBe(true)
    expect(h.calls).toHaveLength(1)

    h.setLoader(async () => {
      throw new Error('network')
    })
    await expect(h.sync.reload()).rejects.toThrow('network')
    expect(h.sync.inConflict).toBe(true)
    expect(h.errors[h.errors.length - 1]).toEqual({
      message: '无法读取最新状态，请检查权限或网络后重试。',
      kind: 'recovery',
    })

    h.setLatest(valid)
    h.setLoader(async () => valid)
    const restored = await h.sync.reload()
    expect(restored).toEqual({
      schema: 's',
      revision: 3,
      last_seq: 5,
      snapshot: { n: 20 },
    })
    expect(h.recovered).toEqual([restored])
    expect(h.sync.inConflict).toBe(false)
    expect(h.sync.pending).toBeUndefined()
    expect(h.sync.revision).toBe(3)
    expect(h.sync.lastSeq).toBe(5)
    await expect(h.sync.reload()).rejects.toThrow('当前没有状态冲突')

    h.sync.enqueue({ n: 21 })
    await vi.advanceTimersByTimeAsync(450)
    expect(h.calls).toHaveLength(2)
    expect(h.calls[1].payload).toEqual({
      schema: 's',
      revision: 3,
      last_seq: 6,
      snapshot: { n: 21 },
    })
    h.calls[1].deferred.resolve({ revision: 4 })
    await tick()
    expect(h.acks).toEqual([4])
    expect(h.sync.revision).toBe(4)
  })

  it('恢复读取并发调用共享同一次请求', async () => {
    const h = await conflict()
    const gate = deferred<LatestDetail>()
    let loads = 0
    h.setLoader(() => {
      loads += 1
      return gate.promise
    })
    const first = h.sync.reload()
    const second = h.sync.reload()
    expect(loads).toBe(1)
    const latest: LatestDetail = {
      app_id: 'a',
      version: 1,
      artifact: { state_schema: 's' },
      state: { schema: 's', revision: 2, last_seq: 1, snapshot: { n: 8 } },
    }
    gate.resolve(latest)
    await expect(Promise.all([first, second])).resolves.toHaveLength(2)
    expect(loads).toBe(1)
    expect(h.sync.inConflict).toBe(false)
    expect(h.recovered).toHaveLength(1)
  })

  it('账号切换后不写入、不应用迟到响应、不发回执，恢复读取也拒绝', async () => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const pending = h.sync.flush()
    expect(h.calls).toHaveLength(1)
    h.setAccount(false)
    expect(h.sync.enqueue({ n: 2 })).toBe(false)
    h.calls[0].deferred.resolve({ revision: 2 })
    await expect(pending).rejects.toThrow('账号已切换')
    expect(h.acks).toEqual([])
    expect(h.errors).toEqual([])
    expect(h.sync.revision).toBe(1)
    await expect(h.sync.flush()).rejects.toThrow('账号已切换')
    await vi.advanceTimersByTimeAsync(1000)
    expect(h.calls).toHaveLength(1)

    const conflicted = await conflict()
    const gate = deferred<LatestDetail>()
    conflicted.setLoader(() => gate.promise)
    const reload = conflicted.sync.reload()
    conflicted.setAccount(false)
    gate.resolve({
      app_id: 'a',
      version: 1,
      artifact: { state_schema: 's' },
      state: { schema: 's', revision: 9, last_seq: 9, snapshot: { n: 9 } },
    })
    await expect(reload).rejects.toThrow('账号已切换')
    expect(conflicted.recovered).toEqual([])
    expect(conflicted.sync.inConflict).toBe(true)
    expect(conflicted.sync.revision).toBe(1)
  })

  it('异常快照被拒绝保存且不覆盖先前有效待保存快照', async () => {
    const h = harness()
    expect(h.sync.enqueue({ n: 1 })).toBe(true)
    expect(h.sync.enqueue({ url: 'https://a.b' })).toBe(false)
    expect(h.errors).toEqual([{ message: '异常状态已拒绝保存。', kind: 'invalid' }])
    expect(h.sync.pending).toEqual({ n: 1 })
    await vi.advanceTimersByTimeAsync(450)
    expect(h.calls).toHaveLength(1)
    expect(h.calls[0].payload.snapshot).toEqual({ n: 1 })
    h.calls[0].deferred.resolve({ revision: 2 })
    await tick()
    expect(h.acks).toEqual([2])

    const before = h.errors.length
    for (const bad of [{ token: 'x' }, { markup: '<script>' }, [], null, { n: Infinity }, { text: '思考'.repeat(2000) }]) {
      expect(h.sync.enqueue(bad)).toBe(false)
    }
    expect(h.errors.slice(before).every(error => error.kind === 'invalid')).toBe(true)
    expect(h.sync.pending).toBeUndefined()
    await vi.advanceTimersByTimeAsync(1000)
    expect(h.calls).toHaveLength(1)
  })

  it('卸载清除定时器，迟到响应不发回执也不再保存', async () => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const pending = h.sync.flush()
    expect(h.calls).toHaveLength(1)
    h.sync.enqueue({ n: 2 })
    h.sync.dispose()
    h.calls[0].deferred.resolve({ revision: 2 })
    await expect(pending).rejects.toThrow('实例已卸载')
    expect(h.acks).toEqual([])
    expect(h.errors).toEqual([])
    expect(h.sync.revision).toBe(1)
    expect(h.sync.disposed).toBe(true)
    expect(h.sync.enqueue({ n: 3 })).toBe(false)
    await vi.advanceTimersByTimeAsync(1000)
    expect(h.calls).toHaveLength(1)
    await expect(h.sync.flush()).rejects.toThrow('实例已卸载')

    const idle = harness()
    idle.sync.enqueue({ n: 1 })
    idle.sync.dispose()
    await vi.advanceTimersByTimeAsync(1000)
    expect(idle.calls).toHaveLength(0)
  })

  it('不同应用与版本实例互不串扰', async () => {
    const a = harness({ appId: 'a', version: 1, state: { schema: 's', revision: 1, last_seq: 0, snapshot: { n: 0 } } })
    const b = harness({ appId: 'b', version: 2, state: { schema: 's', revision: 5, last_seq: 10, snapshot: { n: 0 } } })
    a.sync.enqueue({ n: 1 })
    b.sync.enqueue({ n: 2 })
    const first = a.sync.flush()
    const second = b.sync.flush()
    expect(a.calls[0].url).toBe('/visual-apps/a/versions/1/state')
    expect(b.calls[0].url).toBe('/visual-apps/b/versions/2/state')
    expect(a.calls[0].payload).toEqual({ schema: 's', revision: 1, last_seq: 1, snapshot: { n: 1 } })
    expect(b.calls[0].payload).toEqual({ schema: 's', revision: 5, last_seq: 11, snapshot: { n: 2 } })
    b.calls[0].deferred.resolve({ revision: 6 })
    await tick()
    expect(b.acks).toEqual([6])
    expect(a.acks).toEqual([])
    expect(a.sync.revision).toBe(1)
    a.calls[0].deferred.resolve({ revision: 2 })
    await expect(first).resolves.toBe(2)
    await expect(second).resolves.toBe(6)
    expect(a.acks).toEqual([2])
    expect(b.acks).toEqual([6])
    expect(a.sync.lastSeq).toBe(1)
    expect(b.sync.lastSeq).toBe(11)
  })

  it('冲突恢复期间的新操作不能被迟到的读取结果丢弃', async () => {
    const h = await conflict()
    const loading = h.sync.reload()
    h.sync.enqueue({ n: 7 })
    await expect(loading).rejects.toThrow('本地状态已变化')
    expect(h.sync.pending).toEqual({ n: 7 })
    expect(h.sync.inConflict).toBe(true)
    expect(h.recovered).toEqual([])
  })

  it.each([Number.NaN, -1, 0, 1, 3])('无效响应 %s 保留快照且不确认保存', async revision => {
    const h = harness()
    h.sync.enqueue({ n: 1 })
    const pending = h.sync.flush()
    h.calls[0].deferred.resolve({ revision })
    await expect(pending).rejects.toThrow('状态响应无效')
    expect(h.errors).toEqual([{ message: '状态未同步，请重试或重新打开最新版本。', kind: 'network' }])
    expect(h.sync.pending).toEqual({ n: 1 })
    expect(h.sync.revision).toBe(1)
    expect(h.acks).toEqual([])
  })
})

it('恢复原样回报不递增修订，未保存操作回退到初值仍要入队', async () => {
  const h = harness()
  expect(h.sync.enqueue({ n: 0 })).toBe(true)
  expect(await h.sync.flush()).toBe(1)
  expect(h.calls).toHaveLength(0)
  h.sync.enqueue({ n: 1 })
  h.sync.enqueue({ n: 0 })
  expect(h.sync.pending).toEqual({ n: 0 })
  h.sync.cancelScheduled()
})

it('冲突恢复更新去重基准，字段换序不写入，数组换序和保存后回退仍写入', async () => {
  const h = harness()
  h.sync.enqueue({ n: 1 })
  const failed = h.sync.flush()
  h.calls[0].deferred.reject({ status: 409 })
  await expect(failed).rejects.toBeDefined()
  h.setLatest({ app_id: 'a', version: 1, artifact: { state_schema: 's' },
    state: { schema: 's', revision: 3, last_seq: 5, snapshot: { n: 2, data: { a: 1, b: [1,2] } } } })
  const restored = await h.sync.reload()
  h.sync.enqueue({ data: { b: [1,2], a: 1 }, n: 2 })
  expect(h.sync.pending).toBeUndefined()
  expect(await h.sync.flush()).toBe(3)
  expect(h.calls).toHaveLength(1)
  h.sync.enqueue({ data: { b: [2,1], a: 1 }, n: 2 })
  const saved = h.sync.flush()
  h.calls[1].deferred.resolve({ revision: 4 })
  await saved
  h.sync.enqueue(restored.snapshot)
  expect(h.sync.pending).toEqual(restored.snapshot)
  h.sync.dispose()
})
