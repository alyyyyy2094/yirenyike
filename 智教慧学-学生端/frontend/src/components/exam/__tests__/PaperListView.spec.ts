import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import type { PaperListItem } from '@/api/exam'
import PaperListView from '../PaperListView.vue'

function paper(overrides: Partial<PaperListItem> = {}): PaperListItem {
  return {
    id: 1,
    original_filename: '2025 数据结构期末卷.pdf',
    kg_graph_id: 1,
    status: 'pending_confirm',
    error: null,
    question_count: 20,
    total_score: 100,
    ingested_count: 0,
    created_at: '2026-12-04T08:00:00Z',
    ...overrides,
  }
}

function render(props: Record<string, unknown> = {}) {
  return renderToString(createSSRApp({
    render: () => h(PaperListView, {
      loading: false,
      errorText: '',
      papers: [paper()],
      selectedId: null,
      ...props,
    }),
  }))
}

it('shows the upload hint when the list is empty', async () => {
  const html = await render({ papers: [] })
  expect(html).toContain('还没有试卷')
  expect(html).toContain('去上传试卷')
})

it('renders paper status, score and selected state', async () => {
  const html = await render({
    selectedId: 1,
    papers: [paper(), paper({ id: 2, original_filename: '模拟卷.pdf', status: 'completed' })],
  })
  expect(html).toContain('2025 数据结构期末卷.pdf')
  expect(html).toContain('待确认')
  expect(html).toContain('已落定')
  expect(html).toContain('20 题 · 共 100 分')
  expect(html).toMatch(/class="[^"]*\bpaper-row\b[^"]*"/)
  expect(html).toMatch(/class="[^"]*\bactive\b[^"]*"/)
})

it('shows an error and retry action', async () => {
  const html = await render({ errorText: '试卷清单获取失败', papers: [] })
  expect(html).toContain('试卷清单获取失败')
  expect(html).toContain('重试')
})
