import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

function stuck(id: number, node: string, status: 'open' | 'resolved') {
  return {
    id,
    kg_node_name: node,
    kg_id: id,
    description: `${node} 的卡点描述`,
    evidence: `${node} 的对话证据`,
    status,
    source: 'chat',
    created_at: '2026-12-04T08:00:00Z',
  }
}

test('卡点本默认只看未解决并支持搜索', async ({ page }) => {
  await mockApi(page, {
    'GET /stuck-points': {
      items: [stuck(1, '栈', 'open'), stuck(2, '队列', 'resolved')],
    },
  })

  await page.goto('/student/stuck')
  await expect(page.getByRole('heading', { name: '卡点本' })).toBeVisible()
  const groups = page.locator('.stuck-group')
  await expect(groups).toHaveCount(1)
  await expect(groups.first()).toContainText('栈')

  await page.getByRole('button', { name: '只看未解决' }).click()
  await expect(groups).toHaveCount(2)

  await page.getByRole('searchbox', { name: '搜索卡点' }).fill('队列')
  await expect(page.getByText('找到 1 个')).toBeVisible()
  await expect(groups).toHaveCount(1)
  await expect(groups.first()).toContainText('队列')
})
