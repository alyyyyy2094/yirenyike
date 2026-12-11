import { describe, expect, it } from 'vitest'
import {
  agentartsChatRoute, evidenceRoute, homeRoute, knowledgeRoute, planRoute, practicePanelRoute, practiceRoute,
  reviewRoute, ROUTE_NAMES, stuckRoute, STUDENT_AGENTARTS_CHAT, STUDENT_HOME, STUDENT_KNOWLEDGE, STUDENT_PLAN,
  STUDENT_PRACTICE, STUDENT_PRACTICE_PANEL, STUDENT_REVIEW, STUDENT_STUCK,
} from '../paths'

describe('student route paths', () => {
  it('keeps one path per page', () => {
    expect(homeRoute()).toEqual({ path: STUDENT_HOME })
    expect(planRoute()).toEqual({ path: STUDENT_PLAN })
    expect(reviewRoute()).toEqual({ path: STUDENT_REVIEW })
    expect(stuckRoute()).toEqual({ path: STUDENT_STUCK })
    expect(practiceRoute()).toEqual({ path: STUDENT_PRACTICE })
    expect(practicePanelRoute()).toEqual({ path: STUDENT_PRACTICE_PANEL })
    expect(knowledgeRoute()).toEqual({ path: STUDENT_KNOWLEDGE })
    expect(agentartsChatRoute()).toEqual({ path: STUDENT_AGENTARTS_CHAT })
  })

  it('adds query only when provided', () => {
    expect(planRoute({ from_review: '41' })).toEqual({
      path: STUDENT_PLAN, query: { from_review: '41' },
    })
    expect(evidenceRoute({ course_id: '1', topic: '栈' })).toEqual({
      path: '/student/evidence', query: { course_id: '1', topic: '栈' },
    })
  })

  it('keeps route names unique', () => {
    const names = Object.values(ROUTE_NAMES)
    expect(new Set(names).size).toBe(names.length)
  })
})
