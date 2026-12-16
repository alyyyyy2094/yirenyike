import { expect, test, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

const runtime = '/learning/workspace/runtime'

async function openOld(page: Page, key: 'partition' | 'search') {
  const { message, result } = samples[key]
  await mockApi(page, {
    [runtime + '/conversations/chat-old']: { id: 'chat-old', title: 'history', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{
      message, revision: 1, snapshot: {
        turn_id: 't1', conversation_id: 'chat-old', revision: 1, status: 'finished',
        artifacts: result.artifacts, result,
      },
    }],
  })
  await page.goto('/student/plan?conversation_id=chat-old')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer).toHaveCount(1, { timeout: 15000 })
  return answer
}

for (const width of [320, 390, 768, 1366]) {
  test('text only history at ' + width + 'px', async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    const answer = await openOld(page, 'partition')
    const expected = samples.partition.result.response_text.slice(0, 8)
    await expect(answer).toContainText(expected)
    const overflow = await answer.evaluate(el => (el as HTMLElement).scrollWidth - (el as HTMLElement).clientWidth)
    expect(overflow).toBeLessThanOrEqual(1)
    await expect(page.locator('.runtime-chat-row textarea')).toBeVisible()
    await expect(page.locator('figure')).toHaveCount(0)
  })
}

test('long history loads without old figures', async ({ page }) => {
  const turns = Array.from({ length: 30 }, (_, index) => ({
    revision: 1,
    message: 'turn ' + index,
    snapshot: {
      turn_id: 't' + index, conversation_id: 'chat-long', course_id: 1, status: 'finished', revision: 1,
      artifacts: samples.partition.result.artifacts, result: samples.partition.result,
    },
  }))
  await mockApi(page, {
    [runtime + '/conversations/chat-long']: { id: 'chat-long', title: 'long', revision: 1, course_id: 1 },
    [runtime + '/turns']: turns,
  })
  await page.goto('/student/plan?conversation_id=chat-long')
  const answers = page.locator('.runtime-chat-message.assistant')
  await expect(answers).toHaveCount(30)
  await expect(page.locator('figure')).toHaveCount(0)
})
