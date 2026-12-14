import { expect, it } from 'vitest'
import { answerBlocks } from '../answerBlocks'

const demo = { id: 'a', type: 'simulate_example', label: '', algorithm: 'bfs', raw: { steps: [{ text: '初始化' }, { text: '访问邻居' }] } }
it('演示跟随具体步骤且只出现一次', () => {
  const result = answerBlocks('BFS 简介\n\n第二步，访问邻居。\n\n总结', [demo])
  expect(result[1]).toMatchObject({ tools: [demo], step: 1 })
  expect(result[2].text).toBe('总结')
  expect(result.flatMap(b => b.tools)).toEqual([demo])
})
it('不匹配代码块或无关步骤', () => {
  const text = '~~~\nBFS\n~~~\n\n第二步，交换位置。'
  expect(answerBlocks(text, [demo])[0]).toMatchObject({ text, tools: [demo] })
})
it('不同算法按讲解顺序呈现，引用留在文末', () => {
  const dfs = { ...demo, id: 'b', algorithm: 'dfs' }
  const source = { id: 'c', type: 'find_reference', label: '' }
  expect(answerBlocks('深度优先\n\n广度优先\n\n比较', [demo, source, dfs]).flatMap(b => b.tools)).toEqual([dfs, demo, source])
})
it('步骤承接算法小标题，递归归并使用实际播放帧', () => {
  const merge = { ...demo, algorithm: 'merge_sort_full', raw: { process_steps: [{}, {}, {}] } }
  const blocks = answerBlocks('## 归并排序\n\n第三步：合并两段。\n\n复杂度分析', [merge])
  expect(blocks[1]).toMatchObject({ tools: [merge], step: 2 })
})
