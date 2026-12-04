import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

const paper = {
  id: 1,
  original_filename: '2025 数据结构期末卷.pdf',
  kg_graph_id: 0,
  status: 'pending_confirm',
  error: null,
  question_count: 1,
  total_score: 5,
  ingested_count: 0,
  created_at: '2026-12-04T08:00:00Z',
}

test('试卷清单可以选择并打开单卷统计', async ({ page }) => {
  await mockApi(page, {
    'GET /knowledge/graphs': [],
    'GET /exam/papers': [paper],
    'GET /exam/papers/1': {
      ...paper,
      questions: [{
        id: 11,
        question_no: '1',
        question_type: 'single_choice',
        content: '栈的特点是什么？',
        options: ['A. 先进先出', 'B. 后进先出'],
        score: 5,
        answer: 'B',
        kg_node_name: '栈',
        kg_node_uid: null,
        match_type: 'exact',
        confidence: 0.98,
        confirmed: true,
        source_reviewed: false,
        requires_source_review: false,
        source_fingerprint: 'fp',
        lint_warnings: [],
      }],
    },
  })

  await page.goto('/student/rescue?tab=papers')
  await expect(page.getByText('2025 数据结构期末卷.pdf')).toBeVisible()
  await page.getByText('2025 数据结构期末卷.pdf').click()

  await expect(page.getByText('全部考点')).toBeVisible()
  await expect(page.getByTitle('栈的特点是什么？')).toBeVisible()
  await expect(page.getByRole('button', { name: /确认落定（1 题 · 共 5 分）/ })).toBeVisible()

  await page.getByRole('button', { name: '收起' }).click()
  await expect(page.getByText('全部考点')).not.toBeVisible()
})
