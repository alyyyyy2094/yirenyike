import { describe, expect, it } from 'vitest'
import { sequentialListTrace } from '../lesson/sequentialList'

describe('顺序表本地复算', () => {
  it('插入后移、删除前移并保持示意地址', () => {
    const frames = sequentialListTrace([20, 30, 40, 50], ['insert:2:25', 'delete:3', 'get:1'])
    expect(frames[1].array).toEqual([20, 25, 30, 40, 50])
    expect(frames[1].moved).toEqual([1, 2, 3, 4])
    expect(frames[2].array).toEqual([20, 25, 40, 50])
    expect(frames[3].array).toEqual([20, 25, 40, 50])
    expect(frames[1].addresses).toEqual([1000, 1004, 1008, 1012, 1016])
  })

  it('非法位置报错', () => {
    expect(() => sequentialListTrace([1, 2], ['delete:5'])).toThrow()
    expect(() => sequentialListTrace([1, 2], ['insert:9:3'])).toThrow()
  })
})
