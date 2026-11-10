import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { expect, it } from 'vitest'
import CourseRoutePanel from '../CourseRoutePanel.vue'
import type { CourseRoute } from '@/api/learningRuns'

const route = {
  status: 'resolved',
  message: '已汇总 2 章 4 个小节；路线下一步：第1章 1.1。',
  course_id: 1,
  course_name: '数据结构',
  chapters: [
    {
      chapter_uid: 'u-1', chapter_name: '第1章 绪论',
      progress: { total: 2, completed: 0, in_progress: 1, not_started: 1, verified: 0 },
      route: {
        phases: [], total_minutes: 40, estimated_sessions: 2, minutes_per_session: 20,
        next_step: null, message: '本章还有 2 个小节待推进。',
      },
      message: '本章还有 2 个小节待推进。',
    },
    {
      chapter_uid: 'u-6', chapter_name: '第6章 图',
      progress: { total: 2, completed: 1, in_progress: 0, not_started: 1, verified: 1 },
      route: {
        phases: [], total_minutes: 20, estimated_sessions: 1, minutes_per_session: 20,
        next_step: null, message: '本章还有 1 个小节待推进。',
      },
      message: '本章还有 1 个小节待推进。',
    },
  ],
  progress: { total: 4, completed: 1, in_progress: 1, not_started: 2, verified: 1 },
  learner: { total_sections: 4, in_progress_sections: 1, weak_sections: 1,
    review_due_sections: 0, verified_sections: 1 },
  total_minutes: 60,
  estimated_sessions: 3,
  minutes_per_session: 20,
  next_step: {
    order: 1, section_uid: 'u-1.1', section_name: '1.1 数据结构的基本概念',
    capability_id: 'section.1.1', action: 'start', reason: 'not_started', stage: 'new',
    priority: 0, estimated_minutes: 20, can_verify: true, gaps: [],
    progress: { status: 'not_started', verification_status: 'not_started', run_id: null,
      run_status: null, completion_mode: null, independent_passed: 0, required_checks: 2 },
    chapter_uid: 'u-1', chapter_name: '第1章 绪论',
  },
  route_version: 'course-route-v1',
} as CourseRoute

it('展示整门课路线、个人摘要与下一步', async () => {
  const html = await renderToString(createSSRApp({ render: () => h(CourseRoutePanel, { route }) }))
  expect(html).toContain('整门课路线')
  expect(html).toContain('数据结构 · 4 个小节')
  expect(html).toContain('共 60 分钟、约 3 次')
  expect(html).toContain('开始路线下一步：第1章 绪论 1.1 数据结构的基本概念')
  expect(html).toContain('第6章 图')
  expect(html).toContain('查看本章路线')
  expect(html).toContain('每步仍是单节任务')
})

it('多章路线使用多章标题', async () => {
  const html = await renderToString(createSSRApp({
    render: () => h(CourseRoutePanel, { route, title: '多章学习路线' }),
  }))
  expect(html).toContain('多章学习路线')
  expect(html).not.toContain('整门课路线')
})

it('没有下一步时明确提示且不渲染开始按钮', async () => {
  const empty = {
    ...route,
    next_step: null,
    message: '整门课程没有待推进的小节。',
    chapters: [],
  } as CourseRoute
  const html = await renderToString(createSSRApp({ render: () => h(CourseRoutePanel, { route: empty }) }))
  expect(html).toContain('整门课没有待推进的小节')
  expect(html).not.toContain('开始路线下一步')
})
