import { describe, expect, it } from 'vitest'
import { workspaceToolSuggestions } from '../workspaceToolSuggestions'

describe('工具入口跟随当前问题', () => {
  it('最短路径只展示匹配的图、具体题和逐轮核对', () => {
    const tools = workspaceToolSuggestions('我在用 Dijkstra 求最短路径')
    expect(tools.kind).toBe('shortest')
    expect(tools.diagram?.question).toContain('A-B:4')
    expect(tools.examples.map(item => item.label)).toEqual(['最短路径'])
    expect(tools.checkpoints[0]?.question).toContain('dist[B]=4')
    expect(tools.reference).toContain('最短路径')
    expect(JSON.stringify(tools)).not.toContain('画一张 BFS 图')
  })
  it('切换算法后不保留上一专题模板', () => {
    expect(workspaceToolSuggestions('KMP 的 next 数组').examples[0]?.label).toBe('KMP')
    expect(workspaceToolSuggestions('哈希表').checkpoints).toEqual([])
    expect(workspaceToolSuggestions('折半查找').diagram).toBeUndefined()
    expect(workspaceToolSuggestions('折半查找').examples).toEqual([])
    expect(workspaceToolSuggestions('4.3 广义表').kind).not.toBe('kmp')
    expect(workspaceToolSuggestions('循环队列').checkpoints[0]?.label).toContain('循环队列')
  })
})
