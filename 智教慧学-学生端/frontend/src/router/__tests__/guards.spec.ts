import { afterEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { setupGuards } from '../guards'

afterEach(() => vi.unstubAllGlobals())

it('未登录打开指定任务时保留完整任务地址用于重登恢复', async () => {
  vi.stubGlobal('localStorage', { getItem: () => null })
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/login', component: {}, meta: { public: true } },
    { path: '/student/plan', component: {} },
  ] })
  setupGuards(router)
  const target = '/student/plan?task=00000000-0000-4000-8000-000000000001#progress'
  await router.push(target)
  expect(router.currentRoute.value.path).toBe('/login')
  expect(router.currentRoute.value.query.redirect).toBe(target)
})
