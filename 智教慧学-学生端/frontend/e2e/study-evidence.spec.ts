import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

test('课程学情与学习档案页面可打开', async ({ page }) => {
  await mockApi(page)
  await page.goto('/student/study')

  await expect(page.getByRole('heading', { name: '课程学情' })).toBeVisible()
  await page.getByRole('link', { name: '学习档案' }).click()
  await expect(page).toHaveURL(/\/student\/evidence/)
  await expect(page.getByRole('heading', { name: '学习档案' })).toBeVisible()
})
