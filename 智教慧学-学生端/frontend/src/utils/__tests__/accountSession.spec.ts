import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

beforeEach(() => {
  vi.resetModules()
  const data = new Map<string, string>([['token', 'account-A']])
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
    removeItem: (key: string) => data.delete(key),
  })
  vi.stubGlobal('window', { location: { pathname: '/student/home', href: 'unchanged' } })
})
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('账号切换边界', () => {
  it('当前账号401跳登录时保留任务和页内位置', async () => {
    vi.stubGlobal('window', { location: { pathname: '/student/plan', search: '?task=123', hash: '#progress', href: '' } })
    const { default: request } = await import('../request')
    const { AxiosError } = await import('axios')
    await request.get('/private', { adapter: async config => {
      throw new AxiosError('expired', 'ERR_BAD_REQUEST', config, {}, { data: {}, status: 401, statusText: 'Unauthorized', headers: {}, config })
    } }).catch(() => {})
    expect(localStorage.getItem('token')).toBeNull()
    expect(new URL(window.location.href, 'https://local.invalid').searchParams.get('redirect')).toBe('/student/plan?task=123#progress')
  })

  it('旧成功响应晚到时拒绝交给新账号页面', async () => {
    const session = await import('../accountSession')
    const { default: request } = await import('../request')
    let finish: (() => void) | undefined
    const pending = request.get('/private', { adapter: config => new Promise(resolve => {
      finish = () => resolve({ data: { secret: 'A' }, status: 200, statusText: 'OK', headers: {}, config })
    }) })
    const outcome = pending.catch(error => error)
    await vi.waitFor(() => expect(finish).toBeDefined())
    session.changeAccountSession('account-B')
    localStorage.setItem('token', 'account-B')
    finish!()
    expect((await outcome).code).toBe('ERR_CANCELED')
  })

  it('旧401不得注销新账号或跳登录', async () => {
    const session = await import('../accountSession')
    const { default: request } = await import('../request')
    const { AxiosError } = await import('axios')
    let finish: (() => void) | undefined
    const pending = request.get('/private', { adapter: config => new Promise((_resolve, reject) => {
      finish = () => reject(new AxiosError('expired', 'ERR_BAD_REQUEST', config, {},
        { data: {}, status: 401, statusText: 'Unauthorized', headers: {}, config }))
    }) }).catch(error => error)
    await vi.waitFor(() => expect(finish).toBeDefined())
    session.changeAccountSession('account-B')
    localStorage.setItem('token', 'account-B')
    finish!()
    expect((await pending).code).toBe('ERR_CANCELED')
    expect(localStorage.getItem('token')).toBe('account-B')
    expect(window.location.href).toBe('unchanged')
  })

  it('切号清空共享Store且旧图响应不能回填新账号', async () => {
    const { createPinia, setActivePinia } = await import('pinia')
    setActivePinia(createPinia())
    const api = await import('@/api/knowledge')
    let finish: ((data: any) => void) | undefined
    vi.spyOn(api, 'fetchGraphData').mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const { useKnowledgeStore } = await import('@/stores/knowledge')
    const { useLearningStore } = await import('@/stores/learning')
    const { useAuthStore } = await import('@/stores/auth')
    const knowledge = useKnowledgeStore(), learning = useLearningStore(), auth = useAuthStore()
    learning.plan = { secret: 'A' }
    const pending = knowledge.loadGraphData('private-A')
    auth.setToken('account-B')
    expect(learning.plan).toBeNull()
    expect(knowledge.currentGraphName).toBeNull()
    const ownGraph = { nodes: [{ id: 'B' }], edges: [], stats: { total_nodes: 1, total_edges: 0 } } as any
    knowledge.graphData = ownGraph
    finish!({ nodes: [{ id: 'A' }], edges: [], stats: { total_nodes: 1, total_edges: 0 } })
    await pending
    expect(knowledge.graphData?.nodes[0].id).toBe('B')
    auth.logout()
    expect(knowledge.graphData).toBeNull()
    expect(knowledge.graphList).toEqual([])
  })

  it('其他标签页已切换身份时禁止旧页面发送新身份请求', async () => {
    const session = await import('../accountSession')
    localStorage.setItem('token', 'account-B')
    expect(() => session.accountSnapshot()).toThrow('其他标签页')
  })

  it('私人截图用鉴权请求加载并在切号时撤销URL', async () => {
    const session = await import('../accountSession')
    const create = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:private-A')
    const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const fetcher = vi.fn().mockResolvedValue(new Response(new Blob(['image'], { type: 'image/jpeg' })))
    vi.stubGlobal('fetch', fetcher)
    const html = await session.privateImageHtml('<img src="/api/video/notes/shot/task/image.jpg">')
    expect(html).toContain('blob:private-A')
    expect(fetcher.mock.calls[0][1].headers.Authorization).toBe('Bearer account-A')
    expect(create).toHaveBeenCalledOnce()
    session.changeAccountSession('account-B')
    expect(revoke).toHaveBeenCalledWith('blob:private-A')
  })

  it('OCR和座右铭的缓存按账号分区，重登本人仍能恢复，旧全局缓存不自动认领', async () => {
    const session = await import('../accountSession')
    const token = (id: string, extra = '') => `test.${btoa(JSON.stringify({ sub: id, extra }))}.fixture`
    session.changeAccountSession(token('7007'))
    localStorage.setItem('token', token('7007'))
    const first = session.accountStorageKey('ocr-tasks')!
    localStorage.setItem(first, 'A的任务')
    session.changeAccountSession(token('8008'))
    localStorage.setItem('token', token('8008'))
    expect(localStorage.getItem(session.accountStorageKey('ocr-tasks')!)).toBeNull()
    localStorage.setItem('ocr-tasks', '旧全局记录')
    expect(session.accountStorageKey('ocr-tasks')).not.toBe('ocr-tasks')
    session.changeAccountSession(token('7007', 'new-session'))
    localStorage.setItem('token', token('7007', 'new-session'))
    expect(localStorage.getItem(session.accountStorageKey('ocr-tasks')!)).toBe('A的任务')
    expect(session.accountStorageKey('chuma_user_motto')).toBe('chuma_user_motto:student:7007')
  })

  it('流式正文在切号后晚到也不触发旧内容或完成回调', async () => {
    const session = await import('../accountSession')
    const { sendGuidedHint } = await import('@/api/ai')
    let finish: ((response: Response) => void) | undefined
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(resolve => { finish = resolve })))
    const chunk = vi.fn(), done = vi.fn(), error = vi.fn()
    const pending = sendGuidedHint(1, { level: 1 }, vi.fn(), chunk, done, error)
    session.changeAccountSession('account-B')
    localStorage.setItem('token', 'account-B')
    finish!(new Response('data: {"content":"A的私有讲解"}\n\ndata: [DONE]\n\n'))
    await pending
    expect(chunk).not.toHaveBeenCalled()
    expect(done).not.toHaveBeenCalled()
    expect(error).not.toHaveBeenCalled()
  })
})
