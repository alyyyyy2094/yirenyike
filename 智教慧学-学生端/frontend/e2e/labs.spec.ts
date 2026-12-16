import { test, expect, type Locator, type Page } from '@playwright/test'
import { mockApi, json } from './mockApi'

const runtime = '/learning/workspace/runtime'

const TEXT = '看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。'
const ANCHOR = '看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。'

function generatedArtifact(anchor = ANCHOR) {
  return {
    artifact_id: 'gv-1', type: 'generated_visual', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: {
      schema_version: 'generated-visual.v1', title: '动手试试：用 ababa 推 next 数组',
      kind: 'interaction', height: 320, default_open: true, anchor_quote: anchor,
      illustrative: false,
      html: '<style>.row{display:flex}</style><div class="row">ababa</div><script>document.body.dataset.ready="1"</script>',
    },
  }
}

function lesson(answer: string, artifactId = 'gv-1') {
  return {
    version: 1, after: Array.from(answer).length, length: Array.from(answer).length,
    visuals: [{
      kind: 'generated', artifact_id: artifactId, title: '动手试试：用 ababa 推 next 数组',
      height: 320, default_open: true, anchor_quote: ANCHOR, illustrative: false,
    }],
  }
}

function snapshot(answer = TEXT, artifact = generatedArtifact()) {
  return {
    conversation_id: 'chat-selection', turn_id: 'turn-1', course_id: 1, status: 'finished',
    revision: 1, generation: 0, execution_id: 'exec-1', wait: null,
    artifacts: artifact ? [artifact] : [], last_event_seq: 1, event_floor: 0, error: null,
    result: {
      response_text: answer, text: answer, artifacts: artifact ? [artifact] : [],
      render_hints: { lesson: lesson(answer), generated_visual_enabled: true },
    },
    cancel_requested: false, created_at: null, updated_at: null,
    teaching_state_version: 0, strategy: null, hypotheses: [], budget: {}, expert_calls: [],
  }
}

async function dragRange(page: Page, sentence: Locator, release = true) {
  await sentence.scrollIntoViewIfNeeded()
  const bounds = await sentence.evaluate(el => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const rects = range.getClientRects()
    const first = rects[0]
    const last = rects[rects.length - 1]
    return [first.left + 1, first.top + first.height / 2, last.right - 1, last.top + last.height / 2]
  })
  await page.mouse.move(bounds[0], bounds[1])
  await page.mouse.down()
  await page.mouse.move(bounds[2], bounds[3], { steps: 12 })
  if (release) await page.mouse.up()
}

test('实验室入口已移除且正文不再自动插入固定动手试试', async ({ page }) => {
  await mockApi(page, {
    [runtime + '/conversations/chat-lab']: { id: 'chat-lab', title: '查找', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{
      message: '怎样查找？', revision: 1,
      snapshot: {
        turn_id: 't-lab', conversation_id: 'chat-lab', course_id: 1, revision: 1,
        status: 'finished', artifacts: [], result: { response_text: '二分查找依赖有序区间。\n\n复杂度增长与代码跟踪适合动手试试。' },
      },
    }],
  })
  await page.goto('/student/plan?conversation_id=chat-lab')
  await expect(page.getByRole('button', { name: '实验室', exact: true })).toHaveCount(0)
  await expect(page.locator('.runtime-chat-message.assistant').getByRole('button', { name: /动手试试/ })).toHaveCount(0)
})

for (const width of [390, 1366]) {
  test('划词松开确认、不遮挡选中文字并手动生成互动图 ' + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    const requests: Array<Record<string, unknown>> = []
    const initial = snapshot(TEXT, generatedArtifact())
    const refreshed = snapshot(TEXT, generatedArtifact())
    await mockApi(page, {
      [runtime + '/conversations/chat-selection']: { id: 'chat-selection', title: '选区', revision: 1, course_id: 1 },
      [runtime + '/turns']: [{ message: '解释 next', revision: 1, snapshot: snapshot(TEXT, generatedArtifact()) }],
      [`POST ${runtime}/turns/turn-1/visuals`]: async route => {
        requests.push(route.request().postDataJSON())
        await route.fulfill({ json: { status: 'generated', snapshot: refreshed } })
      },
    })
    await page.goto('/student/plan?conversation_id=chat-selection')
    const answer = page.locator('.runtime-chat-message.assistant')
    await expect(answer).toHaveCount(1)
    await expect(answer.getByRole('button', { name: '收起' })).toBeVisible()

    const sentence = answer.getByText('看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。', { exact: true })
    await dragRange(page, sentence, false)
    await expect(page.locator('.reading-pop')).toHaveCount(0)
    await page.mouse.up()
    const popover = page.locator('.reading-pop')
    await expect(popover).toBeVisible()
    const overlap = await popover.evaluate(el => {
      const selection = window.getSelection()
      if (!selection || !selection.rangeCount) return 0
      const a = el.getBoundingClientRect()
      const b = selection.getRangeAt(0).getBoundingClientRect()
      return Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left))
        * Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top))
    })
    expect(overlap).toBe(0)
    await expect(popover.getByRole('button', { name: '解释一下' })).toBeVisible()
    await expect(popover.getByRole('button', { name: '举个例子' })).toBeVisible()
    await expect(popover.getByRole('button', { name: '画图说明' })).toBeVisible()
    await expect(popover.getByRole('button', { name: '追问' })).toBeVisible()
    await popover.getByRole('button', { name: '画图说明' }).click()
    await expect.poll(() => requests.length).toBe(1)
    expect(requests[0]).toMatchObject({ mode: 'manual', selected_text: expect.stringContaining('ababa') })
    const iframe = answer.locator('iframe')
    await expect(iframe).toBeVisible()
    await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts')
    const sandbox = await iframe.getAttribute('sandbox')
    expect(sandbox).not.toContain('allow-same-origin')
    const srcdoc = await iframe.getAttribute('srcdoc')
    expect(srcdoc).toContain('Content-Security-Policy')
    expect(srcdoc).toContain("connect-src 'none'")
    await expect(answer.locator('iframe')).toHaveCount(1)
    expect(initial.result).toBeTruthy()
  })
}
