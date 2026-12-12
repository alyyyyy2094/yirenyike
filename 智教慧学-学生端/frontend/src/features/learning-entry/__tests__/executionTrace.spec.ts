import { describe, expect, it, vi } from 'vitest'
import { workspaceActionPath } from '@/api/learningRuns'
import { createTeachingRuntimeApi, agentArtsWorkspaceEndpoint } from '@/api/teachingRuntime'
import request from '@/utils/request'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }))

describe('工作台执行位置', () => {
  it('竞赛页委托任务，普通页保持原路径', () => {
    const path = '/learning/attempts/a1/diagnose'
    expect(workspaceActionPath(path, '/student/chat/agentarts/')).toBe(
      '/agentarts/workspace/runtime/actions/attempts/a1/diagnose',
    )
    expect(workspaceActionPath(path, '/student/plan')).toBe(path)
    expect(workspaceActionPath('/other', '/student/chat/agentarts')).toBe('/other')
  })
  it('按真实回合号从对应入口查询链路', () => {
    createTeachingRuntimeApi(agentArtsWorkspaceEndpoint).trace('turn-1')
    expect(request.get).toHaveBeenCalledWith('/agentarts/workspace/runtime/turns/turn-1/trace')
  })
})
