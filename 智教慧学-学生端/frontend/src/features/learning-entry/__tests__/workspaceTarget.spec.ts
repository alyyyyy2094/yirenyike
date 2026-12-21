import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { registerFrame } from '../../visual-apps/liveFrames'
import { watch } from 'vue'
import request from '@/utils/request'
import { useWorkspaceLabs } from '../useWorkspaceLabs'
import {
  WorkspaceTargetError,
  buildWorkspaceEditRequest,
  looksLikeWorkspaceModification,
  parseStoredWorkspaceTarget,
  parseWorkspaceCandidate,
  parseWorkspaceCandidatePage,
  resolveModificationTarget,
  serializeWorkspaceTarget,
  validateTargetDetail,
  workspaceRequestKey,
  workspaceTargetErrorMessage,
  type WorkspaceCandidate,
  type WorkspaceTarget,
} from '../workspaceTarget'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

const getMock = request.get as unknown as Mock
const postMock = request.post as unknown as Mock
let requestSeq = 0

function errorStatus(status: number) {
  return { response: { status } }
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
  const key = 'workspace-target:test'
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

async function microtasks(rounds = 8): Promise<void> {
  for (let index = 0; index < rounds; index += 1) await Promise.resolve()
}

beforeEach(() => {
  vi.resetAllMocks()
  requestSeq = 0
})

describe('工作台修改目标纯函数', () => {
  it('列表只保留本人来源回合的应用并挑选最新版本', () => {
    const page = {
      items: [
        { ...detail('t1', 'app-a', 1, 2, 1), state: undefined },
        { ...detail('t1', 'app-a', 1, 2, 1), state: undefined },
        { ...detail('t2', 'app-b', 1), own: true },
        { ...detail('t1', 'app-c', 2, 2, 0), source: { kind: 'wrong', id: 't1' } },
        { ...detail('t1', 'app-d', 2), source: { kind: 'workspace', id: 't-other' } },
        { ...detail('t1', ' app-bad ', 1) },
      ],
    }
    page.items.splice(1, 1)
    page.items[0].state = undefined
    page.items[1].state = undefined
    const items = parseWorkspaceCandidatePage(page, 't1')
    expect(items.map(item => item.appId)).toEqual(['app-a'])
    expect(items[0].headVersion).toBe(2)
    expect(() => parseWorkspaceCandidatePage({ items: 'bad' }, 't1')).toThrowError(WorkspaceTargetError)
  })

  it('详情校验拒绝跨来源、过期版本并读取已保存状态修订', () => {
    const target: WorkspaceTarget = { sourceTurn: 't1', appId: 'app-a', version: 2 }
    const good = validateTargetDetail(detail('t1', 'app-a', 2, 2, 5, '双栈'), target)
    expect(good.stateRevision).toBe(5)
    expect(good.title).toBe('双栈')
    expect(validateTargetDetail(detail('t1', 'app-a', 2, 2, null), target).stateRevision).toBe(0)
    expect(() => validateTargetDetail(detail('t2', 'app-a', 2), target)).toThrowError(/cross_source/)
    expect(() => validateTargetDetail(detail('t1', 'app-b', 2), target)).toThrowError(/invalid_target/)
    try {
      validateTargetDetail(detail('t1', 'app-a', 2, 4), target)
      throw new Error('应当拒绝过期版本')
    } catch (error) {
      expect(error).toBeInstanceOf(WorkspaceTargetError)
      expect((error as WorkspaceTargetError).code).toBe('stale_version')
      expect((error as WorkspaceTargetError).headVersion).toBe(4)
    }
    expect(workspaceTargetErrorMessage(new WorkspaceTargetError('stale_version', 4))).toContain('v4')
    expect(workspaceTargetErrorMessage(new WorkspaceTargetError('cross_source'))).toContain('跨来源')
  })

  it('目标解析：手选优先、单应用自动、多个应用必须澄清、无应用不生成', () => {
    const manual = candidate('t1', 'app-a', 2)
    expect(resolveModificationTarget({ candidates: [], manual })).toEqual({
      status: 'target',
      target: expect.objectContaining({ sourceTurn: 't1', appId: 'app-a', version: 2 }),
    })
    const one = resolveModificationTarget({ candidates: [candidate('t1', 'app-a', 2)] })
    expect(one.status).toBe('target')
    const many = resolveModificationTarget({
      candidates: [candidate('t1', 'app-a', 2), candidate('t2', 'app-b', 1)],
    })
    expect(many.status).toBe('ambiguous')
    if (many.status === 'ambiguous') expect(many.candidates).toHaveLength(2)
    expect(resolveModificationTarget({ candidates: [] }).status).toBe('none')
  })

  it('编辑请求体绑定来源回合、应用、版本与状态修订，且同一请求忽略请求号', () => {
    const target: WorkspaceTarget = { sourceTurn: 't1', appId: 'app-a', version: 2, stateRevision: 3 }
    const payload = buildWorkspaceEditRequest({
      target,
      instruction: '  把容量改成 12  ',
      requestId: 'req-1',
      stateRevision: 3,
    })
    expect(payload).toEqual({
      request_id: 'req-1',
      source: { kind: 'workspace', id: 't1' },
      mode: 'edit',
      instruction: '把容量改成 12',
      app_id: 'app-a',
      base_version: 2,
      state_revision: 3,
      force_new: false,
    })
    const other = buildWorkspaceEditRequest({ target, instruction: payload.instruction, requestId: 'req-2', stateRevision: 3 })
    expect(workspaceRequestKey(payload)).toBe(workspaceRequestKey(other))
    expect(() => buildWorkspaceEditRequest({ target, instruction: '  ', requestId: 'req-1', stateRevision: 3 }))
      .toThrowError(/invalid_instruction/)
    expect(() => buildWorkspaceEditRequest({ target, instruction: '改', requestId: 'req-1', stateRevision: -1 }))
      .toThrowError(/invalid_revision/)
    expect(() => buildWorkspaceEditRequest({ target: { ...target, version: 0 }, instruction: '改', requestId: 'req-1' }))
      .toThrowError(/invalid_target/)
  })

  it('目标缓存只保存坐标且严格校验，不保存原文', () => {
    const raw = serializeWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2, title: '共享栈', stateRevision: 4 })
    expect(JSON.parse(raw)).toEqual({ sourceTurn: 't1', appId: 'app-a', version: 2 })
    expect(raw).not.toContain('共享栈')
    expect(parseStoredWorkspaceTarget(raw)).toEqual({ sourceTurn: 't1', appId: 'app-a', version: 2 })
    expect(parseStoredWorkspaceTarget(JSON.stringify({ sourceTurn: 't1', appId: 'app-a', version: 2, instruction: '改' }))).toBeNull()
    expect(parseStoredWorkspaceTarget('{bad')).toBeNull()
  })

  it('修改意图分类保留普通问答与新建实验请求', () => {
    expect(looksLikeWorkspaceModification('把容量改成 12')).toBe(true)
    expect(looksLikeWorkspaceModification('增加左右两个栈独立入栈和出栈的功能')).toBe(true)
    expect(looksLikeWorkspaceModification('增加栈满判断')).toBe(true)
    expect(looksLikeWorkspaceModification('为什么现在不能继续入栈了？')).toBe(false)
    expect(looksLikeWorkspaceModification('系统讲解一下双向栈')).toBe(false)
    expect(looksLikeWorkspaceModification('来个共享栈的流程图')).toBe(false)
    expect(looksLikeWorkspaceModification('给我演示一下双向栈')).toBe(false)
    expect(looksLikeWorkspaceModification('你这还是单向栈啊')).toBe(false)
    expect(looksLikeWorkspaceModification('')).toBe(false)
  })
})

describe('工作台连续修改目标与防串用', () => {
  it.each(['failed', 'changed', 'stale'])('挂载实验状态不一致时停止修改 %s', async mode => {
    const h = setup()
    getMock.mockResolvedValue(detail('t1', 'app-a', 2, 2, 3, '实验'))
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const flush = vi.fn(async () => {
      if (mode === 'failed') throw new Error('冲突')
      return mode === 'stale' ? 2 : 3
    })
    const release = registerFrame('app-a', 2, { flush, settled: () => mode !== 'changed' })
    try {
      expect((await h.submitWorkspaceModification('把容量改成 12')).status).toBe('error')
      expect(flush).toHaveBeenCalledOnce()
      expect(postMock).not.toHaveBeenCalled()
    } finally { release() }
  })

  it('手选目标读取本人详情与状态修订，连续修改提交精确请求体并跟进新版本', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    const calls: string[] = []
    const delivered: unknown[] = []
    watch(() => h.labTriggers.value.t1, value => { if (value) delivered.push(value) })
    getMock.mockImplementation(async (url: string) => {
      calls.push(url)
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 3, '双栈共享')
      if (url === '/visual-apps/jobs/j1') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 1, '双栈共享')
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url === '/visual-apps/jobs') {
        posts.push(JSON.parse(JSON.stringify(body)))
        return { job_id: 'j1' }
      }
      throw new Error(`未模拟的 POST ${url}`)
    })

    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    expect(h.workspaceTarget.value).toMatchObject({
      sourceTurn: 't1', appId: 'app-a', version: 2, headVersion: 2, title: '双栈共享', stateRevision: 3,
    })
    expect(h.workspaceNotice.value).toBe('')
    expect(JSON.parse(h.storageMap.get(h.key) || '')).toEqual({ sourceTurn: 't1', appId: 'app-a', version: 2 })

    const outcome = await h.submitWorkspaceModification(' 把容量改成 12 ')
    expect(outcome.status).toBe('submitted')
    expect(posts).toHaveLength(1)
    expect(posts[0]).toEqual({
      request_id: 'req-1',
      source: { kind: 'workspace', id: 't1' },
      mode: 'edit',
      instruction: '把容量改成 12',
      app_id: 'app-a',
      base_version: 2,
      state_revision: 3,
      force_new: false,
    })
    expect(delivered).toEqual([{ jobId: 'j1' }])
    expect(h.labTriggers.value.t1).toBeUndefined()

    await waitFor(() => h.workspaceTarget.value?.version === 3)
    expect(h.workspaceTarget.value).toMatchObject({
      sourceTurn: 't1', appId: 'app-a', version: 3, headVersion: 3, stateRevision: 1,
    })
    expect(h.workspaceNotice.value).toContain('修改已发布')
    expect(JSON.parse(h.storageMap.get(h.key) || '')).toEqual({ sourceTurn: 't1', appId: 'app-a', version: 3 })
    expect([...h.storageMap.values()].join('')).not.toContain('把容量')
    expect(calls).toContain('/visual-apps/app-a/versions/2')
    expect(calls).toContain('/visual-apps/jobs/j1')
  })

  it('无明确目标时返回候选选择且不提交旧实验，取消不改动任何应用', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    getMock.mockImplementation(async (url: string, config?: { params?: { source_id?: string } }) => {
      if (url === '/visual-apps') {
        if (config?.params?.source_id === 't1') {
          return { items: [{ ...detail('t1', 'app-a', 2, 2, 0, '共享栈 A'), state: undefined }], cursor: null }
        }
        if (config?.params?.source_id === 't2') {
          return { items: [{ ...detail('t2', 'app-b', 2, 2, 0, '循环队列 B'), state: undefined }], cursor: null }
        }
      }
      if (url === '/visual-apps/app-b/versions/2') return detail('t2', 'app-b', 2, 2, 4, '循环队列 B')
      if (url === '/visual-apps/jobs/j1') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-b', version: 3 }] }
      }
      if (url === '/visual-apps/app-b/versions/3') return detail('t2', 'app-b', 3, 3, 0, '循环队列 B')
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url === '/visual-apps/jobs') {
        posts.push(JSON.parse(JSON.stringify(body)))
        return { job_id: 'j1' }
      }
      throw new Error(`未模拟的 POST ${url}`)
    })

    const choice = await h.submitWorkspaceModification('把容量改成 12', { turns: ['t1', 't2'] })
    expect(choice.status).toBe('choice')
    if (choice.status === 'choice') {
      expect(choice.candidates.map(item => item.appId)).toEqual(['app-a', 'app-b'])
    }
    expect(posts).toHaveLength(0)
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.storageMap.size).toBe(0)
    expect(h.workspaceChoice.value?.candidates).toHaveLength(2)

    h.cancelWorkspaceChoice()
    expect(h.workspaceChoice.value).toBeNull()
    expect(h.workspaceNotice.value).toContain('原有实验保持不变')
    expect(posts).toHaveLength(0)
    expect(h.workspaceTarget.value).toBeNull()

    const again = await h.submitWorkspaceModification('把容量改成 12', { turns: ['t1', 't2'] })
    expect(again.status).toBe('choice')
    if (again.status !== 'choice') return
    const chosen = again.candidates.find(item => item.appId === 'app-b')!
    const submitted = await h.chooseWorkspaceTarget(chosen)
    expect(submitted).toMatchObject({ status: 'submitted' })
    expect(posts).toHaveLength(1)
    expect(posts[0]).toMatchObject({
      source: { kind: 'workspace', id: 't2' },
      mode: 'edit',
      instruction: '把容量改成 12',
      app_id: 'app-b',
      base_version: 2,
      state_revision: 4,
      force_new: false,
    })
    await waitFor(() => h.workspaceTarget.value?.version === 3)
    expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't2', appId: 'app-b', version: 3 })
  })

  it('同一请求快速重复提交只发一次 POST，不同修改进入队列并在新版本上继续', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    let releaseFirst!: (value: unknown) => void
    const firstPost = new Promise(resolve => { releaseFirst = resolve })
    let postCount = 0
    getMock.mockImplementation(async (url: string, config?: { params?: { source_id?: string } }) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2, '共享栈')
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 3, '共享栈')
      if (url === '/visual-apps/app-a/versions/4') return detail('t1', 'app-a', 4, 4, 1, '共享栈')
      if (url === '/visual-apps/jobs/j1') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      if (url === '/visual-apps/jobs/j2') {
        return { status: 'ready', slots: [{ slot_id: 's2', status: 'ready', app_id: 'app-a', version: 4 }] }
      }
      if (url === '/visual-apps') return { items: [], cursor: null }
      throw new Error(`未模拟的 GET ${url} ${JSON.stringify(config)}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      if (postCount === 1) return firstPost
      return { job_id: 'j2' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)

    const first = h.submitWorkspaceModification('把容量改成 12')
    await waitFor(() => posts.length === 1)
    const duplicate = h.submitWorkspaceModification('把容量改成 12')
    const queued = await h.submitWorkspaceModification('增加栈满判断')
    expect(queued.status).toBe('queued')
    expect(h.workspaceQueuedCount.value).toBe(1)
    await microtasks()
    expect(posts).toHaveLength(1)

    releaseFirst({ job_id: 'j1' })
    expect(await first).toMatchObject({ status: 'submitted', jobId: 'j1' })
    expect(await duplicate).toMatchObject({ status: 'duplicate', jobId: 'j1' })
    await waitFor(() => posts.length === 2)
    expect(posts[0]).toMatchObject({ base_version: 2, state_revision: 2, instruction: '把容量改成 12' })
    expect(posts[1]).toMatchObject({ base_version: 3, state_revision: 3, instruction: '增加栈满判断' })
    expect(posts[0].request_id).not.toBe(posts[1].request_id)
    await waitFor(() => h.workspaceTarget.value?.version === 4)
    expect(h.workspaceQueuedCount.value).toBe(0)
    expect(h.workspaceNotice.value).toContain('修改已发布')
  })

  it('编辑提交 409 时刷新状态修订并保留旧版本，不自动重复提交', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    let stateRevision = 2
    let postCount = 0
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, stateRevision, '共享栈')
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 0, '共享栈')
      if (url === '/visual-apps/jobs/j2') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      if (postCount === 1) {
        stateRevision = 3
        throw errorStatus(409)
      }
      return { job_id: 'j2' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const failed = await h.submitWorkspaceModification('把容量改成 12')
    expect(failed.status).toBe('error')
    expect(h.workspaceTarget.value).toMatchObject({ version: 2, stateRevision: 3 })
    expect(h.workspaceError.value).toContain('状态或版本已更新')
    expect(h.workspaceRetryable.value).toBe(true)
    expect(posts).toHaveLength(1)

    const retried = await h.retryWorkspaceModification()
    expect(retried.status).toBe('submitted')
    expect(posts).toHaveLength(2)
    expect(posts[1]).toMatchObject({ base_version: 2, state_revision: 3 })
    expect(posts[1].request_id).not.toBe(posts[0].request_id)
  })

  it('提交响应不确定时重试复用完全相同的请求号与请求体', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    let postCount = 0
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 1)
      if (url === '/visual-apps/jobs/j3') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 0)
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      if (postCount === 1) throw new Error('network')
      return { job_id: 'j3' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const failed = await h.submitWorkspaceModification('增加栈满判断')
    expect(failed.status).toBe('error')
    expect(h.workspaceError.value).toContain('重试同一请求')
    expect(h.workspaceRetryable.value).toBe(true)
    const retried = await h.retryWorkspaceModification()
    expect(retried.status).toBe('submitted')
    expect(posts).toHaveLength(2)
    expect(posts[1]).toEqual(posts[0])
  })

  it('失去权限或来源失效会清理目标、缓存与排队修改', async () => {
    const h = setup()
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 1)
      throw new Error(`未模拟的 GET ${url}`)
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    expect(h.storageMap.get(h.key)).toBeDefined()
    getMock.mockImplementationOnce(async () => { throw errorStatus(403) })
    postMock.mockRejectedValue(errorStatus(403))
    const outcome = await h.submitWorkspaceModification('增加栈满判断')
    expect(outcome.status).toBe('error')
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.workspaceError.value).toContain('已清除修改目标')
    expect(h.storageMap.has(h.key)).toBe(false)

    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-b/versions/1') return detail('t2', 'app-b', 1, 1, 0)
      throw errorStatus(403)
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't2', appId: 'app-b', version: 1 })).toBe(true)
    expect(await h.inspectWorkspaceTurn('t2')).toEqual([])
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.storageMap.has(h.key)).toBe(false)
  })

  it('移除回合会取消进行中的任务并忽略迟到结果', async () => {
    const h = setup()
    const posts: Array<{ url: string; body: Record<string, unknown> }> = []
    let releaseJob!: (value: unknown) => void
    const jobResponse = new Promise(resolve => { releaseJob = resolve })
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2)
      if (url === '/visual-apps/jobs/j1') return jobResponse
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 0)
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
    await microtasks()
    h.removeWorkspaceTurn('t1')
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.storageMap.has(h.key)).toBe(false)
    expect(h.workspaceError.value).toContain('回合已移除')
    await waitFor(() => posts.some(item => item.url === '/visual-apps/jobs/j1/cancel'))
    expect(posts.filter(item => item.url === '/visual-apps/jobs/j1/cancel')).toHaveLength(1)
    releaseJob({ status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] })
    await microtasks(12)
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.storageMap.has(h.key)).toBe(false)
  })

  it('刷新恢复按最新头版本校验本地目标，无效缓存与切号/重置会清理', async () => {
    const h = setup()
    h.storageMap.set(h.key, JSON.stringify({ sourceTurn: 't1', appId: 'app-a', version: 2 }))
    const calls: string[] = []
    getMock.mockImplementation(async (url: string) => {
      calls.push(url)
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 3, 2, '共享栈')
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, 0, '共享栈')
      throw new Error(`未模拟的 GET ${url}`)
    })
    expect(await h.restoreWorkspaceTarget()).toBe(true)
    expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't1', appId: 'app-a', version: 3 })
    expect(h.workspaceNotice.value).toContain('已恢复修改目标')
    expect(JSON.parse(h.storageMap.get(h.key) || '')).toEqual({ sourceTurn: 't1', appId: 'app-a', version: 3 })

    h.resetLabs(true)
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.storageMap.has(h.key)).toBe(false)
    expect(calls).toEqual(['/visual-apps/app-a/versions/2', '/visual-apps/app-a/versions/3'])
  })

  it('目标详情迟到响应和提交迟到响应不会写回失效或已切换的会话', async () => {
    const h = setup()
    let releaseDetail!: (value: unknown) => void
    const pendingDetail = new Promise(resolve => { releaseDetail = resolve })
    getMock.mockImplementationOnce(async () => pendingDetail)
    const selecting = h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })
    await microtasks()
    h.resetLabs()
    releaseDetail(detail('t1', 'app-a', 2, 2, 1))
    expect(await selecting).toBe(false)
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.workspaceNotice.value).toBe('')

    let releasePost!: (value: unknown) => void
    const pendingPost = new Promise(resolve => { releasePost = resolve })
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 1)
      if (url === '/visual-apps/jobs/j9') {
        return { status: 'ready', slots: [{ slot_id: 's', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/jobs') return pendingPost
      return {}
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const submitting = h.submitWorkspaceModification('增加栈满判断')
    await microtasks()
    h.resetLabs(true)
    releasePost({ job_id: 'j9' })
    const outcome = await submitting
    expect(outcome.status).toBe('error')
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.workspaceNotice.value).toBe('')
    expect(h.workspaceError.value).toBe('')
    expect(h.storageMap.has(h.key)).toBe(false)
  })

  it('切换修改目标期间排队的后续修改仍绑定原目标，不串用到新目标', async () => {
    const h = setup()
    const posts: Array<Record<string, unknown>> = []
    let releaseFirst!: (value: unknown) => void
    const firstPost = new Promise(resolve => { releaseFirst = resolve })
    let postCount = 0
    getMock.mockImplementation(async (url: string) => {
      if (url === '/visual-apps/app-a/versions/2') return detail('t1', 'app-a', 2, 2, 2, '共享栈 A')
      if (url === '/visual-apps/app-a/versions/3') return detail('t1', 'app-a', 3, 3, null, '共享栈 A')
      if (url === '/visual-apps/app-b/versions/2') return detail('t2', 'app-b', 2, 2, 4, '循环队列 B')
      if (url === '/visual-apps/app-b/versions/3') return detail('t2', 'app-b', 3, 3, null, '循环队列 B')
      if (url === '/visual-apps/jobs/j1') {
        return { status: 'ready', slots: [{ slot_id: 's1', status: 'ready', app_id: 'app-a', version: 3 }] }
      }
      if (url === '/visual-apps/jobs/j2') {
        return { status: 'ready', slots: [{ slot_id: 's2', status: 'ready', app_id: 'app-b', version: 3 }] }
      }
      throw new Error(`未模拟的 GET ${url}`)
    })
    postMock.mockImplementation(async (url: string, body: Record<string, unknown>) => {
      if (url !== '/visual-apps/jobs') throw new Error(`未模拟的 POST ${url}`)
      posts.push(JSON.parse(JSON.stringify(body)))
      postCount += 1
      if (postCount === 1) return firstPost
      return { job_id: 'j2' }
    })
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't1', appId: 'app-a', version: 2 })).toBe(true)
    const first = h.submitWorkspaceModification('把容量改成 12')
    await waitFor(() => posts.length === 1)
    expect(await h.selectWorkspaceTarget({ sourceTurn: 't2', appId: 'app-b', version: 2 })).toBe(true)
    const queued = await h.submitWorkspaceModification('增加栈满判断')
    expect(queued.status).toBe('queued')
    if (queued.status === 'queued') {
      expect(queued.target).toMatchObject({ sourceTurn: 't2', appId: 'app-b', version: 2 })
    }
    releaseFirst({ job_id: 'j1' })
    expect((await first).status).toBe('submitted')
    await waitFor(() => posts.length === 2)
    expect(posts[1]).toMatchObject({
      source: { kind: 'workspace', id: 't2' },
      app_id: 'app-b',
      base_version: 2,
      state_revision: 4,
      instruction: '增加栈满判断',
    })
    expect(posts.every(item => item.app_id !== 'app-a' || item.instruction === '把容量改成 12')).toBe(true)
    await waitFor(() => h.workspaceTarget.value?.version === 3)
    expect(h.workspaceTarget.value).toMatchObject({ sourceTurn: 't2', appId: 'app-b', version: 3 })
  })

  it('自动生成与原有划词重试行为不受目标状态影响', async () => {
    const h = setup()
    getMock.mockResolvedValue({ trigger: 'smart' })
    postMock.mockResolvedValue({ job_id: 'legacy' })
    await h.startEarly('t1')({
      turn_id: 't1', status: 'finished', result: { render_hints: { generated_visual_enabled: true } },
    } as never)
    expect(postMock).toHaveBeenCalledOnce()
    expect(postMock.mock.calls[0][0]).toBe('/visual-apps/jobs')
    expect(postMock.mock.calls[0][1]).toMatchObject({
      request_id: 'auto:workspace:t1',
      source: { kind: 'workspace', id: 't1' },
      mode: 'auto',
    })
    expect(h.workspaceTarget.value).toBeNull()
    expect(h.legacy.reset).not.toHaveBeenCalled()
    h.resetLabs()
    expect(h.legacy.reset).toHaveBeenCalledOnce()
  })
})
