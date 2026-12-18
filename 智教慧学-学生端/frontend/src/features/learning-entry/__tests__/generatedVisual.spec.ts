import { describe, expect, it } from 'vitest'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import GeneratedVisual from '../generated/GeneratedVisual.vue'
import GeneratedFallback from '../generated/GeneratedFallback.vue'
import { normalizeGeneratedSteps } from '../lesson/layout'
import { paginateSteps, pageIndexForStep } from '../generated/stepsPagination'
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
    expect(doc).toContain('--color-primary:#973760')
    expect(doc).toContain('html[data-theme="dark"]')
    expect(doc).toContain('--color-primary:#f0adc8')
    expect(doc).toContain('.gv-canvas')
    expect(doc).toContain('.gv-card')
    expect(doc).toContain('d.type!=="theme"')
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

  it('renders structured steps with standard blocks instead of iframe', async () => {
    const stepScene = {
      ...scene,
      presentation: 'steps' as const,
      html: undefined,
      steps: [
        { title: '初始化', detail: '设置 i=0，j=-1', state: ['i=0', 'j=-1'] },
        { title: '比较', detail: '比较当前字符', branch: '相等 → 推进' },
        { title: '回退', detail: '失配时 j 回到 next[j]' },
      ],
    }
    const html = await renderToString(h(GeneratedVisual, { scene: stepScene, active: true }))
    expect(html).not.toContain('<iframe')
    expect(html).toContain('初始化')
    expect(html).toContain('比较当前字符')
    expect(html).toContain('相等 → 推进')
    expect(html).toContain('上一步')
    expect(html).toContain('下一步')
    expect(html).toContain('重置')
  })

  it('renders a text-step fallback with retry when generation fails', async () => {
    const html = await renderToString(h(GeneratedFallback, {
      fallback: {
        title: 'KMP 流程',
        message: '互动图示生成失败，已改用文字步骤',
        steps: [
          { title: '初始化', detail: 'i=0，j=-1' },
          { title: '比较', detail: '比较 P[i] 与 P[j]' },
          { title: '回退', detail: 'j = next[j]' },
        ],
      },
    }))
    expect(html).toContain('互动图示生成失败，已改用文字步骤')
    expect(html).toContain('比较 P[i] 与 P[j]')
    expect(html).toContain('重试生成')
  })
})

describe('generated steps validation and pagination', () => {
  it('accepts merged substeps and rejects placeholder-only steps', () => {
    const steps = normalizeGeneratedSteps([
      { title: '准备', detail: '', substeps: [{ detail: '写入 next[0] = -1' }, { detail: '设置 j = 0' }] },
      { title: '比较', detail: '比较字符', state: ['i=4', 'j=2'] },
      { title: '回退', detail: '失配时 j 回到 next[j]', branch: '不相等' },
    ])
    expect(steps).toHaveLength(3)
    expect(steps?.[0].substeps).toHaveLength(2)
    expect(normalizeGeneratedSteps([{ title: '开始' }, { title: '结束' }])).toBeUndefined()
    expect(normalizeGeneratedSteps([{ title: '步骤', detail: '' }])).toBeUndefined()
  })

  it('paginates 3 to 8 steps per page without losing steps', () => {
    const heights = Array.from({ length: 9 }, () => 50)
    const pages = paginateSteps(heights, 230)
    expect(pages).toEqual([
      { start: 0, end: 3 },
      { start: 3, end: 6 },
      { start: 6, end: 9 },
    ])
    expect(pageIndexForStep(pages, 7)).toBe(2)
    const long = Array.from({ length: 20 }, () => 30)
    const longPages = paginateSteps(long, 300)
    expect(longPages.every(page => page.end - page.start >= 3 && page.end - page.start <= 8)).toBe(true)
    expect(longPages[0].start).toBe(0)
    expect(longPages[longPages.length - 1].end).toBe(20)
  })
})
