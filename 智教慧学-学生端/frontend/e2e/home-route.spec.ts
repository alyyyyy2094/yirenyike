import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

test('登录后从首页进入课程路线', async ({ page }) => {
  await mockApi(page)
  await page.goto('/student/home')

  await expect(page.getByText('我的书桌').first()).toBeVisible()
  await expect(page.getByText('数据结构').first()).toBeVisible()

  await page.getByRole('link', { name: '学习路线', exact: true }).click()
  await expect(page).toHaveURL(/\/student\/route/)
  await expect(
    page.getByRole('heading', { name: '学习路线', exact: true, level: 1 }),
  ).toBeVisible()
})

test('学生可以从 404 页返回学习首页', async ({ page }) => {
  await mockApi(page)
  await page.goto('/student/nonexistent-page')
  await page.getByRole('link', { name: '返回学习首页', exact: true }).click()
  await expect(page).toHaveURL(/\/student\/home$/)
  await expect(page.getByText('我的书桌').first()).toBeVisible()
})
