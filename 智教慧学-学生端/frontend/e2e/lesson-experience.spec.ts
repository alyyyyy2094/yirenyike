import { expect, test, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

const runtime = '/learning/workspace/runtime'

async function openLesson(page: Page, key: string, extra: Record<string, unknown> = {}) {
  const { message, result } = (samples as any)[key] as {
    message: string
    result: { artifacts: unknown[]; [key: string]: unknown }
  }
  await mockApi(page, {
    [runtime + '/conversations/chat-experience']: { id: 'chat-experience', title: '体验验收', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{ message, revision: 1, snapshot: {
      turn_id: 't1', conversation_id: 'chat-experience', revision: 1, status: 'finished',
      artifacts: result.artifacts, result,
    } }],
    ...extra,
  })
  await page.goto('/student/plan?conversation_id=chat-experience')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer).toHaveCount(1)
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
  })
  return answer
}

function noHorizontalOverflow(locator: ReturnType<Page['locator']>) {
  return locator.evaluate(el => (el as HTMLElement).scrollWidth - (el as HTMLElement).clientWidth)
}

for (const width of [320, 390, 768, 1366]) {
  test(`教学视图在 ${width}px 无横向溢出且输入框不被遮挡`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    const answer = await openLesson(page, 'search')
    const fig = answer.locator('figure.steps-lesson')
    await expect(fig).toBeVisible()
    expect(await noHorizontalOverflow(answer)).toBeLessThanOrEqual(1)
    expect(await noHorizontalOverflow(fig)).toBeLessThanOrEqual(1)
    const input = page.locator('.runtime-chat-row textarea')
    await expect(input).toBeVisible()
    const hit = await input.evaluate(el => {
      const box = el.getBoundingClientRect()
      const target = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)
      return !!target?.closest('textarea, .runtime-chat-row')
    })
    expect(hit).toBe(true)
  })
}

test('200% 缩放后教学视图仍可读且不横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  const answer = await openLesson(page, 'search')
  await page.evaluate(() => { document.documentElement.style.zoom = '200%' })
  const fig = answer.locator('figure.steps-lesson')
  await expect(fig).toBeVisible()
  expect(await noHorizontalOverflow(fig)).toBeLessThanOrEqual(1)
  await expect(fig.getByLabel('折半查找目标值')).toBeVisible()
  await expect(fig.getByRole('button', { name: '应用并生成新版本' })).toBeVisible()
})

test('深浅色主题切换后教学视图保持可见', async ({ page }) => {
  const answer = await openLesson(page, 'partition')
  const fig = answer.getByLabel('快排一趟划分')
  await expect(fig).toBeVisible()
  await page.getByRole('button', { name: '深色主题' }).click()
  await expect(fig).toBeVisible()
  expect(await noHorizontalOverflow(fig)).toBeLessThanOrEqual(1)
  await page.getByRole('button', { name: '浅色主题' }).click()
  await expect(fig).toBeVisible()
})

test('弱动效偏好关闭教学视图过渡', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const answer = await openLesson(page, 'partition')
  const piece = answer.getByLabel('快排一趟划分').locator('.piece').first()
  await expect(piece).toBeVisible()
  const duration = await piece.evaluate(el => getComputedStyle(el).transitionDuration)
  expect(Number.parseFloat(duration)).toBeLessThan(0.001)
})

test('键盘可操作演示进度与值顺序', async ({ page }) => {
  const answer = await openLesson(page, 'bubble')
  const fig = answer.locator('figure.steps-lesson')
  const progress = fig.getByLabel('演示进度')
  await progress.focus()
  await progress.press('ArrowRight')
  await expect(fig.getByLabel('演示进度')).toHaveValue('1')
  const list = fig.getByRole('list', { name: 'bubble_sort 数值或插入序列' })
  const first = list.getByRole('listitem').first()
  await first.focus()
  await first.press('ArrowRight')
  await expect(fig.getByText('本地预览（未提交）')).toBeVisible()
  await expect(list.getByRole('listitem').first()).toContainText('1')
})

test('长会话 30 条含图回复可加载且不自动播放', async ({ page }) => {
  const turns = Array.from({ length: 30 }, (_, index) => ({
    revision: 1,
    message: `第 ${index + 1} 次提问`,
    snapshot: {
      turn_id: `t${index}`, conversation_id: 'chat-long', course_id: 1, status: 'finished', revision: 1,
      artifacts: samples.partition.result.artifacts, result: samples.partition.result,
    },
  }))
  await mockApi(page, {
    [runtime + '/conversations/chat-long']: { id: 'chat-long', title: '长会话', revision: 1, course_id: 1 },
    [runtime + '/turns']: turns,
  })
  const started = Date.now()
  await page.goto('/student/plan?conversation_id=chat-long')
  const answers = page.locator('.runtime-chat-message.assistant')
  await expect(answers).toHaveCount(30)
  expect(Date.now() - started).toBeLessThan(15_000)
  await expect(page.getByRole('button', { name: '暂停' })).toHaveCount(0)
  const last = answers.last()
  await last.scrollIntoViewIfNeeded()
  await expect(last.getByLabel('快排一趟划分')).toBeVisible()
})

test('30 次局部操作的 p95 可见反馈低于 100ms', async ({ page }) => {
  const answer = await openLesson(page, 'partition')
  const fig = answer.getByLabel('快排一趟划分')
  const times = await fig.evaluate(async el => {
    const range = el.querySelector('[aria-label="演示进度"]') as HTMLInputElement | null
    if (!range) return []
    const values: number[] = []
    const max = Number(range.max)
    for (let index = 0; index < 30; index += 1) {
      const start = performance.now()
      range.value = String(index % (max + 1))
      range.dispatchEvent(new Event('input', { bubbles: true }))
      await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
      values.push(performance.now() - start)
    }
    return values
  })
  expect(times).toHaveLength(30)
  const sorted = [...times].sort((a, b) => a - b)
  const p95 = sorted[Math.ceil(sorted.length * 0.95) - 1]!
  expect(p95).toBeLessThan(100)
})

test.describe('触屏', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })

  test('触屏点按演示、模式切换和数值顺序', async ({ page }) => {
    const answer = await openLesson(page, 'bubble')
    const fig = answer.locator('figure.steps-lesson')
    await fig.getByLabel('下一步').tap()
    await expect(fig.locator('.array-cell').first()).toContainText('1')
    await expect(fig.getByRole('button', { name: '自由探索' })).toBeVisible()
    await fig.getByRole('button', { name: '回到讲解', exact: true }).tap()
    await expect(fig.getByRole('button', { name: '跟随讲解' })).toBeVisible()
    await fig.getByRole('button', { name: '后移第 1 项' }).tap()
    await expect(fig.getByText('本地预览（未提交）')).toBeVisible()
  })
})
