import katex from 'katex'

/**
 * 题面数学公式渲染：只把 $$..$$ / $..$ 段交给 KaTeX，其余文本一律 HTML 转义。
 *
 * 题面不做 markdown，避免把题干当富文本注入。
 */
export function renderMathText(text: string | null | undefined): string {
  if (!text) return ''
  const escapeHtml = (s: string) =>
    s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  let out = ''
  let last = 0
  const re = /\$\$([\s\S]+?)\$\$|\$([^\$\n]+?)\$/g
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    out += escapeHtml(text.slice(last, m.index))
    const math = (m[1] ?? m[2]).trim()
    try {
      out += katex.renderToString(math, { displayMode: !!m[1], throwOnError: false })
    } catch {
      out += escapeHtml(m[0])
    }
    last = m.index + m[0].length
  }
  out += escapeHtml(text.slice(last))
  return out
}
