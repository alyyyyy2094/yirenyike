import { expect, it } from 'vitest'
import { buckets, connections, factorialFrames, growth, searchFrames, terms, violations } from '../labs/models'

it('有序数组所有区间均可查找，失败时明确返回', () => {
  const values = [3,7,12,18,23,31,45]
  for (let x = 0; x < 50; x++) {
    const frames = searchFrames(values,x)
    const last = frames[frames.length-1]
    expect(last.line === 2 ? last.mid : -1).toBe(values.indexOf(x))
    if (last.line === 5) expect(last.lo).toBeGreaterThan(last.hi)
  }
})
it('递归保留每帧快照并正确退栈', () => {
  const frames = factorialFrames(6)
  expect(frames[5].stack).toEqual([6,5,4,3,2,1])
  expect(frames[11].stack).toEqual([])
  expect(frames[11].note).toContain('720')
})
it('表长变化后不丢元素，槽位按余数计算', () => {
  for (let size=3; size<=11; size++) {
    const rows = buckets(size)
    expect(rows.flat()).toHaveLength(5)
    rows.forEach((row,i) => row.forEach(v=>expect(v%size).toBe(i)))
  }
  expect(buckets(7)[3]).toHaveLength(5)
})
it('检查非根节点、相等值与深层逆序', () => {
  expect(violations([15,9,6,3,8,5,2])).toEqual([])
  expect(violations([15,8,6,3,9,6,2])).toEqual([4])
})
it('增长量按理论函数计算', () => {
  expect(growth.map(g=>g.fn(16))).toEqual([4,16,64,256])
})
it('关联节点都有解释且均可继续探索', () => {
  for (const name of Object.values(connections).flat()) {
    expect(terms[name]).toBeTruthy()
    expect(connections[name].length).toBeGreaterThan(0)
  }
})
