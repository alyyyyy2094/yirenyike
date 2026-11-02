import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, reactive, type EffectScope } from 'vue'
import { useLearningPreview } from '../useLearningPreview'

const context = vi.hoisted(() => ({
  auth: { token: '' },
  route: { path: '/student/plan', query: {} as Record<string, string> },
  push: vi.fn(),
}))
vi.mock('vue-router', () => ({
  useRoute: () => context.route,
  useRouter: () => ({ push: context.push }),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => context.auth }))
vi.mock('@/utils/accountSession', () => ({
  accountStorageKey: (prefix: string) => `${prefix}:${context.auth.token}`,
}))

let data: Map<string, string>
let scopes: EffectScope[]
function start(integrated: boolean) {
  const scope = effectScope()
  scopes.push(scope)
  return scope.run(() => useLearningPreview({ integrated }))!
}

beforeEach(() => {
  data = new Map()
  scopes = []
  context.auth = reactive({ token: '' })
  context.route = reactive({ path: '/student/plan', query: {} })
  context.push.mockReset()
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
  })
})
afterEach(() => {
  scopes.forEach(scope => scope.stop())
  vi.unstubAllGlobals()
})

describe('正式目标试用区的数据边界', () => {
  it('正式区首次为空，不继承公开预览的示例或任务 URL', () => {
    const preview = start(false)
    expect(preview.runs.value).toHaveLength(2)
    context.route.query.task = preview.runs.value[0]!.id
    const formal = start(true)
    expect(formal.runs.value).toEqual([])
    expect(formal.currentRun.value).toBeNull()
    expect(formal.missingTask.value).toBe(true)
    expect(data.has('learning-ui-preview:v1:guest')).toBe(true)
    expect(data.has('learning-goal-trial:v1:guest')).toBe(true)
  })

  it('刷新可恢复本人试用目标，清空正式区不会重置公开预览', () => {
    context.auth.token = 'account-A'
    const preview = start(false)
    preview.runs.value[0]!.status = 'paused'
    const publicCache = data.get('learning-ui-preview:v1:account-A')
    const formal = start(true)
    formal.create('独立完成二叉树的中序遍历', 'free', 20)
    const restored = start(true)
    expect(restored.runs.value).toEqual(formal.runs.value)
    restored.reset()
    expect(restored.runs.value).toEqual([])
    expect(start(true).runs.value).toEqual([])
    expect(data.get('learning-ui-preview:v1:account-A')).toBe(publicCache)
  })

  it('切换账号不继承旧账号的目标，返回原账号可恢复其分区', async () => {
    context.auth.token = 'account-A'
    const formal = start(true)
    formal.create('了解二叉树的基本概念', 'free', 10)
    const ownId = formal.runs.value[0]!.id
    context.auth.token = 'account-B'
    await nextTick()
    expect(formal.runs.value).toEqual([])
    formal.create('处理今天选定的 3 项复习', 'review', 20)
    context.auth.token = 'account-A'
    await nextTick()
    expect(formal.runs.value).toHaveLength(1)
    expect(formal.runs.value[0]!.id).toBe(ownId)
  })
})
