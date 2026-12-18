import { test, expect, type Locator, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }
import realKmp from '../../tests/fixtures/generated_visuals/real_kmp.json' with { type: 'json' }

const runtime = '/learning/workspace/runtime'
const TEXT = '看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。'
const ANCHOR = '看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。'

function artifact(id: string, title: string, open: boolean) {
  return {
    artifact_id: id, type: 'generated_visual', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: {
      schema_version: 'generated-visual.v1', title, kind: 'interaction', height: 320,
      default_open: open, anchor_quote: ANCHOR, illustrative: false,
      html: '<div class="demo">' + id + '</div><script>document.body.dataset.ready="1"</script>',
    },
  }
}

function generatedSnapshot(options: { open?: boolean; two?: boolean } = {}) {
  const artifacts = options.two
    ? [artifact('gv-1', '互动图一', false), artifact('gv-2', '互动图二', false)]
    : [artifact('gv-1', '动手试试：用 ababa 推 next 数组', options.open === true)]
  const visuals = artifacts.map(item => ({
    kind: 'generated', artifact_id: item.artifact_id, title: item.data.title,
    height: 320, default_open: item.data.default_open, anchor_quote: ANCHOR, illustrative: false,
  }))
  return {
    turn_id: 't-gen', conversation_id: 'chat-gen', course_id: 1, status: 'finished', revision: 1,
    artifacts,
    result: {
      response_text: TEXT, text: TEXT,
      artifacts,
      render_hints: {
        lesson: { version: 1, after: Array.from(TEXT).length, length: Array.from(TEXT).length, visuals },
        generated_visual_enabled: true,
      },
    },
  }
}

async function openHistory(page: Page, snapshot: unknown, extra: Record<string, unknown> = {}) {
  await mockApi(page, {
    [runtime + '/conversations/chat-gen']: { id: 'chat-gen', title: '互动图', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{ message: '解释 next', revision: 1, snapshot }],
    ...extra,
  })
  await page.goto('/student/plan?conversation_id=chat-gen')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer).toHaveCount(1)
  return answer
}

async function dragSentence(page: Page, sentence: Locator) {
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
  await page.mouse.move(bounds[2], bounds[3], { steps: 8 })
  await page.mouse.up()
}

test('自动生成的互动图默认折叠，展开时才挂载 iframe', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  const answer = await openHistory(page, generatedSnapshot())
  await expect(answer.getByRole('button', { name: /动手试试：用 ababa 推 next 数组/ })).toBeVisible()
  await expect(answer.locator('iframe')).toHaveCount(0)
  await answer.getByRole('button', { name: /动手试试：用 ababa 推 next 数组/ }).click()
  const iframe = answer.locator('iframe')
  await expect(iframe).toHaveCount(1)
  await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts')
  expect(await iframe.getAttribute('srcdoc')).toContain('Content-Security-Policy')
  await answer.getByRole('button', { name: /全屏/ }).click()
  const fullscreen = page.locator('.generated-visual.fullscreen')
  await expect(fullscreen).toBeVisible()
  const box = await fullscreen.boundingBox()
  expect(box?.height ?? 0).toBeGreaterThan(700)
  await expect(fullscreen.locator('iframe')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(fullscreen).toHaveCount(0)
  await answer.getByRole('button', { name: /收起/ }).click()
  await expect(answer.locator('iframe')).toHaveCount(0)
})

test('同一回答只展开一个互动图', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  const answer = await openHistory(page, generatedSnapshot({ two: true }))
  const entries = answer.locator('.generated-entry')
  await expect(entries).toHaveCount(2)
  await entries.nth(0).click()
  await expect(answer.locator('iframe')).toHaveCount(1)
  await entries.nth(1).click()
  await expect(answer.locator('iframe')).toHaveCount(1)
  await expect(answer.locator('.generated-frame iframe')).toHaveAttribute('title', '互动图二')
})

test('真实模型生成的真实 HTML 可在 CSP 沙箱 iframe 中渲染', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  const artifact = {
    artifact_id: 'gv-real', type: 'generated_visual', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: {
      schema_version: 'generated-visual.v1', title: realKmp.title, kind: 'interaction',
      height: realKmp.height, default_open: true, anchor_quote: ANCHOR,
      illustrative: realKmp.illustrative, parameters: realKmp.parameters, html: realKmp.html,
    },
  }
  const snapshot = {
    turn_id: 't-real', conversation_id: 'chat-real', course_id: 1, status: 'finished', revision: 1,
    artifacts: [artifact],
    result: {
      response_text: TEXT, text: TEXT, artifacts: [artifact],
      render_hints: {
        lesson: {
          version: 1, after: Array.from(TEXT).length, length: Array.from(TEXT).length,
          visuals: [{
            kind: 'generated', artifact_id: 'gv-real', title: realKmp.title,
            height: realKmp.height, default_open: true, anchor_quote: ANCHOR,
            illustrative: realKmp.illustrative,
          }],
        },
        generated_visual_enabled: true,
      },
    },
  }
  await mockApi(page, {
    [runtime + '/conversations/chat-real']: { id: 'chat-real', title: '真实模型', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{ message: '解释 KMP next 数组', revision: 1, snapshot }],
  })
  await page.goto('/student/plan?conversation_id=chat-real')
  const answer = page.locator('.runtime-chat-message.assistant')
  const iframe = answer.locator('iframe')
  await expect(iframe).toBeVisible()
  await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts')
  expect(await iframe.getAttribute('srcdoc')).toContain('Content-Security-Policy')
  const frame = page.frameLocator('.generated-frame iframe')
  await expect(frame.locator('body')).toContainText(/ababa|next|前缀|后缀/i)
})

test('旧确定性图在旧历史与新回合均不再渲染，只保留正文', async ({ page }) => {
  const { message, result } = samples.partition
  const hidden = { ...result, visual_mode: 'generated_only' }
  await mockApi(page, {
    [runtime + '/conversations/chat-old']: { id: 'chat-old', title: '旧图', revision: 1, course_id: 1 },
    [runtime + '/turns']: [
      { message: '新回合', revision: 2, snapshot: {
        turn_id: 't-new', conversation_id: 'chat-old', status: 'finished', revision: 2,
        artifacts: result.artifacts, result: hidden,
      } },
      { message, revision: 1, snapshot: {
        turn_id: 't-old', conversation_id: 'chat-old', status: 'finished', revision: 1,
        artifacts: result.artifacts, result,
      } },
    ],
  })
  await page.goto('/student/plan?conversation_id=chat-old')
  const answers = page.locator('.runtime-chat-message.assistant')
  await expect(answers).toHaveCount(2)
  await expect(answers.nth(0).locator('figure')).toHaveCount(0)
  await expect(answers.nth(1).locator('figure')).toHaveCount(0)
  await expect(answers.nth(0)).toContainText('先取出枢轴 6。')
  await expect(answers.nth(1)).toContainText('先取出枢轴 6。')
})

test('云端旧后端缺少互动图接口时静默降级，手动入口提示不支持', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  await openHistory(page, generatedSnapshot({ open: false }), {
    [`POST ${runtime}/turns/t-gen/visuals`]: async route => {
      await route.fulfill({ status: 404, json: { detail: 'Not Found' } })
    },
  })
  const answer = page.locator('.runtime-chat-message.assistant')
  await dragSentence(page, answer.getByText(TEXT, { exact: true }))
  await page.locator('.reading-pop').getByRole('button', { name: '画图说明' }).click()
  await expect(answer.getByRole('alert')).toContainText('当前环境暂不支持互动图示')
})

test('步骤型互动图使用统一积木展示，可逐步操作且不超框', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const steps = [
    { title: '初始化', detail: '设置 i=0，j=-1', state: ['i=0', 'j=-1'] },
    { title: '比较字符', detail: '比较 P[i] 与 P[j]', branch: '相等 → 前进' },
    { title: '失配回退', detail: 'j = next[j]，i 不动', branch: '不相等 → 回退' },
  ]
  const artifact = {
    artifact_id: 'gv-steps', type: 'generated_visual', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: {
      schema_version: 'generated-visual.v1', title: 'KMP 求 next 流程', kind: 'flowchart',
      presentation: 'steps', steps, height: 360, default_open: true, anchor_quote: ANCHOR,
      illustrative: false, html: '',
    },
  }
  const visual = {
    kind: 'generated', artifact_id: 'gv-steps', title: 'KMP 求 next 流程',
    presentation: 'steps', steps, height: 360, default_open: true,
    anchor_quote: ANCHOR, illustrative: false,
  }
  const snapshot = {
    turn_id: 't-steps', conversation_id: 'chat-steps', course_id: 1, status: 'finished', revision: 1,
    artifacts: [artifact],
    result: {
      response_text: TEXT, text: TEXT, artifacts: [artifact],
      render_hints: {
        lesson: { version: 1, after: Array.from(TEXT).length, length: Array.from(TEXT).length, visuals: [visual] },
        generated_visual_enabled: true,
      },
    },
  }
  await mockApi(page, {
    [runtime + '/conversations/chat-steps']: { id: 'chat-steps', title: '步骤图', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{ message: '推 next 数组', revision: 1, snapshot }],
  })
  await page.goto('/student/plan?conversation_id=chat-steps')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer.getByLabel('互动步骤')).toBeVisible()
  await expect(answer.locator('iframe')).toHaveCount(0)
  await expect(answer).toContainText('初始化')
  await expect(answer).toContainText('设置 i=0，j=-1')
  await answer.getByRole('button', { name: '下一步' }).click()
  await expect(answer.locator('.gv-step-card.is-current')).toContainText('比较字符')
  await expect(answer.locator('.gv-step-card.is-current')).toContainText('相等 → 前进')
  await answer.getByRole('button', { name: '重置' }).click()
  await expect(answer.locator('.gv-step-card.is-current')).toContainText('初始化')
  const overflow = await answer.getByLabel('互动步骤').evaluate(el => (el as HTMLElement).scrollWidth - (el as HTMLElement).clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})

test('生成失败时在原位置显示文字步骤兜底和重试按钮', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 844 })
  const fallback = {
    title: 'KMP 求 next 流程',
    message: '互动图示生成失败，已改用文字步骤',
    steps: [
      { title: '初始化', detail: '设置 i=0，j=-1' },
      { title: '比较', detail: '比较当前字符' },
      { title: '回退', detail: '失配时 j = next[j]' },
    ],
  }
  await openHistory(page, generatedSnapshot({ open: false }), {
    [`POST ${runtime}/turns/t-gen/visuals`]: async route => {
      await route.fulfill({ json: { status: 'failed', reason: '生成结果校验失败', fallback } })
    },
  })
  const answer = page.locator('.runtime-chat-message.assistant')
  await dragSentence(page, answer.getByText(TEXT, { exact: true }))
  await page.locator('.reading-pop').getByRole('button', { name: '画图说明' }).click()
  const card = answer.getByLabel('互动图示生成失败')
  await expect(card).toBeVisible()
  await expect(card).toContainText('已改用文字步骤')
  await expect(card).toContainText('比较当前字符')
  await expect(card.getByRole('button', { name: '重试生成' })).toBeVisible()
})
