import { describe, expect, it } from 'vitest'
import type { ReviewItem } from '@/api/consolidation'
import {
  DUE_PAGE_SIZE, defaultDueFilter, dueBucket, filterDueItems, focusItemLimit, focusReviewIds,
  forecastBarHeight, forecastMaxCount, forecastTotal, groupDueItems, isRecallItem,
  partitionReviewItems, reviewGradeLabel, reviewGradeSuccessMessage, reviewItemBadge,
  reviewItemMeta, reviewItemTitle, reviewPracticeLocation, shouldRenewReviewGradeRequest,
  studySwapLabel,
} from '../model'

function item(overrides: Partial<ReviewItem> = {}): ReviewItem {
  return {
    id: 1,
    target_type: 'question',
    question_id: 11,
    kg_node_name: '栈',
    question_stem: '栈的特点是什么？',
    card_meta: null,
    interval_days: 2,
    reps: 0,
    ease_factor: 2.5,
    due_date: '2026-12-04',
    last_result: null,
    overdue_days: 0,
    ...overrides,
  }
}

describe('review partition', () => {
  it('splits practice, normal cards and independent recall cards', () => {
    const recall = item({
      id: 4, target_type: 'card', question_id: null, question_stem: null,
      card_meta: { description: null, chapter_path: null, source: null, kind: 'learning_recall' },
    })
    const methodRecall = item({
      id: 5, target_type: 'card', question_id: null, question_stem: null,
      card_meta: { description: null, chapter_path: null, source: null, kind: 'method_recall' },
    })
    const card = item({
      id: 3, target_type: 'card', question_id: null, question_stem: null,
      card_meta: { description: '后进先出', chapter_path: null, source: null },
    })
    const node = item({ id: 2, target_type: 'node', question_id: null, question_stem: null })

    const result = partitionReviewItems([item(), node, card, recall, methodRecall])

    expect(result.practice.map(i => i.id)).toEqual([1, 2])
    expect(result.cards.map(i => i.id)).toEqual([3])
    expect(result.recalls.map(i => i.id)).toEqual([4, 5])
    expect(isRecallItem(card)).toBe(false)
    expect(isRecallItem(methodRecall)).toBe(true)
  })
})

describe('review due buckets', () => {
  it('uses 30 and 7 day thresholds and keeps item order', () => {
    expect(dueBucket(item({ overdue_days: 0 }))).toBe('recent')
    expect(dueBucket(item({ overdue_days: 6 }))).toBe('recent')
    expect(dueBucket(item({ overdue_days: 7 }))).toBe('week')
    expect(dueBucket(item({ overdue_days: 29 }))).toBe('week')
    expect(dueBucket(item({ overdue_days: 30 }))).toBe('urgent')

    const group = groupDueItems([
      item({ id: 1, overdue_days: 31 }),
      item({ id: 2, overdue_days: 8 }),
      item({ id: 3, overdue_days: 1 }),
      item({ id: 4, overdue_days: 40 }),
    ])
    expect(group.urgent.map(i => i.id)).toEqual([1, 4])
    expect(group.week.map(i => i.id)).toEqual([2])
    expect(group.recent.map(i => i.id)).toEqual([3])
  })

  it('starts from the most urgent non-empty bucket', () => {
    expect(defaultDueFilter([])).toBe('all')
    expect(defaultDueFilter([item({ overdue_days: 0 })])).toBe('recent')
    expect(defaultDueFilter([item({ overdue_days: 0 }), item({ overdue_days: 10 })])).toBe('week')
    expect(defaultDueFilter([item({ overdue_days: 10 }), item({ overdue_days: 30 })])).toBe('urgent')
  })

  it('searches titles and node names before applying the bucket filter', () => {
    const rows = [
      item({ id: 1, question_stem: '二叉树的中序遍历', kg_node_name: '二叉树', overdue_days: 31 }),
      item({ id: 2, question_stem: '栈的入栈顺序', kg_node_name: '栈', overdue_days: 1 }),
    ]
    expect(filterDueItems(rows, 'urgent', '中序').map(i => i.id)).toEqual([1])
    expect(filterDueItems(rows, 'urgent', '栈').map(i => i.id)).toEqual([2])
    expect(filterDueItems(rows, 'recent', '').map(i => i.id)).toEqual([2])
    expect(filterDueItems(rows, 'all', '').map(i => i.id)).toEqual([1, 2])
  })
})

describe('review focus', () => {
  const rows = [
    item({ id: 10, kg_node_name: '6.3 图的遍历' }),
    item({ id: 11, kg_node_name: '图的遍历：BFS' }),
    item({ id: 12, kg_node_name: '6.4 最小生成树' }),
  ]

  it('prefers explicit focus ids from the route', () => {
    expect([...focusReviewIds(rows, ['12', '99'], '')]).toEqual(['12', '99'])
  })

  it('matches section name by equality, inclusion or section code', () => {
    expect([...focusReviewIds(rows, [], '6.3 图的遍历')]).toEqual(['10'])
    expect([...focusReviewIds(rows, [], '图的遍历')]).toEqual(['10', '11'])
    expect([...focusReviewIds(rows, [], '6.4 最小生成树')]).toEqual(['12'])
    expect(focusReviewIds(rows, [], '').size).toBe(0)
  })

  it('expands at least to the focused item and keeps the default page otherwise', () => {
    const items = Array.from({ length: 20 }, (_, index) => item({ id: index + 1 }))
    expect(focusItemLimit(items, new Set())).toBe(DUE_PAGE_SIZE)
    expect(focusItemLimit(items, new Set(['15']))).toBe(15)
    expect(focusItemLimit(items, new Set(['2']))).toBe(DUE_PAGE_SIZE)
  })
})

describe('review presentation', () => {
  it('labels questions, nodes and cards', () => {
    expect(reviewItemTitle(item())).toBe('栈的特点是什么？')
    expect(reviewItemTitle(item({ question_stem: null }))).toBe('题目 #11')
    expect(reviewItemTitle(item({ target_type: 'node', question_id: null, question_stem: null }))).toBe('栈')
    expect(reviewItemTitle(item({ target_type: 'node', kg_node_name: null }))).toBe('未知知识点')
    expect(reviewItemBadge(item())).toBe('题')
    expect(reviewItemBadge(item({ target_type: 'node' }))).toBe('知识点')
    expect(reviewItemBadge(item({ target_type: 'card' }))).toBe('概念卡')
  })

  it('renders round and overdue metadata', () => {
    expect(reviewItemMeta(item())).toBe('隔 2 天 · 首轮')
    expect(reviewItemMeta(item({ reps: 2, overdue_days: 3 }))).toBe('隔 2 天 · 第 3 轮 · 逾期 3 天')
  })

  it('maps rating labels and retry status rules', () => {
    expect(reviewGradeLabel('forget')).toBe('忘了')
    expect(reviewGradeLabel('hard')).toBe('费劲')
    expect(reviewGradeLabel('good')).toBe('顺利')
    expect(reviewGradeSuccessMessage('forget')).toContain('明天重来')
    expect(reviewGradeSuccessMessage('good')).toContain('已排入下一间隔')
    expect(shouldRenewReviewGradeRequest(400)).toBe(true)
    expect(shouldRenewReviewGradeRequest(422)).toBe(true)
    expect(shouldRenewReviewGradeRequest(409)).toBe(false)
    expect(shouldRenewReviewGradeRequest(undefined)).toBe(false)
  })

  it('builds practice locations and study swap labels', () => {
    expect(reviewPracticeLocation(item())).toEqual({
      path: '/student/practice/panel', query: { questionId: '11' },
    })
    expect(reviewPracticeLocation(item({ target_type: 'node', question_id: null }))).toEqual({
      path: '/student/practice', query: { kg_node_name: '栈' },
    })
    expect(reviewPracticeLocation(item({ target_type: 'node', question_id: null, kg_node_name: null }))).toBeNull()
    expect(studySwapLabel(item())).toContain('带入学习任务')
    expect(studySwapLabel(item({ target_type: 'node' }))).toContain('同类题')
  })
})

describe('review forecast', () => {
  const days = [{ date: '2026-12-05', count: 0 }, { date: '2026-12-06', count: 4 }]

  it('totals, peaks and keeps a visible bar for empty days', () => {
    expect(forecastTotal(days)).toBe(4)
    expect(forecastMaxCount(days)).toBe(4)
    expect(forecastBarHeight(4, 4)).toBe('100%')
    expect(forecastBarHeight(0, 4)).toBe('5%')
    expect(forecastBarHeight(1, 20)).toBe('16%')
    expect(forecastMaxCount([])).toBe(1)
  })
})
