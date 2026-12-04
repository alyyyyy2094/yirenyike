import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

function pattern(id: number, node: string, count: number) {
  return {
    course_id: 1,
    kg_id: id,
    node_name: node,
    wrong_question_count: count,
    question_type_counts: { single_choice: count },
    last_recorded_at: '2026-12-04T08:00:00Z',
    summary: `${node} 的错题摘要`,
  }
}

test('错题共性按严重度筛选并支持搜索', async ({ page }) => {
  await mockApi(page, {
    'GET /mistakes/patterns': {
      total_wrong_questions: 5,
      total_patterns: 2,
      items: [pattern(1, '栈', 4), pattern(2, '二叉树', 1)],
      basis: '当前错题',
    },
    'GET /mistake-patterns': { total: 0, items: [] },
  })

  await page.goto('/student/mistakes')
  await expect(page.getByRole('heading', { name: '错题共性' })).toBeVisible()
  await expect(page.getByText('当前错题', { exact: true })).toBeVisible()

  const rows = page.locator('.pattern-row')
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText('栈')

  await page.getByRole('button', { name: /全部 2/ }).click()
  await expect(rows).toHaveCount(2)

  await page.getByRole('searchbox', { name: '搜索知识点' }).fill('栈')
  await expect(page.getByText('找到 1 个')).toBeVisible()
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText('栈')

  await page.getByRole('tab', { name: /共性本/ }).click()
  await expect(page.getByText('还没有记录的共性条目')).toBeVisible()
})
