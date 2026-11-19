import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import ShortestPathDrawing from '../ShortestPathDrawing.vue'

it('图、轮次选择与距离表使用同一题的结构化数据', async () => {
  const html = await renderToString(createSSRApp({ render: () => h(ShortestPathDrawing, {
    graph: { nodes: ['A', 'B'], edges: [{ source: 'A', target: 'B', weight: 4 }], directed: true, start: 'A', target: 'B' },
    trace: [{ label: '初始化', selected: null, changed: [], distances: { A: 0, B: null }, predecessors: { A: null, B: null } },
      { label: '第 1 轮：确定 A', selected: 'A', changed: ['B 更新为 4'], distances: { A: 0, B: 4 }, predecessors: { A: null, B: 'A' } }],
  }) }))
  expect(html).toContain('有向图')
  expect(html).toContain('最短路径演算轮次')
  expect(html).toContain('确定 A')
  expect(html).toContain('<svg')
  expect(html).toContain('∞')
  expect(html).not.toContain('BFS')
})
