import { describe, expect, it } from 'vitest'
import { planTaskRoute, reviewTaskRoute } from '../learningSourceRoutes'

describe('复习/计划来源入口', () => {
  it('只带来源id，不携带课程、专题或完成结论', () => {
    expect(reviewTaskRoute(41)).toEqual({ path: '/student/plan', query: { from_review: '41' } })
    expect(planTaskRoute(7)).toEqual({ path: '/student/plan', query: { from_plan: '7' } })
  })
})
