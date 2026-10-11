import { describe, expect, it } from 'vitest'
import { renderKatex } from '../mathRender'

describe('renderKatex（marked 后置数学渲染的实体还原）', () => {
  it('HTML 实体还原后与原文渲染结果一致（&gt; 不再红字报错）', () => {
    expect(renderKatex('n &gt; 0', false)).toBe(renderKatex('n > 0', false))
    expect(renderKatex('a &lt; b \\land b &gt; 0', false)).toBe(renderKatex('a < b \\land b > 0', false))
    expect(renderKatex('x &amp; y', false)).toBe(renderKatex('x & y', false))
  })

  it('displayMode 透传：块级公式带 katex-display', () => {
    expect(renderKatex('n > 0', true)).toContain('katex-display')
    expect(renderKatex('n > 0', false)).not.toContain('katex-display')
  })

  it('渲染产出是公式 HTML 而非原文回退', () => {
    expect(renderKatex('n \\ge 0', false)).toContain('katex')
  })
})
