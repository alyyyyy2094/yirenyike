import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

const question = {
  question_id: 101,
  kg_id: 1,
  kg_node_uid: 'node-stack',
  question_description: '栈的插入和删除操作发生在哪里？',
  question_answer: 'A',
  question_options: { A: '栈顶', B: '栈底', C: '任意位置', D: '队列尾' },
  question_type: 'single_choice',
  question_difficulty: 1,
  question_explanation: '栈是后进先出结构，插入和删除都在栈顶。',
  course_id: 1,
  kg_node_name: '栈',
  created_at: '2026-12-03T00:00:00.000Z',
  updated_at: '2026-12-03T00:00:00.000Z',
}

test('普通练习作答提交后显示判分与解析', async ({ page }) => {
  await mockApi(page, {
    'GET /practice/questions': [question],
    'POST /practice/submit': {
      question_id: 101,
      course_id: 1,
      kg_node_name: '栈',
      question_type: 'single_choice',
      question_difficulty: 1,
      do_stu_answer: 'A',
      do_isTrue: true,
      do_score: null,
      misconception: null,
      misconception_id: null,
    },
  })

  await page.goto('/student/practice/panel?module=1')
  await expect(page.getByRole('heading', { name: /题目/ }).first()).toBeVisible()
  await page.getByText('A. 栈顶').click()
  await page.getByRole('button', { name: '收起 AI 辅导' }).click()
  await expect(page.locator('#practice-help')).toBeHidden()
  await page.getByRole('button', { name: '展开 AI 辅导' }).click()
  await expect(page.locator('#practice-help')).toBeVisible()
  await page.getByRole('button', { name: '提交答案', exact: true }).click()

  await expect(page.getByText('回答正确')).toBeVisible()
  await expect(page.getByText('正确答案：')).toBeVisible()
  await expect(page.getByText('栈是后进先出结构')).toBeVisible()
  await page.getByRole('link', { name: '练习首页', exact: true }).click()
  await expect(page).toHaveURL(/\/student\/practice$/)
  await expect(page.getByRole('heading', { name: '题目练习', level: 1 })).toBeVisible()
})
