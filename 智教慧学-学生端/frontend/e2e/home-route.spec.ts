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

test('两位数月份标签不能撑宽日期格', async ({ page }) => {
  const days = Array.from({ length: 182 }, (_, i) => ({
    date: new Date(Date.UTC(2026, 5, 15 + i)).toISOString().slice(0, 10), answered: 6, correct: 6,
  }))
  await mockApi(page, { '/learning/calendar': { days, today: days[181].date, streak: 182 } })
  await page.goto('/student/home')
  await expect(page.locator('.calendar .cell')).toHaveCount(182)
  for (const width of [1366, 390]) {
    await page.setViewportSize({ width, height: 768 })
    const gaps = await page.locator('.calendar .cell:first-of-type').evaluateAll(cells => {
      const rects = cells.map(e => e.getBoundingClientRect()).filter(r => r.width)
      return rects.slice(1).map((r, i) => r.left - rects[i].right)
    })
    expect(gaps.length).toBe(width === 390 ? 12 : 25)
    expect(Math.min(...gaps)).toBeGreaterThan(1)
  }
})
