import type { Page, Route } from '@playwright/test'

type Handler = unknown | ((route: Route) => Promise<void> | void)

const now = '2026-12-03T08:00:00.000Z'
const course = {
  course_id: 1,
  course_name: '数据结构',
  course_description: 'E2E 课程',
  kg_id: 1,
  created_at: now,
  updated_at: now,
}
const preferences = {
  exam_date: null,
  goal: '通过数据结构期末',
  explanation_style: 'example',
  strictness: 'socratic',
  answer_policy: 'hints_only',
  examples_first: true,
  pace: 'normal',
  personalization: true,
  process_recording_enabled: true,
}
const status = {
  status: 'resolved',
  captured_at: now,
  window_days: 30,
  course_id: 1,
  course_name: '数据结构',
  chapters: [],
  attention: [],
  learner: {
    review_due: 0,
    answered: 0,
    correct: 0,
    accuracy: null,
    active_runs: 0,
    paused_runs: 0,
    weak_nodes: [],
  },
}

const defaults: Record<string, unknown> = {
  '/auth/me': {
    id: 1,
    user_type: 'student',
    name: 'E2E 学生',
    email: 'e2e@example.com',
    gender: null,
    stu_level: null,
  },
  '/preferences': preferences,
  '/practice/courses': [course],
  '/learning/catalogs': [course],
  '/learning/courses/status': status,
  '/learning/study-plans/current': { current: null, draft: null },
  '/learning/learning-spine': {
    status: 'rejected',
    message: 'E2E 空推荐',
    course_id: 1,
    primary_action: null,
    review_due: 0,
    weak_nodes: [],
  },
  '/learning/calendar': { start_date: '2026-11-30', today: '2026-12-03', days: [], streak: 0 },
  '/learning/weekly': {
    week_start: '2026-11-30',
    this_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
    last_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
  },
  '/learning/runs': [],
  '/learning/workspace/runtime/conversations': [],
  '/learning/workspace/runtime/rollout': {
    target_version: 'test', control_version: 'test', canary_percent: 0, salt: '', drain_enabled: false,
    authority: {
      authoritative_version: 'test', authority_owner: 'test', default_target_version: 'test',
      formal_write_entry: '', versions: [],
    },
  },
  '/learning/reflections': { course_id: 1, items: [], total: 0 },
  '/ocr/limits': { max_file_mb: 20, max_files: 3, max_total_mb: 50, pdf_batch_pages: 20 },
  '/practice/question-status': { status: {} },
  '/operation/status': { total: 0, right: 0, wrong: 0, untouched: 0, per_question: {} },
  '/learning/mastery/batch': { masteries: {} },
  '/learning/time-log': { recorded: 0 },
  '/learning/process-events': { accepted: 1, ignored: 0, rejected: 0 },
  '/learning/ability-profile': {
    items: [],
    summary: { total_items: 0, by_status: {}, by_dimension: {} },
    dimensions: [],
  },
  '/learning/evidence/snapshot': {
    course_id: 1,
    captured_at: now,
    evidence_version: 'ev-e2e',
    personalization_enabled: true,
    facts: [],
    hypotheses: [],
    unknowns: [],
    counts: {
      verified_sections: 0, verified_methods: 0, learned_methods: 0,
      observed_difficulty: 0, pending_verification: 0, unknown_sections: 0,
    },
    note: 'E2E 证据快照',
  },
  '/learning/misconception/match': { status: 'none', message: '证据不够', candidates: [] },
  '/learning/misconception/feedback': {
    recorded: true, choice: 'confirmed', rule_ids: [], own_words_saved: false,
    message: '已记录你的确认；仅作为本人错因反馈。',
  },
  '/practice/questions': [],
  '/practice/next-question': {
    question: null,
    stats: { total: 0, untouched: 0, wrong: 0, skipped: 0, done_right: 0, served_tier: 'untouched' },
    reason_code: 'session_exhausted',
  },
  '/visual-apps/preferences': json({}, 404),
  '/review/due': { items: [], total: 0 },
  '/review/forecast': [],
}

function normalizePath(path: string): string {
  return path.replace(/^\/api/, '')
}

export async function mockApi(page: Page, handlers: Record<string, Handler> = {}) {
  await page.addInitScript(() => {
    if (window !== window.top) return
    // 带 sub 的测试 JWT，便于账号隔离缓存按 student:1 分区；接口仍全部由 mock 提供。
    localStorage.setItem('token', 'eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0.')
    localStorage.setItem('userRole', 'student')
  })

  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = normalizePath(url.pathname)
    const key = `${request.method()} ${path}`
    const candidate = handlers[key] ?? handlers[path] ?? defaults[path]
    if (candidate === undefined) {
      // 未建模的接口不能被静默当成 200 空对象，否则页面缺口会被 E2E 掩盖。
      await route.fulfill({
        status: 500,
        json: { detail: `E2E 未建模接口：${key}；请在 mockApi handlers/defaults 中补充。` },
      })
      return
    }
    if (typeof candidate === 'function') {
      await (candidate as (route: Route) => Promise<void> | void)(route)
      return
    }
    await route.fulfill({ status: 200, json: candidate })
  })
}

export function json(body: unknown, status = 200) {
  return (route: Route) => route.fulfill({ status, json: body })
}
