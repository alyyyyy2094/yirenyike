import { expect, it } from 'vitest'
import samples from '../../../../../tests/fixtures/teaching_visuals/v1/samples.json'
import { layout } from '../lesson/layout'

import type { RuntimeToolResult } from '../runtimeChat'

function toolsOf(result: { artifacts: unknown[] }): RuntimeToolResult[] {
  return (result.artifacts as Array<{ artifact_id: string; type: string; data: Record<string, unknown> }>).map(artifact => ({
    id: artifact.artifact_id,
    label: '演算',
    type: artifact.type,
    algorithm: typeof artifact.data.algorithm === 'string' ? artifact.data.algorithm : undefined,
    raw: artifact.data,
  }))
}

it('旧确定性教学视图回放时只保留正文，不再构建旧图', () => {
  const { response_text: text, artifacts, render_hints: hints } = samples.partition.result
  const tools = toolsOf({ artifacts })
  const blocks = layout(text, tools, hints)
  expect(blocks.map(block => block.text || '').join('')).toBe(text)
  expect(blocks.some(block => 'diagram' in block)).toBe(false)
  expect(blocks.flatMap(block => block.tools).map(tool => tool.id)).toEqual(tools.map(tool => tool.id))
})

it('旧 v2 布局中的旧视图被跳过且正文连续完整', () => {
  const { response_text: text, artifacts, render_hints: hints } = samples.partition.result
  const tools = toolsOf({ artifacts })
  const chars = Array.from(text)
  const view = {
    version: 2,
    length: chars.length,
    visuals: [hints.lesson.visuals[0], { ...hints.lesson.visuals[0], kind: 'steps', algorithm: 'bubble_sort' }],
    blocks: [
      { id: 'p0', kind: 'text' as const, start: 0, end: Math.floor(chars.length / 2) },
      { id: 'v0', kind: 'visual' as const, visual: 0 },
      { id: 'p1', kind: 'text' as const, start: Math.floor(chars.length / 2), end: chars.length },
      { id: 'v1', kind: 'visual' as const, visual: 1 },
    ],
  }
  const blocks = layout(text, tools, { lesson: { ...hints.lesson, ...view } })
  expect(blocks.map(block => block.text || '').join('')).toBe(text)
  expect(blocks.some(block => 'diagram' in block)).toBe(false)
})

it('generated 视觉按 v2 锚点投影并校验 HTML', () => {
  const text = '前面一段。\n\n看 i=4：ababa 的前缀 aba 和后缀 aba 相等。\n\n最后一段。'
  const tools: RuntimeToolResult[] = [{
    id: 'gv-1', type: 'generated_visual', label: '互动图示',
    raw: {
      schema_version: 'generated-visual.v1', title: '动手试试：推 next 数组',
      html: '<div>ababa</div><script>window.x=1</script>', height: 320,
      default_open: true, illustrative: false, anchor_quote: '看 i=4：ababa 的前缀 aba 和后缀 aba 相等。',
    },
  }]
  const chars = Array.from(text)
  const boundary = text.indexOf('最后一段。')
  const hints = {
    lesson: {
      version: 2, after: boundary, length: chars.length,
      visuals: [{
        kind: 'generated', artifact_id: 'gv-1', title: '动手试试：推 next 数组',
        height: 320, default_open: true, illustrative: false,
        anchor_quote: '看 i=4：ababa 的前缀 aba 和后缀 aba 相等。',
      }],
      blocks: [
        { id: 'p0', kind: 'text', start: 0, end: boundary },
        { id: 'v0', kind: 'visual', visual: 0 },
        { id: 'p1', kind: 'text', start: boundary, end: chars.length },
      ],
      links: [],
    },
  }
  const blocks = layout(text, tools, hints)
  expect(blocks.map(block => block.text || '').join('')).toBe(text)
  const generated = blocks.find(block => block.generated)
  expect(generated?.generated?.title).toBe('动手试试：推 next 数组')
  expect(generated?.generated?.defaultOpen).toBe(true)
  expect(generated?.tools).toEqual([])
})

it('generated HTML 损坏时回退正文不丢内容', () => {
  const text = '前面一段。\n\n看 i=4：ababa。\n\n最后一段。'
  const tools: RuntimeToolResult[] = [{
    id: 'gv-1', type: 'generated_visual', label: '互动图示',
    raw: {
      schema_version: 'generated-visual.v1', title: '坏图', html: '<html><body>bad</body></html>',
      height: 320, default_open: true, illustrative: false,
    },
  }]
  const chars = Array.from(text)
  const boundary = text.indexOf('最后一段。')
  const blocks = layout(text, tools, {
    lesson: {
      version: 2, after: boundary, length: chars.length,
      visuals: [{ kind: 'generated', artifact_id: 'gv-1', title: '坏图', height: 320, default_open: true }],
      blocks: [
        { id: 'p0', kind: 'text', start: 0, end: boundary },
        { id: 'v0', kind: 'visual', visual: 0 },
        { id: 'p1', kind: 'text', start: boundary, end: chars.length },
      ],
    },
  })
  expect(blocks.some(block => block.generated)).toBe(false)
  expect(blocks.map(block => block.text || '').join('')).toBe(text)
})

it('知识关联视图仍可投影且不生成算法图', () => {
  const text = '一段正文。'
  const chars = Array.from(text)
  const blocks = layout(text, [], {
    lesson: {
      version: 1, after: chars.length, length: chars.length,
      visuals: [{ kind: 'knowledge', query: '广度优先', node_id: 'n-1', graph_name: 'course', node_name: '广度优先搜索' }],
    },
  })
  const map = blocks.find(block => block.query === '广度优先')
  expect(map?.nodeId).toBe('n-1')
  expect(blocks.map(block => block.text || '').join('')).toBe(text)
})

it('纯文字偏好隐藏旧视觉工具', () => {
  const link: RuntimeToolResult = { id: 'ref', label: '材料', type: 'find_reference' }
  const sim: RuntimeToolResult = { id: 'sim', label: '演算', type: 'simulate_example', raw: { algorithm: 'bfs' } }
  const blocks = layout('正文', [sim, link], { text_only: true })
  expect(blocks[0].tools).toEqual([link])
})
