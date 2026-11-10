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
  method: 'floyd', method_options: [], method_question: '',
  excluded: [], excluded_methods: ['dijkstra'],
  action: '算', object: '各点对', ordered: false, minutes: 15, blockers: [],
  preferences: [], quotes: ['用 Floyd 算各点对'], conditions: [],
  evidence: '两道不同且未受助的 Floyd 指定轮次与最终距离矩阵题',
}

function render(changes: Partial<GoalPlan> = {}) {
  const session = { id: 'session', current_turn: 2, status: 'intent', plan: { ...plan, ...changes } } as GoalSession
  return renderToString(createSSRApp({ render: () => h(ConfirmedGoalPanel, {
    session, disabled: false,
  }) }))
}

it('历史时长不显示，Floyd 默认可确认验证并可另选阅读', async () => {
  const html = await render()
  expect(html).toContain('Floyd 距离矩阵')
  expect(html).toContain('排除方法：DIJKSTRA')
  expect(html).not.toContain('分钟')
  expect(html).toContain('确认目标并查看路线')
  expect(html).toContain('只安排 Floyd 阅读')
  expect(html).not.toContain('开始路线下一步')
})

it('要求 Floyd 逐轮验证时只提供明确接受的阅读选项', async () => {
  const html = await render({ verification_gap: '暂无逐轮提交并独立验证的题' })
  expect(html).toContain('暂无逐轮提交并独立验证的题')
  expect(html).toContain('只安排 Floyd 阅读')
  expect(html).not.toContain('确认目标并查看路线')
})

it('未解决的约束阻止确认，不显示可执行路线', async () => {
  const html = await render({ method: 'bfs', blockers: ['当前不能核验指定的访问顺序'] })
  expect(html).toContain('BFS 手推')
  expect(html).toContain('当前不能核验指定的访问顺序')
  expect(html).toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
  expect(html).not.toContain('开始路线下一步')
})

it('多方法目标要求选择算法后才可确认', async () => {
  const html = await render({
    method: '', blockers: [], method_question: '请选择本次使用的算法',
    method_options: [
      { method: 'bfs', name: 'BFS 手推', section_uid: 's63', section_name: '6.3 图的遍历' },
      { method: 'dfs', name: 'DFS', section_uid: 's63', section_name: '6.3 图的遍历' },
    ],
  })
  expect(html).toContain('请选择本次使用的算法')
  expect(html).toContain('BFS 手推')
  expect(html).toContain('DFS')
  expect(html).toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
})

it('跨节多方法先提示选择方法而不是显示错误小节', async () => {
  const html = await render({
    scope: {
      status: 'needs_clarification', kind: 'unknown', section_uid: null, section_name: null,
      chapter_uid: null, chapter_name: null, options: [], reason: 'method_section_ambiguous',
      message: '不同方法对应不同小节，请先选择本次使用的方法。',
    },
    method: '', blockers: [], method_question: '请选择本次使用的算法',
    method_options: [
      { method: 'bfs', name: 'BFS 手推', section_uid: 's63', section_name: '6.3 图的遍历' },
      { method: 'floyd', name: 'Floyd 距离矩阵', section_uid: 's65', section_name: '6.5 最短路径' },
    ],
  })
  expect(html).toContain('不同方法对应不同小节')
  expect(html).toContain('BFS 手推')
  expect(html).toContain('Floyd 距离矩阵')
  expect(html).toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
})
