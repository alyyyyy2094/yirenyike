import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import type { ReviewItem, ReviewStudy } from '@/api/consolidation'
import ReviewStudyDialog from '../ReviewStudyDialog.vue'

const item: ReviewItem = {
  id: 1,
  target_type: 'node',
  question_id: null,
  kg_node_name: '栈',
  question_stem: null,
  card_meta: null,
  interval_days: 1,
  reps: 0,
  ease_factor: 2.5,
  due_date: '2026-12-04',
  last_result: null,
  overdue_days: 0,
}

const recall: ReviewStudy = {
  item_id: 1,
  stage: 'recall',
  due_date: '2026-12-04',
  prompt: '栈的特点是什么？',
  reference: null,
}

async function render(props: Record<string, unknown> = {}) {
  const context = { teleports: {} as Record<string, string> }
  const html = await renderToString(createSSRApp({
    render: () => h(ReviewStudyDialog, {
      open: true,
      item,
      study: recall,
      loading: false,
      error: '',
      reveal: false,
      gradingId: null,
      ...props,
    }),
  }), context as any)
  return html + Object.values(context.teleports).join('')
}

it('renders the recall step with a focused dialog label', async () => {
  const html = await render()
  expect(html).toContain('aria-label="先回忆：栈"')
  expect(html).toContain('栈的特点是什么？')
  expect(html).toContain('显示参考内容')
  expect(html).toContain('先不看了')
})

it('renders reference content and three rating buttons after reveal', async () => {
  const html = await render({
    study: {
      ...recall,
      stage: 'check',
      reference: { text: '后进先出（LIFO）。', explanation: '只在栈顶插入和删除。' },
    },
    reveal: true,
  })
  expect(html).toContain('参考内容：')
  expect(html).toContain('只在栈顶插入和删除。')
  expect(html).toContain('忘了')
  expect(html).toContain('费劲')
  expect(html).toContain('顺利')
})

it('explains an unavailable reference without faking a grade', async () => {
  const html = await render({ study: { ...recall, stage: 'reference_unavailable' } })
  expect(html).toContain('暂无可用参考内容')
  expect(html).toContain('不会因此伪造掌握度或完成记录')
})

it('renders the load error and does not mount when closed', async () => {
  const errorHtml = await render({ error: '复习内容读取失败，请重试' })
  expect(errorHtml).toContain('复习内容读取失败，请重试')
  expect(errorHtml).toContain('重新读取')

  const closed = await render({ open: false })
  expect(closed).not.toContain('study-card')
})
