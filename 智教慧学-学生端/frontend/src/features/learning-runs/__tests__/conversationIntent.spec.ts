import { describe, expect, it } from 'vitest'
import { conversationAnswer, conversationIntent } from '../conversationIntent'

describe('工作台消息分流', () => {
  it('识别教材、演算、阅读、换题、补练和提示', () => {
    expect(conversationIntent('帮我查一下教材。')).toBe('reference')
    expect(conversationIntent('给我看一张图')).toBe('example')
    expect(conversationIntent('我读完了，进入练习')).toBe('read')
    expect(conversationIntent('给我一道新题')).toBe('next')
    expect(conversationIntent('再练一题')).toBe('practice')
    expect(conversationIntent('能给我一个提示吗？')).toBe('help')
  })

  it('用当前题的选项与字段核对作答，保留疑问作为对话', () => {
    expect(conversationIntent('P 为什么不能再入队？')).toBe('question')
    expect(conversationAnswer('我选 Ｂ。', ['A', 'B'], 0)).toBe('B')
    expect(conversationAnswer('我选 C', ['A', 'B'], 0)).toBeUndefined()
    expect(conversationAnswer('是 B 吗？', ['A', 'B'], 0)).toBeUndefined()
    expect(conversationAnswer('答案是 01， 10', [], 2)).toBe('01,10')
    expect(conversationAnswer('01', [], 2)).toBeUndefined()
  })
})
