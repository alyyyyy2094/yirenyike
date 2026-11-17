import { describe, expect, it } from 'vitest'
import { conversationAnswer, conversationIntent, exampleSubject, explicitDrawing, learningSupportRequest } from '../conversationIntent'

describe('工作台消息分流', () => {
  it('个人补学进入证据工具链，保留副驾的步骤核对与普通问题', () => {
    for (const text of ['我总错 BFS，带我补一下', '广度优先搜索入队时老是漏记，帮我补一下', '根据我的学情，中序遍历哪里薄弱']) {
      expect(learningSupportRequest(text), text).toBe(true)
    }
    for (const text of ['BFS 为什么用队列', '核对我总错的 BFS 第2步', '我总错 BFS，边表 A-B 怎么画', 'Python 总错，补一下']) {
      expect(learningSupportRequest(text), text).toBe(false)
    }
  })
  it('识别教材、演算、阅读、换题、补练和提示', () => {
    expect(conversationIntent('帮我查一下教材。')).toBe('reference')
    expect(conversationIntent('给我看一张图')).toBe('example')
    expect(conversationIntent('我读完了，进入练习')).toBe('read')
    expect(conversationIntent('给我一道新题')).toBe('next')
    expect(conversationIntent('再练一题')).toBe('practice')
    expect(conversationIntent('能给我一个提示吗？')).toBe('help')
  })

  it('识别口语画图请求，并将图解问题留给辅导', () => {
    for (const request of ['能给我画图吗', '能给我画个图吗？', '可以帮我画一下吗？', '能不能给我画个 BFS 的图？',
      '请帮我演示一下广度优先搜索', '帮我画一棵哈夫曼树', '我想要看一下队列变化']) {
      expect(conversationIntent(request), request).toBe('example')
    }
    expect(exampleSubject('给我画个 BFS 图')).toBe('bfs')
    expect(exampleSubject('帮我画一棵哈夫曼树')).toBe('huffman')
    expect(exampleSubject('能给我画图吗')).toBeUndefined()
    expect(conversationIntent('为什么这张图会重复入队？')).toBe('question')
    expect(conversationIntent('这个图为什么画成这样？')).toBe('question')
  })

  it('把带边表和起点的长句交给绘图提取，不误判普通疑问', () => {
    expect(explicitDrawing('A–B、A–C、B–D、C–D，从 A 开始，画到 D 第一次入队')).toBe(true)
    expect(explicitDrawing('画一下 A-B、A-C、B-D，从 A 开始')).toBe(true)
    expect(explicitDrawing('为什么 A-B 这条边会重复入队？')).toBe(false)
    expect(explicitDrawing('A–B、A–C，从 A 开始')).toBe(false)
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
