import { describe, expect, it } from 'vitest'
import samples from '../../../../../tests/fixtures/teaching_visuals/v1/samples.json'
import {
  binaryInsertSteps,
  binarySearchSteps,
  bubbleSortSteps,
  circularQueueSteps,
  complexityGrowthSteps,
  doublyLinkedSteps,
  heapSortSteps,
  insertionSortSteps,
  linkedListSteps,
  mergeSortSteps,
  queueSteps,
  radixSortSteps,
  selectionSortSteps,
  shellSortSteps,
  stackSteps,
} from '../lesson/stepTraces'

function raw(key: string) {
  return (samples as any)[key].result.artifacts[0].data as Record<string, unknown>
}
function steps(key: string) {
  return raw(key).steps as Array<Record<string, unknown>>
}
function finalValues(rows: Array<Record<string, unknown>>) {
  return rows[rows.length - 1]!.values as number[]
}

describe('前端本地复算与后端样本一致', () => {
  it('折半查找逐帧一致', () => {
    expect(binarySearchSteps([1, 3, 5, 7, 9], 7)).toEqual(steps('search'))
    expect(binarySearchSteps([1, 3, 5, 7, 9], 3)).toEqual(steps('search_changed'))
  })

  it('栈保留每步栈内容、出栈值与栈顶', () => {
    const semantic = (rows: Array<Record<string, unknown>>) => rows.map(row => ({
      number: row.number, stack: row.stack, popped: row.popped, top: row.top,
    }))
    expect(semantic(stackSteps(['push:A', 'push:B', 'pop']))).toEqual(semantic(steps('stack')))
  })

  it('队列与循环队列逐帧一致', () => {
    const queue = queueSteps([1, 2, null])
    expect(queue.map(row => ({ number: row.number, text: row.text, queue: row.queue, removed: row.removed })))
      .toEqual([
        { number: 1, text: '把 1 加入队尾。', queue: [1], removed: null },
        { number: 2, text: '把 2 加入队尾。', queue: [1, 2], removed: null },
        { number: 3, text: '从队首移出 1。', queue: [2], removed: 1 },
      ])
    const circular = circularQueueSteps(3, [1, 2, null, 3, 4])
    expect(circular.map(row => ({ front: row.front, rear: row.rear, count: row.count, slots: row.slots })))
      .toEqual([
        { front: 0, rear: 1, count: 1, slots: [1, null, null] },
        { front: 0, rear: 2, count: 2, slots: [1, 2, null] },
        { front: 1, rear: 2, count: 1, slots: [null, 2, null] },
        { front: 1, rear: 0, count: 2, slots: [null, 2, 3] },
        { front: 1, rear: 1, count: 3, slots: [4, 2, 3] },
      ])
  })

  it('单链表和双链表保留节点顺序与指针更新', () => {
    expect(linkedListSteps(['A', 'B', 'C'])).toEqual([
      { text: '访问 A，沿 next 继续。', list_values: ['A', 'B', 'C'], active_index: 0 },
      { text: '访问 B，沿 next 继续。', list_values: ['A', 'B', 'C'], active_index: 1 },
      { text: '访问 C，沿 next 继续。', list_values: ['A', 'B', 'C'], active_index: 2 },
    ])
    const linked = doublyLinkedSteps(['A', 'B', 'C'], 'insert_after', 'A', 'X')
    expect(linked.map(row => row.pointer)).toEqual([
      'A.next=X', 'X.prev=A', 'X.next=B', 'B.prev=X', '完成',
    ])
    expect((linked[linked.length - 1]!.order as string[])).toEqual(['A', 'X', 'B', 'C'])
  })

  it('基础排序逐趟结果与后端一致', () => {
    expect(bubbleSortSteps([3, 1, 2]).map(row => row.values))
      .toEqual([[3, 1, 2], [1, 2, 3], [1, 2, 3]])
    expect(insertionSortSteps([3, 1, 2]).map(row => row.values)).toEqual([[3, 1, 2], [1, 3, 2], [1, 2, 3]])
    expect(selectionSortSteps([5, 3, 8, 4, 2]).map(row => row.values))
      .toEqual([[5, 3, 8, 4, 2], [2, 3, 8, 4, 5], [2, 3, 8, 4, 5], [2, 3, 4, 8, 5], [2, 3, 4, 5, 8]])
    expect(finalValues(shellSortSteps([7, 3, 9, 1, 5, 2, 8]))).toEqual([1, 2, 3, 5, 7, 8, 9])
    expect(finalValues(binaryInsertSteps([3, 7, 9, 1, 5, 2, 8]))).toEqual([1, 2, 3, 5, 7, 8, 9])
    expect(finalValues(heapSortSteps([8, 4, 5, 3, 2]))).toEqual([2, 3, 4, 5, 8])
    expect(finalValues(mergeSortSteps([3, 5, 4, 8, 2]))).toEqual([2, 3, 4, 5, 8])
    expect(finalValues(radixSortSteps([21, 13, 5, 8]))).toEqual([5, 8, 13, 21])
  })

  it('复杂度增长按规模给出四种理论量级', () => {
    expect(complexityGrowthSteps([8, 16]).map(row => row.counts)).toEqual([
      [{ name: 'log₂ n', order: 'O(log n)', count: 3 }, { name: 'n', order: 'O(n)', count: 8 },
        { name: 'n log₂ n', order: 'O(n log n)', count: 24 }, { name: 'n²', order: 'O(n²)', count: 64 }],
      [{ name: 'log₂ n', order: 'O(log n)', count: 4 }, { name: 'n', order: 'O(n)', count: 16 },
        { name: 'n log₂ n', order: 'O(n log n)', count: 64 }, { name: 'n²', order: 'O(n²)', count: 256 }],
    ])
  })

  it('合法性检查保留可读错误', () => {
    expect(() => binarySearchSteps([5, 1], 3)).toThrow('非降序')
    expect(() => queueSteps([])).not.toThrow()
    expect(() => circularQueueSteps(1, [1])).toThrow('容量')
    expect(() => stackSteps(['pop'])).not.toThrow()
    expect(() => doublyLinkedSteps(['A'], 'delete', 'A')).toThrow('不能为空')
  })
})
