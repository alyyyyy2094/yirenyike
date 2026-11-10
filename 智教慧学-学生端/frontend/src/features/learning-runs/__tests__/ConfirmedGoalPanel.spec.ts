import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import ConfirmedGoalPanel from '../ConfirmedGoalPanel.vue'
import type { GoalPlan, GoalSession } from '@/api/learningRuns'

const plan: GoalPlan = {
  scope: {
    status: 'resolved', kind: 'section', section_uid: 's65', section_name: '6.5 最短路径',
    chapter_uid: null, chapter_name: null, options: [], reason: 'section_code', message: '',
  },
  method: 'floyd', excluded: [], excluded_methods: ['dijkstra'],
  action: '算', object: '各点对', ordered: false, minutes: 15, blockers: [],
  preferences: [], quotes: ['用 Floyd 算各点对'], conditions: [],
  evidence: '可核对阅读完成；该方法暂无独立验证',
}

function render(changes: Partial<GoalPlan> = {}) {
  const session = { id: 'session', current_turn: 2, status: 'intent', plan: { ...plan, ...changes } } as GoalSession
  return renderToString(createSSRApp({ render: () => h(ConfirmedGoalPanel, {
    session, disabled: false, defaultMinutes: 20,
  }) }))
}

it('显示显式时长和方法缺口，Floyd 要单独确认只阅读', async () => {
  const html = await render()
  expect(html).toContain('Floyd 各点对')
  expect(html).toContain('排除方法：DIJKSTRA')
  expect(html).toContain('你指定的本次时间：15 分钟')
  expect(html).toContain('确认只安排阅读')
  expect(html).not.toContain('开始路线下一步')
})

it('未解决的约束阻止确认，不显示可执行路线', async () => {
  const html = await render({ method: 'bfs', blockers: ['当前不能核验指定的访问顺序'] })
  expect(html).toContain('BFS 手推')
  expect(html).toContain('当前不能核验指定的访问顺序')
  expect(html).toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
  expect(html).not.toContain('开始路线下一步')
})
