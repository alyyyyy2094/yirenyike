import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

test('正式学习任务工作台可进入并显示空态', async ({ page }) => {
  await mockApi(page)
  await page.goto('/student/plan')

  await expect(page).toHaveURL(/\/student\/plan/)
  await expect(page.getByRole('heading', { name: '学习工作台' }).first()).toBeVisible()
  await expect(page.getByText('从一个问题或学习目标开始')).toBeVisible()
})

for (const width of [390, 1366]) {
  test(`学习工作台标题、输入框和工具对齐（${width}px）`, async ({ page }) => {
    await page.setViewportSize({ width, height: 768 })
    await mockApi(page)
    await page.goto('/student/plan')
    await expect(page.getByText('看图解示例')).toHaveCount(0)
    const tools = page.locator('.runtime-chat-tools')
    await expect(tools.getByText('添加图或表')).toBeVisible()
    const bounds = await page.locator('.conversation-heading-inner, .runtime-chat-row, .runtime-chat-tools')
      .evaluateAll(items => items.map(el => [el.getBoundingClientRect().left, el.getBoundingClientRect().right]))
    expect(bounds).toHaveLength(3)
    for (const [left, right] of bounds) {
      expect(Math.abs(left - bounds[0][0])).toBeLessThan(1)
      expect(Math.abs(right - bounds[0][1])).toBeLessThan(1)
      expect(right).toBeLessThanOrEqual(width)
    }
    const buttons = await tools.locator(':scope > .runtime-tool, :scope > .runtime-tool-trigger')
      .evaluateAll(items => items.map(el => [el.offsetHeight, el.offsetTop]))
    expect(buttons).toHaveLength(3)
    expect(buttons.every(([height, top]) => height === 30 && top === buttons[0][1])).toBe(true)
  })
}
