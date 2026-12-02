import { describe, expect, it } from 'vitest'
import { operationTaskRoute, planTaskRoute, reviewTaskRoute } from '../learningSourceRoutes'

describe('复习/操作/计划来源入口', () => {
  it('只带来源id，不携带课程、专题或完成结论', () => {
    expect(reviewTaskRoute(41)).toEqual({ path: '/student/plan', query: { from_review: '41' } })
    expect(operationTaskRoute(901)).toEqual({ path: '/student/plan', query: { from_operation: '901' } })
    expect(planTaskRoute(7)).toEqual({ path: '/student/plan', query: { from_plan: '7' } })
  })
})
