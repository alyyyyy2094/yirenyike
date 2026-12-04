import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import type { ReviewItem } from '@/api/consolidation'
import ReviewDuePanel from '../ReviewDuePanel.vue'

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
    overdue_days: 31,
    ...overrides,
  }
}

function render(props: Record<string, unknown> = {}) {
  return renderToString(createSSRApp({
    render: () => h(ReviewDuePanel, {
      loading: false,
      practiceDueTotal: 1,
      urgentItems: [item()],
      weekItems: [],
      recentItems: [],
      matchCount: 1,
      visibleDueItems: [item()],
      remainingDue: 0,
      dueFilter: 'urgent',
      dueSearch: '',
      gradingId: null,
      focusSet: new Set<string>(),
      ...props,
    }),
  }))
}

it('shows the empty state when nothing is due', async () => {
  const html = await render({
    practiceDueTotal: 0, urgentItems: [], matchCount: 0, visibleDueItems: [],
  })
  expect(html).toContain('今天没有到期的题目复习')
  expect(html).toContain('到期项')
})

it('renders due rows, focus highlight and remaining counter', async () => {
  const html = await render({
    practiceDueTotal: 14,
    visibleDueItems: [item({ id: 7 })],
    remainingDue: 13,
    focusSet: new Set(['7']),
  })
  expect(html).toContain('栈的特点是什么？')
  expect(html).toContain('隔 2 天 · 首轮 · 逾期 31 天')
  expect(html).toMatch(/class="[^"]*\bdue-row\b[^"]*"/)
  expect(html).toMatch(/class="[^"]*\bfocus\b[^"]*"/)
  expect(html).toContain('显示更多（剩余 13）')
  expect(html).toContain('30+ 天')
})

it('shows search result count and empty search state', async () => {
  const html = await render({ dueSearch: '队列', matchCount: 0, visibleDueItems: [] })
  expect(html).toContain('找到 0 项')
  expect(html).toContain('没有匹配的复习项')
})
