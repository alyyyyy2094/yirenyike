import { describe, expect, it } from 'vitest'
import { sandbox, validSnapshot } from '../runtime'

describe('实验宿主', () => {
  it('把策略放在脚本之前，频道不能注入标记', () => {
    const html = sandbox('<script>run()</script>', 'id-1')
    expect(html.indexOf("connect-src 'none'")).toBeLessThan(html.indexOf('<script>'))
    expect(html).toContain("form-action 'none'")
    expect(() => sandbox('', '</script>')).toThrow()
  })
  it('接受结构化观察，拒绝脚本、凭证、链接、循环和过量数据', () => {
    expect(validSnapshot({ stack: [1, 3], top: 1, note:'已入栈' })).toBe(true)
    const cycle: Record<string,unknown> = {}
    cycle.self = cycle
    for (const x of [cycle, [], null, {x:'https://a.b'}, {token:'1'}, {x:'<script>'},
      {x:Infinity}, {x:Array(100).fill('思考'.repeat(50))}]) expect(validSnapshot(x)).toBe(false)
  })
})
