import { describe, expect, it } from 'vitest'
import { parseRound, rememberQuestion, roundKey } from '../practiceRound'

describe('本轮排除与暂时跳过', () => {
  it('出现/跳过均排除，保存恢复不改变学习判分', () => {
    let round = rememberQuestion(parseRound(null), 1, true)
    round = rememberQuestion(round, 2)
    round = rememberQuestion(round, 1, true)
    expect(parseRound(JSON.stringify(round))).toEqual({ seen: [1, 2], skipped: [1] })
  })
  it('账号、课程、试卷隔离，同一知识点集合与顺序无关', () => {
    expect(roundKey(1, 2, ['栈', '队列'])).toBe(roundKey(1, 2, ['队列', '栈']))
    expect(roundKey(1, 2, [])).not.toBe(roundKey(2, 2, []))
    expect(roundKey(1, 2, [])).not.toBe(roundKey(1, 3, []))
    expect(roundKey(1, 2, [])).not.toBe(roundKey(1, 2, [], 4))
  })
  it('损坏缓存和非法ID不会扩大跳过状态', () => {
    expect(parseRound('{')).toEqual({ seen: [], skipped: [] })
    expect(parseRound('{"seen":[1,-1,"2"],"skipped":[1,3]}')).toEqual({ seen: [1], skipped: [1] })
  })
})
