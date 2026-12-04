import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

const question = {
  id: 1,
  course_id: 1,
  structure_type: 'stack',
  title: '依次入栈 A',
  description: '把 A 入栈',
  initial_state: { type: 'stack', slots: [], top: 0 },
  expected_ops: [{ op: 'push', value: 'A' }],
  values_pool: ['A', 'B'],
  hint: '栈顶插入',
  difficulty: 1,
  kg_node_name: '栈',
}

test('结构操作点选执行并在结算后显示日志', async ({ page }) => {
  await mockApi(page, {
    'GET /operation/questions': { questions: [question] },
    'GET /operation/status': { total: 1, right: 0, wrong: 0, untouched: 1, per_question: {} },
    'POST /operation/questions/1/submit': {
      record_id: 11,
      is_correct: true,
      perfect: true,
      first_wrong_idx: null,
      steps: [{ step_idx: 0, expected: { op: 'push', value: 'A' }, ok: true, attempts: 1, error: null }],
      overflow_actions: [],
      final_state: { type: 'stack', slots: ['A'], top: 1 },
      mastery_recorded: true,
      stuck_candidates: [],
    },
  })

  await page.goto('/student/practice/operation')
  await expect(page.getByRole('heading', { name: '结构操作' })).toBeVisible()
  await expect(page.getByText('题目 1 / 1')).toBeVisible()
  await expect(page.getByText('第 1 / 1 步')).toBeVisible()

  await page.getByRole('button', { name: 'A', exact: true }).click()
  await page.getByRole('button', { name: 'push', exact: true }).click()

  await expect(page.getByText('一次通过 🎉')).toBeVisible()
  await expect(page.getByText('✓ 已计入「栈」掌握度')).toBeVisible()
  await expect(page.getByRole('button', { name: '下一题 →' })).toBeVisible()
  await expect(page.locator('.log-item').first()).toContainText('✓')

  await page.getByRole('button', { name: 'AI 出题' }).click()
  await expect(page.getByRole('dialog', { name: 'AI 出结构操作题' })).toBeVisible()
})
