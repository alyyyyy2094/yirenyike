import { expect, test, type Page, type Route } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

const now = '2026-12-14T08:00:00.000Z'
const url = '/learning/workspace/runtime'
const visual = samples.partition.result.render_hints.lesson.visuals[0]

function running(floor: number) {
  return {
    conversation_id: 'chat-live', turn_id: 't1', course_id: 1, status: 'running',
    revision: 1, generation: 1, execution_id: 'exec-1', wait: null, artifacts: [],
    last_event_seq: floor + 3, event_floor: floor, error: null, result: null,
    capability: 'demo', created_at: now, updated_at: now,
  }
}

function finished() {
  return {
    conversation_id: 'chat-live', turn_id: 't1', course_id: 1, status: 'finished',
    revision: 1, generation: 1, execution_id: 'exec-1', wait: null,
    artifacts: samples.partition.result.artifacts,
    last_event_seq: 12, event_floor: 0, error: null, result: samples.partition.result,
    capability: 'demo', created_at: now, updated_at: now,
  }
}

function event(seq: number, type: string, data: Record<string, unknown>) {
  return {
    protocol_version: '1.0.0', conversation_id: 'chat-live', turn_id: 't1',
    execution_id: 'exec-1', seq, type, created_at: now, data, id: `event-${seq}`,
  }
}

function sse(events: Record<string, unknown>[]) {
  return events.map(item => `event: ${item.type}\ndata: ${JSON.stringify(item)}\n\n`).join('')
}

function reconnectHandlers(firstSnapshot: () => unknown, secondSnapshot: () => unknown,
  finalSnapshot: () => unknown, events: (route: Route, call: number) => Promise<void>) {
  let snapshots = 0
  let streams = 0
  return {
    [`GET ${url}/conversations/chat-live`]: {
      id: 'chat-live', title: '运行中回合', revision: 1, course_id: 1,
      created_at: now, updated_at: now,
    },
    [`GET ${url}/turns`]: [{
      turn_id: 't1', message: '对 [6,3,8,2,7,1] 做一趟挖坑法划分',
      revision: 1, created_at: now, updated_at: now,
      snapshot: firstSnapshot(),
    }],
    [`GET ${url}/turns/t1`]: async (route: Route) => {
      snapshots += 1
      const body = snapshots === 1 ? firstSnapshot() : snapshots === 2 ? secondSnapshot() : finalSnapshot()
      await route.fulfill({ json: body })
    },
    [`GET ${url}/turns/t1/events`]: async (route: Route) => {
      streams += 1
      await events(route, streams)
    },
  }
}

async function open(page: Page) {
  await page.goto('/student/plan?conversation_id=chat-live')
  await page.waitForSelector('.runtime-chat-message.assistant', { timeout: 15000 })
}

test('运行中刷新直接接流，不重新提交回合', async ({ page }) => {
  const posts: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes(`${url}/turns`)) posts.push(request.url())
  })
  let streamQuery = ''
  const handlers = reconnectHandlers(
    () => running(5),
    finished,
    finished,
    async route => {
      streamQuery = new URL(route.request().url()).search
      await route.fulfill({
        status: 200, headers: { 'content-type': 'text/event-stream' },
        body: sse([
          event(6, 'text_preview', { text: '正在生成。' }),
          event(7, 'lesson_view_ready', { visual, lesson_version: 1 }),
          event(8, 'turn_finished', { status: 'finished' }),
        ]),
      })
    },
  )
  await mockApi(page, handlers)
  await open(page)
  expect(streamQuery).toContain('after_seq=5')
  expect(streamQuery).toContain('follow=true')
  expect(posts).toHaveLength(0)
})

test('流中断开后按游标续流，不重复提交', async ({ page }) => {
  const posts: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes(`${url}/turns`)) posts.push(request.url())
  })
  const streamQueries: string[] = []
  await mockApi(page, reconnectHandlers(
    () => running(5),
    () => running(6),
    finished,
    async (route, call) => {
      streamQueries.push(new URL(route.request().url()).search)
      await route.fulfill({
        status: 200, headers: { 'content-type': 'text/event-stream' },
        body: call === 1
          ? sse([event(6, 'text_preview', { text: '第一段。' })])
          : sse([
              event(7, 'lesson_view_ready', { visual, lesson_version: 1 }),
              event(8, 'turn_finished', { status: 'finished' }),
            ]),
      })
    },
  ))
  await open(page)
  await expect.poll(()=>streamQueries.length).toBe(2)
  expect(streamQueries[0]).toContain('after_seq=5')
  expect(streamQueries[1]).toContain('after_seq=6')
  expect(posts).toHaveLength(0)
  await expect(page.locator('.runtime-chat-message.assistant').last())
    .toContainText(samples.partition.result.response_text.slice(0, 6))
})

test('CURSOR_EXPIRED 后从新 event_floor 自动续流', async ({ page }) => {
  const posts: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes(`${url}/turns`)) posts.push(request.url())
  })
  const streamQueries: string[] = []
  let snapshots = 0
  const handlers = {
    ...reconnectHandlers(
      () => running(5),
      () => running(9),
      finished,
      async (route, call) => {
        streamQueries.push(new URL(route.request().url()).search)
        if (call === 1) {
          await route.fulfill({
            status: 409,
            json: { detail: { code: 'CURSOR_EXPIRED', message: '事件游标已过期' } },
          })
          return
        }
        await route.fulfill({
          status: 200, headers: { 'content-type': 'text/event-stream' },
          body: sse([
            event(10, 'text_preview', { text: '从快照恢复。' }),
            event(11, 'lesson_view_ready', { visual, lesson_version: 1 }),
            event(12, 'turn_finished', { status: 'finished' }),
          ]),
        })
      },
    ),
    // 覆盖 reconnectHandlers 里的快照计数器：第一次 running(5)，第二次 running(9)，第三次 finished。
    [`GET ${url}/turns/t1`]: async (route: Route) => {
      snapshots += 1
      await route.fulfill({ json: snapshots === 1 ? running(5) : snapshots === 2 ? running(9) : finished() })
    },
  }
  await mockApi(page, handlers)
  await open(page)
  await expect.poll(()=>streamQueries.length).toBe(2)
  expect(streamQueries[0]).toContain('after_seq=5')
  expect(streamQueries[1]).toContain('after_seq=9')
  expect(posts).toHaveLength(0)
})
