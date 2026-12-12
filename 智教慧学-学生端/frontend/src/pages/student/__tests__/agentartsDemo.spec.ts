import { describe, expect, it } from 'vitest'
import type { AgentArtsChatResponse } from '@/api/agentarts'
import {
  AGENTARTS_MORE_VISUAL_QUESTIONS,
  AGENTARTS_QUICK_QUESTIONS,
  AGENTARTS_TASK_QUESTIONS,
  AGENTARTS_VISUAL_QUESTIONS,
  agentArtsRuntimeRows,
  agentArtsStatusLabel,
  assistantTurnFromResponse,
  createAgentArtsTurn,
} from '../agentartsDemo'

describe('AgentArts 竞赛页面模型', () => {
  it('固定四个演示问题，覆盖证据、演算、复合意图和教材来源', () => {
    expect(AGENTARTS_QUICK_QUESTIONS).toHaveLength(4)
    expect(AGENTARTS_QUICK_QUESTIONS[0]).toContain('6.3')
    expect(AGENTARTS_QUICK_QUESTIONS[1]).toContain('BFS')
    expect(AGENTARTS_QUICK_QUESTIONS[2]).toContain('先看')
    expect(AGENTARTS_QUICK_QUESTIONS[3]).toContain('教材原文')
  })

  it('正式任务快捷问题覆盖创建、确认、进入和提示', () => {
    expect(AGENTARTS_TASK_QUESTIONS).toHaveLength(4)
    expect(AGENTARTS_TASK_QUESTIONS[0]).toContain('开始学习')
    expect(AGENTARTS_TASK_QUESTIONS[1]).toContain('确认并开始')
    expect(AGENTARTS_TASK_QUESTIONS[2]).toContain('进入')
    expect(AGENTARTS_TASK_QUESTIONS[3]).toContain('提示')
  })

  it('图示快捷问题覆盖栈、队列、树、KMP 和最短路径', () => {
    expect(AGENTARTS_VISUAL_QUESTIONS).toHaveLength(5)
    expect(AGENTARTS_VISUAL_QUESTIONS[0]).toContain('栈')
    expect(AGENTARTS_VISUAL_QUESTIONS[1]).toContain('循环队列')
    expect(AGENTARTS_VISUAL_QUESTIONS[2]).toContain('先序遍历')
    expect(AGENTARTS_VISUAL_QUESTIONS[3]).toContain('KMP')
    expect(AGENTARTS_VISUAL_QUESTIONS[4]).toContain('Dijkstra')
  })

  it('更多图示覆盖 AVL、B 树、散列、稀疏矩阵、广义表和多路归并', () => {
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS).toHaveLength(9)
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[0]).toContain('AVL')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[1]).toContain('B 树')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[2]).toContain('哈希')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[3]).toContain('稀疏矩阵')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[4]).toContain('广义表')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[5]).toContain('多路归并')
    expect(AGENTARTS_MORE_VISUAL_QUESTIONS[8]).toContain('并查集')
  })

  it('回答只保留工具名、来源和运行详情白名单', () => {
    const response = {
      response: 'BFS 使用队列。',
      status: 'success',
      tool_calls: [
        { name: 'read_learning_evidence', error: false, arguments: { secret: 'x' } },
        { name: 'simulate_example', error: true, result: { answer: 'hidden' } },
        { name: '', error: false },
      ],
      session_id: 'demo-1',
      runtime: { name: 'yirenyike-highcode', image: 'teaching-agent:v8' },
      sources: ['6.3 图的遍历', ''],
      actions: [{
        kind: 'learning_task', run_id: 'run-1', goal: '练习 6.3 BFS', status: 'active',
        label: '查看当前题目', activity_id: 'activity-1',
      }],
      visual: {
        kind: 'graph',
        nodes: ['A', 'B'],
        edges: [{ source: 'A', target: 'B' }],
        active: ['A', 'B'],
        directed: false,
        label: 'BFS 演算',
        caption: 'BFS 访问顺序：A → B',
      },
    } as AgentArtsChatResponse

    const turn = assistantTurnFromResponse(response, 1234)
    expect(turn.status).toBe('success')
    expect(turn.content).toBe('BFS 使用队列。')
    expect(turn.toolCalls).toEqual([
      { name: 'read_learning_evidence', error: false },
      { name: 'simulate_example', error: true },
    ])
    expect(turn.sources).toEqual(['6.3 图的遍历'])
    expect(turn.actions).toEqual([{
      kind: 'learning_task', run_id: 'run-1', goal: '练习 6.3 BFS', status: 'active',
      label: '查看当前题目', activity_id: 'activity-1',
    }])
    expect(turn.visual).toEqual({
      kind: 'graph',
      nodes: ['A', 'B'],
      edges: [{ source: 'A', target: 'B' }],
      active: ['A', 'B'],
      directed: false,
      label: 'BFS 演算',
      caption: 'BFS 访问顺序：A → B',
    })
    expect(turn.sessionId).toBe('demo-1')
    expect(turn.elapsedMs).toBe(1234)
    expect(JSON.stringify(turn)).not.toContain('hidden')
    expect(JSON.stringify(turn)).not.toContain('secret')
  })

  it('运行详情展示可公开字段，不包含工具参数或令牌', () => {
    const turn = createAgentArtsTurn('assistant')
    turn.status = 'success'
    turn.sessionId = 'demo-1'
    turn.runtime = { name: 'yirenyike-highcode', image: 'teaching-agent:v8' }
    turn.toolCalls = [{ name: 'search_textbook', error: false }]
    turn.sources = ['6.3 图的遍历']
    turn.elapsedMs = 900

    const rows = agentArtsRuntimeRows(turn)
    expect(rows.map(row => row.label)).toEqual(['运行时', '镜像', '状态', '工具', '会话', '来源', '耗时'])
    expect(rows.find(row => row.label === '运行时')?.value).toBe('yirenyike-highcode')
    expect(rows.find(row => row.label === '工具')?.value).toBe('search_textbook')
    expect(rows.find(row => row.label === '状态')?.value).toBe('success')
    expect(JSON.stringify(rows)).not.toContain('Authorization')
    expect(JSON.stringify(rows)).not.toContain('arguments')
  })

  it('状态文案覆盖进行中、成功、取消和错误', () => {
    expect(agentArtsStatusLabel('pending')).toBe('进行中')
    expect(agentArtsStatusLabel('success')).toBe('success')
    expect(agentArtsStatusLabel('cancelled')).toBe('已取消')
    expect(agentArtsStatusLabel('error')).toBe('错误')
  })
})
