import { describe, expect, it } from 'vitest'
import { renderLearningMarkdown } from '../learningMarkdown'

describe('学习资料与辅导 Markdown', () => {
  it('把栈资料中的强调标记渲染为粗体', () => {
    const result = renderLearningMarkdown('**栈**（stack）是只允许在**一端**进行插入和删除操作的线性表。遵循**后进先出**原则。')
    expect(result).toContain('<strong>栈</strong>')
    expect(result).toContain('<strong>一端</strong>')
    expect(result).toContain('<strong>后进先出</strong>')
    expect(result).not.toContain('**')
  })

  it('保留步骤列表、换行与代码中的比较运算', () => {
    const result = renderLearningMarkdown('1. 进栈\n2. 检查栈顶\n\n`top < size`\n下一步')
    expect(result).toContain('<ol>')
    expect(result).toContain('<li>进栈</li>')
    expect(result).toContain('<code>top &lt; size</code><br>')
  })

  it('原始 HTML、脚本链接与远程图片不能执行或自动加载', () => {
    const result = renderLearningMarkdown('<img src=x onerror=alert(1)>\n\n[危险](javascript:alert(1))\n\n![示意图](https://example.invalid/tracker.png)')
    expect(result).toContain('&lt;img')
    expect(result).not.toContain('<img')
    expect(result).not.toContain('href="javascript:')
    expect(result).toContain('示意图')
  })

  it('允许带出处的普通链接并隔离新窗口', () => {
    const result = renderLearningMarkdown('[资料](https://example.invalid/stack?a=1&b=2)')
    expect(result).toContain('href="https://example.invalid/stack?a=1&amp;b=2"')
    expect(result).toContain('rel="noopener noreferrer"')
  })
})
