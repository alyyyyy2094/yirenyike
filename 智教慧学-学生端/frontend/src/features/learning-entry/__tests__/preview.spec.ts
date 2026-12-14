import { describe, expect, it } from 'vitest'
import samples from '../../../../../tests/fixtures/teaching_visuals/v1/samples.json'
import { previewPath, previewQuickSort } from '../lesson/preview'
import type { PathScene, QuickSort } from '../lesson/layout'

const pathScene = samples.path_visual.result.render_hints.lesson.visuals[0] as unknown as PathScene
const pathChanged = samples.path_changed.result.render_hints.lesson.visuals[0] as unknown as PathScene
const sortScene = samples.quicksort.result.render_hints.lesson.visuals[0] as unknown as QuickSort
const sortChanged = samples.quicksort_changed.result.render_hints.lesson.visuals[0] as unknown as QuickSort

describe('本地预演与后端共享样本一致', () => {
  it('Dijkstra 改一条边后逐帧等于后端复算', () => {
    const result = previewPath(pathScene, {
      weighted_edges: [['A', 'B', 10], ['B', 'D', 2], ['A', 'C', 5], ['C', 'D', 3]],
    })
    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(result.scene).toEqual(pathChanged)
  })

  it('完整快排改数组后逐帧等于后端复算', () => {
    const result = previewQuickSort(sortScene, { values: [5, 3, 8, 4, 2] })
    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(result.scene).toEqual(sortChanged)
  })

  it('拒绝多条边同时修改、未知字段和未变化条件', () => {
    const multiple = previewPath(pathScene, {
      weighted_edges: [['A', 'B', 10], ['B', 'D', 3], ['A', 'C', 5], ['C', 'D', 3]],
    })
    expect(multiple.ok).toBe(false)
    const unknown = previewPath(pathScene, { algorithm: 'bfs' })
    expect(unknown.ok).toBe(false)
    const same = previewPath(pathScene, { start: 'A' })
    expect(same.ok).toBe(false)
    if (!same.ok) expect(same.message).toContain('相同')
  })

  it('拒绝越界数组和超过帧数的预演', () => {
    expect(previewQuickSort(sortScene, { values: [1] }).ok).toBe(false)
    expect(previewQuickSort(sortScene, { values: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] }).ok).toBe(true)
    expect(previewQuickSort(sortScene, { algorithm: 'quick_sort' }).ok).toBe(false)
  })

  it('路径终点不在边表时拒绝，不补造节点', () => {
    const result = previewPath(pathScene, { target_vertex: 'Z' })
    expect(result.ok).toBe(false)
    if (!result.ok) expect(result.message).toContain('终点不在边表')
  })
})
