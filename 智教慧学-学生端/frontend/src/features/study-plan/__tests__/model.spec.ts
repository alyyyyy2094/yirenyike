import { describe, expect, it } from 'vitest'
import type { CourseStatusLearner, StudyPlanRead, StudyPlanStep } from '@/api/studyPlan'
import {
  accuracyTrendText, bandForScore, canShowMastery, canShowTrend, categoryCards,
  evidenceCoverageText, evidenceStrengthLabels,
  formatPercent, formatPoints, hasAnyRecords, masteryBandLabels, masteryScore,
  navigationLocation, planNextStepText, planProgressText, planStatusLabels,
  planStepLocation, queryList, quickVerificationAvailable, reviewIdsFromRefs, reviewLocationFromRefs,
  scheduleTone, sectionNavigationLocation, stepReadinessText, stepReasonText, trendTone,
  verificationCoverageText, weeklyMinutesLabel,
} from '../model'

function learner(overrides: Partial<CourseStatusLearner> = {}): CourseStatusLearner {
  return {
    total: 47, verified: 2, in_progress: 1, observed_difficulty: 3,
    pending_verification: 4, unevaluated: 37, answered: 12, correct: 8,
    wrong_total: 4, wrong_recent: 2, recent_answered: 8, recent_correct: 6,
    recent_accuracy: 0.75, previous_answered: 6, previous_correct: 3,
    previous_accuracy: 0.5, accuracy_delta: 0.25,
    open_stuck: 1, active_mistakes: 1,
    review_total: 5, review_due: 2, review_stability: 0.6,
    evidence_coverage: 10, average_mastery: 2.8, mastery_sections: 6,
    evidence_strength: 'weak', has_records: true, ...overrides,
  }
}

function step(overrides: Partial<StudyPlanStep> = {}): StudyPlanStep {
  return {
    id: 11, position: 1, chapter_uid: 'u-6', chapter_name: '第6章 图',
    section_uid: 'u-6.3', section_name: '6.3 图的遍历', capability_id: 'section.6.3',
    action: 'start', stage: 'weak', reason_code: 'weak_evidence',
    reason_text: '本人错题集中在这里。', estimated_minutes: 20,
    status: 'observed_difficulty',
    flags: {
      verified: false, in_progress: false, observed_difficulty: true,
      pending_verification: false, missing_records: false,
    },
    progress: {
      status: 'not_started', verification_status: 'not_started', run_id: null,
      run_status: null, completion_mode: null, independent_passed: 0, required_checks: 2,
    },
    run_id: null, completed: false, available: true, evidence_snapshot: null,
    ...overrides,
  }
}

function plan(overrides: Partial<StudyPlanRead> = {}): StudyPlanRead {
  const first = step()
  return {
    plan_id: 5, status: 'active', plan_version: 2, course_id: 1,
    course_name: '数据结构', goal_text: '', deadline: null, weekly_minutes: 120,
    summary: '', rationale: '', evidence_version: 'sha256:x',
    evidence_captured_at: null, confirmed_at: null, ended_at: null,
    evidence_changed: false,
    steps: [first], progress: { total: 1, completed: 0, in_progress: 0, pending: 1 },
    schedule: {
      remaining_steps: 1, remaining_minutes: 20, weeks_needed: 1,
      estimated_finish_date: '2026-11-23', deadline: null, on_time: null,
      margin_days: null,
      weeks: [{ week: 1, start_date: '2026-11-16', minutes: 20, step_positions: [1], focus: ['6.3 图的遍历'] }],
      note: '未设置期限；按每周 120 分钟预计 1 周完成。',
    },
    this_week: [first], later: [], next_step: first, message: '', plan_version_label: 'study-plan-v1',
    ...overrides,
  }
}

describe('study plan model', () => {
  it('maps category cards in the order used by the page', () => {
    const cards = categoryCards(learner())
    expect(cards.map(card => card.label)).toEqual([
      '已独立验证', '进行中', '观察到困难', '待独立验证', '尚无记录',
    ])
    expect(cards[2].value).toBe(3)
  })

  it('describes plan progress and next step', () => {
    expect(planProgressText(plan())).toBe('0/1 步已完成')
    expect(planNextStepText(plan())).toBe('第6章 图 · 6.3 图的遍历')
    expect(planNextStepText(null)).toContain('先看课程学情')
    expect(planNextStepText(plan({ next_step: null, progress: { total: 1, completed: 1, in_progress: 0, pending: 0 } })))
      .toContain('都已完成独立验证')
  })

  it('builds workspace navigation with plan and section identity', () => {
    const location = navigationLocation(plan(), step())
    expect(location.path).toBe('/student/plan')
    expect(location.query).toMatchObject({
      course_id: '1', plan_id: '5', step_id: '11',
      chapter_uid: 'u-6', section_uid: 'u-6.3', capability_id: 'section.6.3',
    })
    const section = sectionNavigationLocation(1, {
      section_uid: 'u-3.3', chapter_uid: 'u-3', capability_id: 'queue.circular_counter',
    })
    expect(section.query).toMatchObject({
      course_id: '1', chapter_uid: 'u-3', section_uid: 'u-3.3',
      capability_id: 'queue.circular_counter',
    })
  })

  it('explains unavailable and observed difficulty steps', () => {
    expect(stepReadinessText(step({ available: false }))).toContain('需重新生成')
    expect(stepReadinessText(step())).toContain('错题')
    expect(stepReadinessText(step({ progress: { ...step().progress, status: 'in_progress' } })))
      .toContain('继续')
  })

  it('uses snapshot counts in route step reasons', () => {
    const rich = step({
      evidence_snapshot: {
        captured_at: '2026-11-16T08:00:00',
        status: 'observed_difficulty',
        flags: step().flags,
        evidence: {
          review_due: 2, wrong_total: 3, open_stuck: 1, active_mistakes: 0,
        } as never,
      },
    })
    expect(stepReasonText(rich)).toContain('错题 3')
    expect(stepReasonText(rich)).toContain('卡点 1')
    expect(stepReasonText(step({ reason_text: '有到期复习项。' }))).toContain('到期复习')
  })

  it('formats weekly time and record presence', () => {
    expect(weeklyMinutesLabel(120)).toBe('每周约 2 小时')
    expect(weeklyMinutesLabel(45)).toBe('每周 45 分钟')
    expect(hasAnyRecords(learner())).toBe(true)
    expect(hasAnyRecords(learner({
      has_records: false, answered: 0, wrong_total: 0, open_stuck: 0,
      active_mistakes: 0, review_due: 0,
    }))).toBe(false)
  })

  it('explains mastery, evidence strength and coverage without fake precision', () => {
    expect(bandForScore(0.8)).toBe('weak')
    expect(bandForScore(2.1)).toBe('developing')
    expect(bandForScore(3.2)).toBe('solid')
    expect(bandForScore(4.4)).toBe('proficient')
    expect(bandForScore(null)).toBe('untracked')
    expect(masteryBandLabels.solid).toBe('基本掌握')
    expect(evidenceStrengthLabels.insufficient).toBe('证据不足')
    expect(formatPercent(0.756)).toBe('76%')
    expect(formatPercent(null)).toBe('—')
    expect(masteryScore(3.2)).toBe('3.2 / 5')
    expect(masteryScore(null)).toBe('—')
    expect(evidenceCoverageText(learner())).toBe('10/47 节有记录')
    expect(verificationCoverageText(learner())).toBe('2/47 节独立通过')
  })

  it('applies low-sample thresholds to mastery and trend copy', () => {
    expect(canShowMastery(2, false)).toBe(false)
    expect(canShowMastery(3, false)).toBe(true)
    expect(canShowMastery(0, true)).toBe(true)
    expect(canShowTrend(4, 8)).toBe(false)
    expect(canShowTrend(5, 5)).toBe(true)
    expect(accuracyTrendText(0.2, 4, 8)).toBe('样本不足，暂不比较趋势')
    expect(accuracyTrendText(0.2, 5, 5)).toContain('提升 20 个百分点')
  })

  it('extracts review ids and builds section-focused review links', () => {
    expect(reviewIdsFromRefs(['run:x', 'review:9', 'review:10'])).toEqual(['9', '10'])
    expect(reviewLocationFromRefs(['review:9'], '6.3 图的遍历')).toEqual({
      path: '/student/review',
      query: { focus_items: '9', section_name: '6.3 图的遍历' },
    })
    expect(reviewLocationFromRefs([], '6.3 图的遍历')).toEqual({
      path: '/student/review',
      query: { section_name: '6.3 图的遍历' },
    })
  })

  it('routes review plan steps to the review page with stable ids', () => {
    const reviewStep = step({
      action: 'review',
      evidence_snapshot: { evidence: { refs: ['review:9', 'review:10'] } } as any,
    })
    expect(planStepLocation(plan(), reviewStep)).toEqual({
      path: '/student/review',
      query: { focus_items: '9,10', section_name: '6.3 图的遍历' },
    })
    expect(planStepLocation(plan(), step()).path).toBe('/student/plan')
  })

  it('parses comma-separated focus queries', () => {
    expect(queryList('9, 10,,11')).toEqual(['9', '10', '11'])
    expect(queryList(['9,10', '11'])).toEqual(['9', '10', '11'])
    expect(queryList(undefined)).toEqual([])
  })

  it('opens quick verification for every usable route step', () => {
    expect(quickVerificationAvailable(step({ section_name: '3.3 循环队列' }))).toBe(true)
    expect(quickVerificationAvailable(step({ section_name: '6.3 图的遍历' }))).toBe(true)
    expect(quickVerificationAvailable(step({ section_name: '8.3 快速排序' }))).toBe(true)
    expect(quickVerificationAvailable(step({ section_name: '1.1 数据项' }))).toBe(true)
    expect(quickVerificationAvailable(step({ section_name: '6.3 图的遍历', completed: true }))).toBe(false)
    expect(quickVerificationAvailable(step({ section_name: '6.3 图的遍历', available: false }))).toBe(false)
  })

  it('explains trend and schedule without overclaiming', () => {
    expect(formatPoints(0.25)).toBe('较上一时段提升 25 个百分点')
    expect(formatPoints(-0.1)).toBe('较上一时段下降 10 个百分点')
    expect(formatPoints(0.004)).toBe('与上一时段持平')
    expect(formatPoints(null)).toBe('暂无对比')
    expect(trendTone(0.25)).toBe('green')
    expect(trendTone(-0.1)).toBe('orange')
    expect(scheduleTone(true)).toBe('green')
    expect(scheduleTone(false)).toBe('orange')
    expect(scheduleTone(null)).toBe('muted')
    expect(planStatusLabels.ended).toBe('已结束')
  })
})
