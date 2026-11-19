import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import LearningTutoringHistory from '../LearningTutoringHistory.vue'
import type { LearningTutoring } from '@/api/learningRuns'

it('只有允许的目标开放追问，失败需要学生主动新请求', async () => {
  const records = [
    { id: 'first', status: 'completed', target_kind: 'current_activity', student_question: '前一问', result: { text: '已保存回答' } },
    { id: 'second', status: 'failed', target_kind: 'current_activity', student_question: '后一问', result: null },
  ] as LearningTutoring[]
  const render = (replyable: LearningTutoring[], disabled = false) => renderToString(createSSRApp({ render: () => h(LearningTutoringHistory, { records, replyable, disabled }) }))
  const readonly = await render([])
  expect(readonly).not.toContain('追问这条')
  expect(readonly).not.toMatch(/<button[^>]*>重新请求<\/button>/)
  const allowed = await render(records, true)
  expect(allowed).toContain('追问这条')
  expect(allowed).toContain('重新请求')
  expect(allowed).not.toContain('<textarea')
  expect(allowed).toContain('disabled')
})

it('分开显示当前讲解与补充来源，安全展示出处及读取失败', async () => {
  const record = { id: 'fixture:record', target_kind: 'submitted_attempt', status: 'completed', student_question: '有其他方法吗？',
    result: { text: '当前参考解法。', supplementary_text: '**补充**线性复杂度。',
      supplementary_citations: [
        { resource_id: 'public:one', title: '公开教材', source_kind: 'public', url: 'https://algs4.cs.princeton.edu/13stacks/' },
        { resource_id: 'document:two', title: '我的笔记', source_kind: 'document', url: 'javascript:alert(1)' },
      ], retrieval: { status: 'retrieved', public_status: 'unavailable' } } } as LearningTutoring
  const html = await renderToString(createSSRApp({ render: () => h(LearningTutoringHistory, { records: [record] }) }))
  expect(html).toContain('当前参考解法。')
  expect(html).toContain('查看依据')
  expect(html).toContain('<strong>补充</strong>')
  expect(html).toContain('href="https://algs4.cs.princeton.edu/13stacks/"')
  expect(html).toContain('rel="noopener noreferrer"')
  expect(html).toContain('本人可见资料')
  expect(html).toContain('本次公开教材暂未读到可用内容')
  expect(html).not.toContain('javascript:')
})
