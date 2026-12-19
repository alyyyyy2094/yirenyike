import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

const bfsQuestion = {
  question_id: 101,
  kg_id: 1,
  kg_node_uid: 'c8ad4be9-3181-4c16-9e80-6c07459b97f5',
  question_description: 'BFS 处理有共同邻点的图时，哪个顶点会被重复入队？',
  question_answer: 'B',
  question_options: { A: '按入队即标记推演', B: '不存在重复入队', C: '无法确定', D: '只在起点重复' },
  question_type: 'single_choice',
  question_difficulty: 2,
  question_explanation: '入队即标记可保证每个顶点只入队一次。',
  course_id: 1,
  kg_node_name: '广度优先搜索',
  created_at: '2026-12-03T00:00:00.000Z',
  updated_at: '2026-12-03T00:00:00.000Z',
}

const bfsRuleCandidate = {
  rule_id: 'err:bfs:bfs.mark_on_dequeue',
  method: 'bfs',
  kg_node_uid: bfsQuestion.kg_node_uid,
  kg_node_name: '广度优先搜索',
  title: 'BFS 手推：把标记推迟到了出队',
  kind: 'simulate',
  guess: '我猜你可能是这么想的：把标记推迟到了出队，导致同一顶点被重复入队',
  wrong_behavior: '把标记推迟到了出队，导致同一顶点被重复入队',
  observable: '处理有共同邻点的顶点后填写队列顺序。',
  support: '队列精确等于延迟标记时的复算结果。',
  refutation: '在同一规则口径下独立通过队列状态检查。',
  probe: '换一张有共同邻点的图，只核对下一次处理后的队列。',
  source: 'learning_diagnostic_rules.json:bfs.discovery:bfs.mark_on_dequeue',
  simulation: { adapter: 'bfs.late_marking', params: { edges: [['A', 'B'], ['B', 'C'], ['A', 'C']], start: 'A' } },
}

const wrongSubmission = {
  question_id: 101, course_id: 1, kg_node_name: '广度优先搜索',
  question_type: 'single_choice', question_difficulty: 2,
  do_stu_answer: 'A', do_isTrue: false, do_score: null,
  misconception: null, misconception_id: null,
}

test('练习反馈区匹配 BFS 错误做法候选，记录过程事件并支持“都不是”', async ({ page }) => {
  let matchBody: Record<string, unknown> | null = null
  let feedbackBody: Record<string, unknown> | null = null
  const processEvents: Record<string, unknown>[] = []
  await mockApi(page, {
    'GET /practice/questions': [bfsQuestion],
    'POST /practice/submit': wrongSubmission,
    'POST /learning/process-events': async (route) => {
      const body = route.request().postDataJSON()
      processEvents.push(...(body?.events || []))
      await route.fulfill({ status: 200, json: { accepted: (body?.events || []).length, ignored: 0, rejected: 0 } })
    },
    'POST /learning/misconception/match': async (route) => {
      matchBody = route.request().postDataJSON()
      await route.fulfill({
        status: 200,
        json: {
          status: 'candidates',
          message: '找到 1 条可核对的错误做法候选（最多 3 条）；确认与否不会改写原有判分或公共规则。',
          candidates: [bfsRuleCandidate],
        },
      })
    },
    'POST /learning/misconception/feedback': async (route) => {
      feedbackBody = route.request().postDataJSON()
      await route.fulfill({
        status: 200,
        json: {
          recorded: true, choice: feedbackBody?.choice, rule_ids: feedbackBody?.rule_ids || [],
          own_words_saved: Boolean(feedbackBody?.own_words),
          message: '已记录你的反馈；仅作为本人错因反馈。',
        },
      })
    },
  })
  await page.goto('/student/practice/panel?module=1')
  await page.getByText('A. 按入队即标记推演').click()
  await expect.poll(() => processEvents.some(event => event.event_type === 'answer_changed')).toBeTruthy()
  await page.getByRole('button', { name: '提交答案', exact: true }).click()
  await expect(page.getByText('回答错误')).toBeVisible()
  await expect(page.getByText('我猜你可能是这么想的', { exact: true })).toBeVisible()
  await expect(page.locator('.candidate-claim').filter({ hasText: '把标记推迟到了出队' })).toBeVisible()
  expect(matchBody).not.toBeNull()
  expect((matchBody!.observation as Record<string, unknown>).question_id).toBe(101)
  expect((matchBody!.observation as Record<string, unknown>).student_answer).toBe('A')
  await expect.poll(() => processEvents.some(event => event.event_type === 'question_opened')).toBeTruthy()
  await expect.poll(() => processEvents.some(event => event.event_type === 'explanation_viewed')).toBeTruthy()
  await page.getByRole('button', { name: '都不是，说说我的想法' }).click()
  await page.getByPlaceholder(/只保存为你的个人反馈/).fill('我忘了入队时就标记')
  await page.getByRole('button', { name: '提交个人想法' }).click()
  await expect(page.locator('.feedback-done')).toContainText('已记录你的反馈')
  expect(feedbackBody).not.toBeNull()
  expect(feedbackBody!.choice).toBe('other')
  expect(feedbackBody!.own_words).toBe('我忘了入队时就标记')
  expect(feedbackBody!.kg_node_uid).toBe(bfsQuestion.kg_node_uid)
  expect(page.url()).toContain('/student/practice/panel')
})

test('练习反馈区最多展示 3 条候选并支持确认/否认', async ({ page }) => {
  let feedbackBody: Record<string, unknown> | null = null
  const candidates = [1, 2, 3, 4].map(index => ({
    ...bfsRuleCandidate,
    rule_id: `err:bfs:candidate-${index}`,
    title: `候选 ${index}`,
  }))
  await mockApi(page, {
    'GET /practice/questions': [bfsQuestion],
    'POST /practice/submit': wrongSubmission,
    'POST /learning/misconception/match': {
      status: 'candidates',
      message: '找到 4 条可核对的错误做法候选（最多 3 条）；确认与否不会改写原有判分或公共规则。',
      candidates,
    },
    'POST /learning/misconception/feedback': async (route) => {
      feedbackBody = route.request().postDataJSON()
      await route.fulfill({
        status: 200,
        json: {
          recorded: true, choice: feedbackBody?.choice, rule_ids: feedbackBody?.rule_ids || [],
          own_words_saved: false, message: '已记录你的确认；仅作为本人错因反馈。',
        },
      })
    },
  })
  await page.goto('/student/practice/panel?module=1')
  await page.getByText('A. 按入队即标记推演').click()
  await page.getByRole('button', { name: '提交答案', exact: true }).click()
  await expect(page.locator('.candidate-list li')).toHaveCount(3)
  await page.getByRole('button', { name: '对，我确实这么想' }).click()
  await expect(page.locator('.feedback-done')).toContainText('已记录你的确认')
  expect(feedbackBody!.choice).toBe('confirmed')
  expect(feedbackBody!.rule_ids).toEqual(['err:bfs:candidate-1', 'err:bfs:candidate-2', 'err:bfs:candidate-3'])

  // 否认按钮同样写入本人反馈，不改判分/公共规则
  await page.reload()
  await page.getByText('A. 按入队即标记推演').click()
  await page.getByRole('button', { name: '提交答案', exact: true }).click()
  await expect(page.locator('.candidate-list li')).toHaveCount(3)
  await page.getByRole('button', { name: '不对，不是这么想' }).click()
  await expect(page.locator('.feedback-done')).toContainText('已记录你的确认')
  expect(feedbackBody!.choice).toBe('rejected')
})

test('错误做法无匹配时显示证据不够', async ({ page }) => {
  await mockApi(page, {
    'GET /practice/questions': [bfsQuestion],
    'POST /practice/submit': wrongSubmission,
    'POST /learning/misconception/match': {
      status: 'none',
      message: '证据不够：当前提交/过程没有对上任何已登记错误做法候选，请继续核对或补充自己的想法。',
      candidates: [],
    },
  })
  await page.goto('/student/practice/panel?module=1')
  await page.getByText('A. 按入队即标记推演').click()
  await page.getByRole('button', { name: '提交答案', exact: true }).click()
  await expect(page.locator('.feedback-none')).toContainText('证据不够')
  expect(page.url()).toContain('/student/practice/panel')
})

test('学习档案内嵌五格能力只读格并能读取证据快照', async ({ page }) => {
  await mockApi(page, {
    'GET /learning/ability-profile': {
      items: [
        {
          id: 1, course_id: 1, kg_id: 1,
          kg_node_uid: bfsQuestion.kg_node_uid, kg_node_name: '广度优先搜索',
          dimension: 'understand', dimension_label: '看得懂/推得出',
          status: 'just_learned', status_label: '刚会',
          evidence_count: 1, independent_count: 1, helped_count: 0,
          last_evidence_at: null, last_independent_at: null,
          basis: '独立做对 1 次 / 受助 0 次 / 共 1 条有效证据',
        },
        {
          id: 2, course_id: 1, kg_id: 1,
          kg_node_uid: bfsQuestion.kg_node_uid, kg_node_name: '广度优先搜索',
          dimension: 'operate', dimension_label: '做得出',
          status: 'helped', status_label: '带帮助',
          evidence_count: 1, independent_count: 0, helped_count: 1,
          last_evidence_at: null, last_independent_at: null,
          basis: '独立做对 0 次 / 受助 1 次 / 共 1 条有效证据',
        },
      ],
      summary: { total_items: 2, by_status: { just_learned: 1, helped: 1 }, by_dimension: { understand: 1, operate: 1 } },
      dimensions: [],
    },
  })
  await page.goto('/student/evidence')
  await expect(page.getByRole('heading', { name: '学习档案' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '事实、观察与未知' })).toBeVisible()
  await expect(page.getByRole('heading', { name: '五个能力格' })).toBeVisible()
  await expect(page.getByText('看得懂/推得出')).toBeVisible()
  await expect(page.getByText('做得出', { exact: true })).toBeVisible()
  await expect(page.getByText('刚会')).toBeVisible()
  await expect(page.getByText(/不是教师审校/)).toBeVisible()
  await expect(page.getByText('待核对')).toHaveCount(0)
  await expect(page.getByText('已审')).toHaveCount(0)
  expect(page.url()).toContain('/student/evidence')
})

test('设置页学习过程记录开关按本人偏好初始展示并保存', async ({ page }) => {
  let savedBody: Record<string, unknown> | null = null
  await mockApi(page, {
    'GET /preferences': {
      exam_date: null, goal: '通过数据结构期末', explanation_style: 'example',
      strictness: 'socratic', answer_policy: 'hints_only', examples_first: true,
      pace: 'normal', personalization: true, process_recording_enabled: false,
    },
    'PUT /preferences': async (route) => {
      savedBody = route.request().postDataJSON()
      await route.fulfill({
        status: 200,
        json: {
          exam_date: null, goal: '通过数据结构期末', explanation_style: 'example',
          strictness: 'socratic', answer_policy: 'hints_only', examples_first: true,
          pace: 'normal', personalization: true,
          process_recording_enabled: savedBody?.process_recording_enabled,
        },
      })
    },
  })
  await page.goto('/student/preferences')
  await expect(page.getByRole('heading', { name: '偏好设置' })).toBeVisible()
  const toggle = page.getByRole('switch', { name: '学习过程记录' })
  await expect(toggle).toHaveAttribute('aria-checked', 'false')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'true')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByText('偏好已保存')).toBeVisible()
  expect(savedBody).not.toBeNull()
  expect(savedBody!.process_recording_enabled).toBe(true)
})
