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
  action_options: [], action_question: '',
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

it('宽泛目标显示已审核安排并预选推荐项', async () => {
  const html = await render({
    scope: {
      status: 'needs_clarification', kind: 'section', section_uid: 's56',
      section_name: '5.6 哈夫曼树与哈夫曼编码', chapter_uid: null, chapter_name: null,
      options: [], reason: 'action_required', message: '请补充具体动作；当前审核动作：计算哈夫曼树的带权路径长度 WPL。',
    },
    action: '复习', blockers: [], action_question: '这一节有以下可审核安排，请选择本次目标；确认后才会生成任务。',
    action_options: [
      {
        option_id: 'tree.huffman_wpl', name: '计算哈夫曼树的带权路径长度 WPL',
        action: '计算哈夫曼树的带权路径长度 WPL', method: '', node_uid: 'h', node_name: '哈夫曼树',
        section_uid: 's56', section_name: '5.6 哈夫曼树与哈夫曼编码',
        can_verify: true, recommended: true, reason: '本节推荐目标；已审核并接入独立验证',
        evidence: '完成阅读及两道未受助的哈夫曼树 WPL 题',
      },
      {
        option_id: 'tree.huffman_wpl:huffman_code', name: '哈夫曼编码',
        action: '哈夫曼编码', method: 'huffman_code', node_uid: 'h', node_name: '哈夫曼树',
        section_uid: 's56', section_name: '5.6 哈夫曼树与哈夫曼编码',
        can_verify: true, recommended: false, reason: '本节可选方法；已审核并接入独立验证',
        evidence: '完成阅读及两道未受助的哈夫曼编码题',
      },
    ],
  })
  expect(html).toContain('这一节有以下可审核安排')
  expect(html).toContain('计算哈夫曼树的带权路径长度 WPL')
  expect(html).toContain('哈夫曼编码')
  expect(html).toContain('推荐')
  expect(html).toContain('如果以上都不合适')
  expect(html).not.toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
})

it('多选安排提供复选框、全选本节和最多三项提示', async () => {
  const html = await render({
    scope: {
      status: 'needs_clarification', kind: 'section', section_uid: 's56',
      section_name: '5.6 哈夫曼树与哈夫曼编码', chapter_uid: null, chapter_name: null,
      options: [], reason: 'action_required', message: '',
    },
    action: '复习', blockers: [], action_question: '请选择本次目标。',
    action_options: [
      {
        option_id: 'tree.huffman_wpl', name: '计算哈夫曼树的带权路径长度 WPL',
        action: '计算哈夫曼树的带权路径长度 WPL', method: '', node_uid: 'h', node_name: '哈夫曼树',
        section_uid: 's56', section_name: '5.6 哈夫曼树与哈夫曼编码',
        can_verify: true, recommended: true, reason: '本节推荐目标', evidence: 'WPL',
      },
      {
        option_id: 'tree.huffman_wpl:huffman_code', name: '哈夫曼编码',
        action: '哈夫曼编码', method: 'huffman_code', node_uid: 'h', node_name: '哈夫曼树',
        section_uid: 's56', section_name: '5.6 哈夫曼树与哈夫曼编码',
        can_verify: true, recommended: false, reason: '本节可选方法', evidence: '哈夫曼编码',
      },
    ],
  })
  expect(html).toContain('type="checkbox"')
  expect(html).toContain('全选本节')
  expect(html).toContain('最多选择 3 项')
  expect(html).toContain('如果以上都不合适')
  expect(html).not.toContain('只安排 Floyd 阅读')
  expect(html).not.toMatch(/<button[^>]*\bdisabled\b[^>]*>\s*确认目标并查看路线/)
})
