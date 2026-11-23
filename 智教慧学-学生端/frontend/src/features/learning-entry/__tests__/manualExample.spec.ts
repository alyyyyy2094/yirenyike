import { describe, expect, it } from 'vitest'
import {
  buildManualPayload,
  defaultManualForm,
  manualAlgorithmOptions,
  type ManualAlgorithm,
} from '../manualExample'

describe('manual example form adapter', () => {
  it('builds every default form without validation errors', () => {
    for (const item of manualAlgorithmOptions) {
      expect(() => buildManualPayload(item.value, defaultManualForm(item.value)), item.value).not.toThrow()
    }
  })

  it('builds BFS and DFS edge arguments', () => {
    const bfs = buildManualPayload('bfs', defaultManualForm('bfs')).arguments!
    expect(bfs).toEqual({
      algorithm: 'bfs',
      edges: [['A', 'B'], ['A', 'C'], ['B', 'D']],
      start: 'A',
    })

    const dfsForm = defaultManualForm('dfs')
    dfsForm.directed = true
    dfsForm.edges = [{ source: 'a', target: 'b', weight: '' }, { source: 'a', target: 'c', weight: '' }]
    expect(buildManualPayload('dfs', dfsForm).arguments).toEqual({
      algorithm: 'dfs',
      edges: [['A', 'B'], ['A', 'C']],
      start: 'A',
      directed: true,
    })
  })

  it('requires weights for Prim and shortest path', () => {
    const primForm = defaultManualForm('prim')
    primForm.edges[0].weight = ''
    expect(() => buildManualPayload('prim', primForm)).toThrow('第 1 条边缺少权值')

    const shortest = buildManualPayload('shortest_path', defaultManualForm('shortest_path')).arguments!
    expect(shortest).toMatchObject({
      algorithm: 'shortest_path',
      start: 'A',
      target_vertex: 'C',
      directed: false,
    })
  })

  it('builds topological and critical path as directed graphs', () => {
    const topological = buildManualPayload('topological', defaultManualForm('topological')).arguments!
    expect(topological).toMatchObject({
      algorithm: 'topological',
      edges: [['A', 'B'], ['A', 'C'], ['B', 'D'], ['C', 'D']],
    })
    expect(topological).not.toHaveProperty('directed')

    const critical = buildManualPayload('critical_path', defaultManualForm('critical_path')).arguments!
    expect(critical).toMatchObject({
      algorithm: 'critical_path',
      weighted_edges: [['A', 'B', 2], ['A', 'C', 3], ['B', 'D', 4], ['C', 'D', 2]],
    })
  })

  it('rejects duplicate edges, invalid vertices and missing start', () => {
    const duplicate = defaultManualForm('bfs')
    duplicate.edges = [
      { source: 'A', target: 'B', weight: '' },
      { source: 'B', target: 'A', weight: '' },
    ]
    expect(() => buildManualPayload('bfs', duplicate)).toThrow('重复')

    const invalid = defaultManualForm('bfs')
    invalid.edges[0].source = '1'
    expect(() => buildManualPayload('bfs', invalid)).toThrow('第 1 条边起点必须是单个大写字母')

    const noStart = defaultManualForm('dfs')
    noStart.start = ''
    expect(() => buildManualPayload('dfs', noStart)).toThrow('起点必须是单个大写字母')
  })

  it('builds tree children with empty children as null', () => {
    const payload = buildManualPayload('tree_inorder', defaultManualForm('tree_inorder')).arguments!
    expect(payload).toEqual({
      algorithm: 'tree_inorder',
      root: 'A',
      children: {
        A: { left: 'B', right: 'C' },
        B: { left: 'D', right: null },
      },
    })
  })

  it('builds queue, stack, partition and binary search arguments', () => {
    expect(buildManualPayload('circular_queue', defaultManualForm('circular_queue')).arguments).toEqual({
      algorithm: 'circular_queue',
      capacity: 4,
      operations: [1, 2, null, 3],
    })
    expect(buildManualPayload('stack', defaultManualForm('stack')).arguments).toEqual({
      algorithm: 'stack',
      stack_operations: ['push:A', 'push:B', 'pop'],
    })
    expect(buildManualPayload('quick_partition', defaultManualForm('quick_partition')).arguments).toEqual({
      algorithm: 'quick_partition',
      values: [5, 3, 8, 4, 2],
      pivot_index: 0,
    })
    expect(buildManualPayload('binary_search', defaultManualForm('binary_search')).arguments).toEqual({
      algorithm: 'binary_search',
      values: [1, 3, 5, 7, 9, 11],
      target: 7,
    })
  })

  it('validates unsorted binary search input', () => {
    const form = defaultManualForm('binary_search')
    form.values = '1, 9, 5'
    expect(() => buildManualPayload('binary_search', form)).toThrow('升序')
  })

  it('returns linked list values without a backend command', () => {
    expect(buildManualPayload('linked_list', defaultManualForm('linked_list'))).toEqual({
      algorithm: 'linked_list',
      linkedList: ['A', 'B', 'C'],
    })
  })

  it('rejects partial edge rows', () => {
    const form = defaultManualForm('bfs')
    form.edges.push({ source: 'D', target: '', weight: '' })
    expect(() => buildManualPayload('bfs', form)).toThrow('第 4 条边缺少起点或终点')
  })

  it('exposes a label for every algorithm', () => {
    for (const item of manualAlgorithmOptions) {
      expect(buildManualPayload(item.value as ManualAlgorithm, defaultManualForm(item.value)).algorithm)
        .toBe(item.value)
    }
  })
})
