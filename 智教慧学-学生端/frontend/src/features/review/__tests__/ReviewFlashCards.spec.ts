import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import type { ReviewItem } from '@/api/consolidation'
import ReviewFlashCards from '../ReviewFlashCards.vue'

function card(overrides: Partial<ReviewItem> = {}): ReviewItem {
  return {
    id: 3,
    target_type: 'card',
    question_id: null,
    kg_node_name: '栈',
    question_stem: null,
    card_meta: {
      description: '后进先出，只在栈顶插入和删除。',
      chapter_path: '第3章 栈和队列',
      source: 'graph',
    },
    interval_days: 1,
    reps: 0,
    ease_factor: 2.5,
    due_date: '2026-12-04',
    last_result: null,
    overdue_days: 0,
    ...overrides,
  }
}

function render(props: Record<string, unknown> = {}) {
  return renderToString(createSSRApp({
    render: () => h(ReviewFlashCards, {
      loading: false,
      items: [card()],
      flippedIds: new Set<number>(),
      gradingId: null,
      focusSet: new Set<string>(),
      ...props,
    }),
  }))
}

it('shows the graph entry hint when no card is due', async () => {
  const html = await render({ items: [] })
  expect(html).toContain('暂无到期的概念卡')
  expect(html).toContain('加入复习')
})

it('renders card faces, flip state and focus highlight', async () => {
  const html = await render({ flippedIds: new Set([3]), focusSet: new Set(['3']) })
  expect(html).toContain('后进先出，只在栈顶插入和删除。')
  expect(html).toContain('第3章 栈和队列')
  expect(html).toMatch(/class="[^"]*\bflash-card\b[^"]*"/)
  expect(html).toMatch(/class="[^"]*\bflipped\b[^"]*"/)
  expect(html).toMatch(/class="[^"]*\bfocus\b[^"]*"/)
  expect(html).toContain('生成时点快照')
})
