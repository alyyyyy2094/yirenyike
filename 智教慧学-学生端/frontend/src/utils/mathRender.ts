// 数学渲染共享工具。调用约定是"先 marked.parse 再替换数学段"——marked 会把数学式
// 里的 < > & 转成 HTML 实体，KaTeX 解析到 & 直接报错（throwOnError:false 下红字回退
// 显示 &gt; 原文），所以喂给 KaTeX 前必须还原实体；KaTeX 输出自身是转义过的安全 HTML
import katex from 'katex'
import 'katex/dist/katex.min.css'

export function renderKatex(math: string, displayMode: boolean): string {
  const raw = math.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
  try {
    return katex.renderToString(raw.trim(), { displayMode, throwOnError: false })
  } catch {
    return displayMode ? `$$${math}$$` : `$${math}$`
  }
}
