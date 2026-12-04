import { expect, test } from '@playwright/test'
import { mockApi } from './mockApi'

const graph = {
  id: 1,
  graph_name: 'e2e-graph',
  original_filename: '数据结构.md',
  course_id: 1,
  node_count: 2,
  edge_count: 1,
  chunk_count: 1,
  status: 'completed',
  scope: 'base',
  is_public: true,
  quality_report: null,
  created_at: '2026-12-04T08:00:00Z',
}

const data = {
  nodes: [
    { id: 'n1', name: '栈', type: 'Concept', description: '后进先出', degree: 1, mastery: 0.5 },
    { id: 'n2', name: '队列', type: 'Concept', description: '先进先出', degree: 1, mastery: null },
  ],
  edges: [{ source: 'n1', target: 'n2', relationship_name: '依赖' }],
  stats: { total_nodes: 2, total_edges: 1, node_types: { Concept: 2 } },
}

test('知识地图能加载图谱并渲染 2D 画布', async ({ page }) => {
  await mockApi(page, {
    'GET /knowledge/graphs': [graph],
    'GET /practice/courses': [],
    'GET /kg/graph/data': data,
  })

  await page.goto('/student/knowledge?view=skill&graphId=1')
  await expect(page.locator('.kg-chart-shell')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.kg-chart-2d canvas')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('栈').first()).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.kg-wave-node')).toHaveCount(2, { timeout: 15_000 })
  await expect(page.locator('.kg-edge-group')).toHaveCount(1, { timeout: 15_000 })
})
