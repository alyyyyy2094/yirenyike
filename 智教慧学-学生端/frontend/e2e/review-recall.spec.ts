import { expect, test } from '@playwright/test'
import { json, mockApi } from './mockApi'

const item = {
  id: 1,
  target_type: 'node',
  question_id: null,
  kg_node_name: '栈',
  question_stem: null,
  card_meta: null,
  interval_days: 1,
  reps: 0,
  ease_factor: 2.5,
  due_date: '2026-12-03',
  last_result: null,
  overdue_days: 0,
}

test('复习先回忆、再核对、最后自评', async ({ page }) => {
  await mockApi(page, {
    'GET /review/due': { items: [item], total: 1 },
    'GET /review/forecast': [],
    'GET /review/1/study': route => {
      const reveal = new URL(route.request().url()).searchParams.get('reveal') === 'true'
      return route.fulfill({
        json: reveal
          ? {
              item_id: 1,
              stage: 'check',
              due_date: '2026-12-03',
              prompt: '栈的特点是什么？',
              reference: { text: '后进先出（LIFO）。', explanation: '只在栈顶插入和删除。' },
            }
          : {
              item_id: 1,
              stage: 'recall',
              due_date: '2026-12-03',
              prompt: '栈的特点是什么？',
              reference: null,
            },
      })
    },
    'POST /review/1/grade': json({ ...item, reps: 1, interval_days: 2 }),
  })

  await page.goto('/student/review')
  await expect(page.getByRole('heading', { name: '今日复习' })).toBeVisible()
  await page.getByRole('button', { name: '先回忆' }).first().click()

  await expect(page.getByText('栈的特点是什么？')).toBeVisible()
  await page.getByRole('button', { name: '显示参考内容' }).click()
  await expect(page.getByText('参考内容：')).toBeVisible()

  const graded = page.waitForResponse(response =>
    response.url().includes('/api/review/1/grade') && response.request().method() === 'POST',
  )
  await page.getByRole('dialog', { name: '先回忆：栈' }).getByRole('button', { name: '顺利' }).click()
  await graded
  await expect(page.getByText('「顺利」已记录')).toBeVisible()
})
