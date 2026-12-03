import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

test('正式学习任务工作台可进入并显示空态', async ({ page }) => {
  await mockApi(page)
  await page.goto('/student/plan')

  await expect(page).toHaveURL(/\/student\/plan/)
  await expect(page.getByRole('heading', { name: '学习工作台' }).first()).toBeVisible()
  await expect(page.getByText('从一个问题或学习目标开始')).toBeVisible()
})
