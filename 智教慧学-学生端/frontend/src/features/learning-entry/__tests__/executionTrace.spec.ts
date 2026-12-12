import { describe, expect, it, vi } from 'vitest'
import workspaceRequest, { workspaceActionPath } from '@/api/learningWorkspaceRequest'
import { createTeachingRuntimeApi, agentArtsWorkspaceEndpoint } from '@/api/teachingRuntime'
import request from '@/utils/request'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }))

describe('工作台执行位置', () => {
  it('竞赛页委托任务，普通页保持原路径', () => {
    const path = '/learning/attempts/a1/diagnose'
    expect(workspaceActionPath(path, '/student/chat/agentarts/')).toBe(
      '/agentarts/workspace/runtime/actions/attempts/a1/diagnose',
    )
    expect(workspaceActionPath(path, '/student/plan')).toBe(path)
    expect(workspaceActionPath('/other', '/student/chat/agentarts')).toBe('/other')
  })
  it('检查点辅导和绘图意图走同一代理，保留原请求号', () => {
    vi.stubGlobal('window', { location: { pathname: '/student/chat/agentarts' } })
    try {
      for (const tail of ['attempts/a1/workspace-coaching', 'examples/resolve']) {
        const body = { request_id: 'user-request' }
        workspaceRequest.post('/learning/' + tail, body)
        expect(request.post).toHaveBeenCalledWith('/agentarts/workspace/runtime/actions/' + tail,
          body, expect.objectContaining({ timeout: 125000 }))
      }
    } finally {
      vi.unstubAllGlobals()
    }
  })
  it('按真实回合号从对应入口查询链路', () => {
    createTeachingRuntimeApi(agentArtsWorkspaceEndpoint).trace('turn-1')
    expect(request.get).toHaveBeenCalledWith('/agentarts/workspace/runtime/turns/turn-1/trace')
  })
})
