import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const tokenFor = (id: string) => `header.${btoa(JSON.stringify({ sub: id }))}.signature`
let store: Map<string, string>

function stubLocalStorage(token: string) {
  store = new Map([['token', token]])
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => { store.set(key, value) },
    removeItem: (key: string) => { store.delete(key) },
  })
}

async function loadModules(studentId = '7007') {
  stubLocalStorage(tokenFor(studentId))
  const session = await import('@/utils/accountSession')
  const mode = await import('../runtimeTaskMode')
  return { session, mode }
}

async function switchAccount(session: Awaited<ReturnType<typeof loadModules>>['session'], studentId: string) {
  const next = tokenFor(studentId)
  session.changeAccountSession(next)
  localStorage.setItem('token', next)
}

beforeEach(() => { vi.resetModules() })
afterEach(() => { vi.unstubAllGlobals() })

describe('对话工作台任务模式', () => {
  it('新对话没有保存记录且没有历史回合时默认普通模式', async () => {
    const { mode } = await loadModules()
    expect(mode.resolveRuntimeTaskMode({
      hasTask: true, saved: null, currentRunId: 'run-1', latestRunId: null,
    })).toBe(false)
    expect(mode.resolveRuntimeTaskMode({
      hasTask: true, saved: null, currentRunId: 'run-1', latestRunId: 'run-2',
    })).toBe(false)
  })

  it('保存后能按对话恢复，取消任务模式也会保存', async () => {
    const { mode } = await loadModules()
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBeNull()
    mode.saveRuntimeTaskMode(1, 'chat-a', true)
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBe(true)
    mode.saveRuntimeTaskMode(1, 'chat-a', false)
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBe(false)
    expect(mode.readRuntimeTaskMode(1, 'chat-b')).toBeNull()
  })

  it('模式按账号隔离，切号后不会读到别人的选择', async () => {
    const { session, mode } = await loadModules('7007')
    mode.saveRuntimeTaskMode(1, 'chat-a', true)
    expect(mode.runtimeTaskModeStorageKey(1, 'chat-a')).toContain(':student:7007')

    await switchAccount(session, '8008')
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBeNull()
    mode.saveRuntimeTaskMode(1, 'chat-a', false)
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBe(false)

    await switchAccount(session, '7007')
    expect(mode.readRuntimeTaskMode(1, 'chat-a')).toBe(true)
  })

  it('进入或切换任务时自动任务模式，清空任务或同一任务不误触发', async () => {
    const { mode } = await loadModules()
    expect(mode.shouldActivateTaskMode('run-1', 'run-2')).toBe(true)
    expect(mode.shouldActivateTaskMode(null, 'run-1')).toBe(true)
    expect(mode.shouldActivateTaskMode('run-1', 'run-1')).toBe(false)
    expect(mode.shouldActivateTaskMode('run-1', null)).toBe(false)
  })

  it('没有当前任务时一律普通，即使保存过任务模式', async () => {
    const { mode } = await loadModules()
    expect(mode.resolveRuntimeTaskMode({
      hasTask: false, saved: true, currentRunId: 'run-1', latestRunId: 'run-1',
    })).toBe(false)
  })

  it('没有保存记录时按最近一回合是否绑定当前任务推断', async () => {
    const { mode } = await loadModules()
    expect(mode.resolveRuntimeTaskMode({
      hasTask: true, saved: null, currentRunId: 'run-1', latestRunId: 'run-1',
    })).toBe(true)
    expect(mode.resolveRuntimeTaskMode({
      hasTask: true, saved: null, currentRunId: 'run-2', latestRunId: 'run-1',
    })).toBe(false)
  })
})
