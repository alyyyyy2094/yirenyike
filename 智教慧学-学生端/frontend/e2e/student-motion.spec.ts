import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

test('浏览器弱动效偏好即时生效且刷新后保留', async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/student/preferences')
  const html = page.locator('html')
  await expect(html).toHaveAttribute('data-quiet', '')
  await page.getByText('完整动效', { exact: true }).click()
  await expect(html).not.toHaveAttribute('data-quiet', '')
  await page.reload()
  await expect(page.getByRole('radio', { name: '完整动效' })).toBeChecked()
  await page.getByRole('link', { name: '首页', exact: true }).click()
  await expect(page.locator('.plate img')).toHaveCSS('animation-duration', '0.48s')
  await page.getByRole('link', { name: '偏好设置' }).click()
  await page.getByText('关闭动效', { exact: true }).click()
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await expect(html).toHaveAttribute('data-quiet', '')
  await page.getByText('跟随系统', { exact: true }).click()
  await expect(html).not.toHaveAttribute('data-quiet', '')
})

test('移动端方法演示支持单步、变速、重播与暂停', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const method = { method: 'stack', section_code: '3', label: '栈', diagram: 'timeline' }
  const events = ['入栈', '查看栈顶', '出栈'].map((label, value) => ({ label, value }))
  await mockApi(page, {
    '/learning/methods': { methods: [method] },
    '/learning/methods/stack': {
      ...method, diagram_type: 'timeline', boundary_cases: [],
      steps: events.map(item => ({ action: item.label })), diagram: { kind: 'timeline', events },
    },
  })
  await page.goto('/student/methods')
  const action = (name: string) => page.getByRole('button', { name, exact: true })
  await action('下一步').click()
  await expect(page.locator('.timeline .active')).toContainText('查看栈顶')
  await page.getByLabel('播放速度').selectOption('2')
  await action('播放').click()
  await action('重播').click()
  await action('暂停').click()
  await expect(page.locator('.timeline .active')).toContainText('入栈')
  const layout = page.locator('.method-gallery')
  expect(await layout.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
})

test('切换主导航和页签只移动选中装饰层', async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/student/home')
  await expect(page.locator('.desk')).toBeVisible()
  await page.evaluate(() => {
    const original = Element.prototype.animate
    Element.prototype.animate = function (frames, options) {
      if (typeof options === 'object' && options.pseudoElement === '::after') {
        this.setAttribute('data-indicator-tested', 'true')
      }
      return original.call(this, frames, options)
    }
  })
  await page.getByRole('link', { name: '题目练习', exact: true }).click()
  await expect(page.locator('.desktop-rail .nav-item.active')).toHaveAttribute('data-indicator-tested', 'true')
  await page.getByRole('button', { name: '做题记录', exact: true }).click()
  await expect(page.locator('.course-tab.active')).toHaveAttribute('data-indicator-tested', 'true')
})
