import { describe, expect, it } from 'vitest'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import GeneratedVisual from '../generated/GeneratedVisual.vue'
import {
  buildSandboxDocument,
  clampVisualHeight,
  htmlBytes,
  isGeneratedHtmlValid,
} from '../generated/sandboxDocument'

const scene = {
  kind: 'generated' as const,
  artifact_id: 'gv-1',
  title: '动手试试：用 ababa 推 next 数组',
  html: '<style>.row{display:flex}</style><div>ababa</div><script>document.title="ok"</script>',
  height: 360,
  defaultOpen: true,
  illustrative: false,
  anchor_quote: '看 i=4：ababa 的前缀 aba 和后缀 aba 相等',
}

describe('sandboxDocument', () => {
  it('wraps fragment with CSP, host theme and resize bridge', () => {
    const doc = buildSandboxDocument(scene.html, { channel: 'chan-1', theme: 'dark' })
    expect(doc).toContain('Content-Security-Policy')
    expect(doc).toContain("default-src 'none'")
    expect(doc).toContain("connect-src 'none'")
    expect(doc).toContain('data-theme="dark"')
    expect(doc).toContain(scene.html)
    expect(doc).toContain('chan-1')
    expect(doc).toContain('ResizeObserver')
    expect(doc).toContain('postMessage')
  })

  it('rejects document tags and oversized html', () => {
    expect(isGeneratedHtmlValid('<div>ok</div>')).toBe(true)
    expect(isGeneratedHtmlValid('<!doctype html><div>bad</div>')).toBe(false)
    expect(isGeneratedHtmlValid('<html><body>x</body></html>')).toBe(false)
    expect(isGeneratedHtmlValid('<div>' + 'a'.repeat(25000) + '</div>')).toBe(false)
    expect(htmlBytes('<div>测</div>')).toBeGreaterThan(10)
  })

  it('clamps visual height', () => {
    expect(clampVisualHeight(100)).toBe(180)
    expect(clampVisualHeight(900)).toBe(720)
    expect(clampVisualHeight(360)).toBe(360)
  })
})

describe('GeneratedVisual', () => {
  it('does not mount an iframe while collapsed', async () => {
    const html = await renderToString(h(GeneratedVisual, { scene, active: false }))
    expect(html).toContain(scene.title)
    expect(html).toContain('展开')
    expect(html).not.toContain('<iframe')
  })

  it('mounts a sandboxed iframe without allow-same-origin when expanded', async () => {
    const html = await renderToString(h(GeneratedVisual, { scene, active: true }))
    expect(html).toContain('<iframe')
    expect(html).toContain('sandbox="allow-scripts"')
    expect(html).not.toContain('allow-same-origin')
    expect(html).toContain('referrerpolicy="no-referrer"')
  })

  it('shows an illustrative badge and hides invalid content', async () => {
    const illustrative = { ...scene, illustrative: true }
    const html = await renderToString(h(GeneratedVisual, { scene: illustrative, active: false }))
    expect(html).toContain('示意')
    const invalid = { ...scene, html: '<html><body>bad</body></html>' }
    const broken = await renderToString(h(GeneratedVisual, { scene: invalid, active: true }))
    expect(broken).not.toContain('<iframe')
    expect(broken).toContain('互动图内容不可用')
  })
})
