import { describe, expect, it } from 'vitest'
import { overdueText, reviewItemTitle, stateSourceLabel, stateTypeLabel } from '../stateDetails'
import type { ReviewStateItem } from '@/api/knowledge'

const review = (fields: Partial<ReviewStateItem>): ReviewStateItem => ({
  id: 1, target_type: 'question', due_date: '2026-10-15T00:00:00', overdue_days: 0, ...fields,
})

describe('节点学习状态明细展示映射', () => {
  it('题型码转中文，未知码回退原值', () => {
    expect(stateTypeLabel('single_choice')).toBe('单选')
    expect(stateTypeLabel('Fill_blanks')).toBe('填空')
    expect(stateTypeLabel('operation')).toBe('操作')
    expect(stateTypeLabel('weird')).toBe('weird')
    expect(stateTypeLabel(null)).toBe('')
  })

  it('来源码转中文，未知回退原值', () => {
    expect(stateSourceLabel('chat')).toBe('题目问答')
    expect(stateSourceLabel('insight')).toBe('AI 归纳')
    expect(stateSourceLabel('x')).toBe('x')
  })

  it('复习条目标题：题目用题干、概念卡与知识点用节点名', () => {
    expect(reviewItemTitle(review({ question_stem: '快速排序最坏复杂度？' }), '快速排序'))
      .toBe('快速排序最坏复杂度？')
    expect(reviewItemTitle(review({ question_stem: '   ' }), '快速排序')).toBe('题目复习')
    expect(reviewItemTitle(review({ target_type: 'card', question_stem: null }), '快速排序'))
      .toBe('概念卡 · 快速排序')
    expect(reviewItemTitle(review({ target_type: 'node', question_stem: null }), '哈希表'))
      .toBe('知识点复习 · 哈希表')
  })

  it('到期文案：今天 / 逾期 N 天', () => {
    expect(overdueText(0)).toBe('今天到期')
    expect(overdueText(-3)).toBe('今天到期')
    expect(overdueText(1)).toBe('逾期 1 天')
    expect(overdueText(12.9)).toBe('逾期 12 天')
  })
})
