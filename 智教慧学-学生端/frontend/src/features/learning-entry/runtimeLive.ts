import type { RuntimeEvent } from '@/api/teachingRuntime'
import { activityFromEvent, recordActivity, type RuntimeActivity } from './runtimeActivity'
import { parseAnswerBasis, type RuntimeAnswerBasis } from './runtimeChat'

export interface RuntimeLiveView {
  kind: 'partition' | 'traversal' | 'path' | 'quicksort' | 'steps'
  scene: Record<string, unknown>
  provisional?: boolean
}

export interface LessonAnchor {
  start: number
  end: number
  artifact_id: string
  frame_id?: string
  entities?: string[]
}

export interface RuntimeLiveReply {
  text: string
  steps: RuntimeActivity[]
  views: RuntimeLiveView[]
  pendingViews: RuntimeLiveView[]
  anchors: LessonAnchor[]
  notice?: string
  answerBasis?: RuntimeAnswerBasis
}

export const MAX_LIVE_VIEWS = 2
const VIEW_KINDS = new Set(['partition', 'traversal', 'path', 'quicksort', 'steps'])

export function createLiveReply(): RuntimeLiveReply {
  return { text: '', steps: [], views: [], pendingViews: [], anchors: [] }
}

function artifactId(view: RuntimeLiveView) {
  return typeof view.scene.artifact_id === 'string' ? view.scene.artifact_id : ''
}

function upsert(views: RuntimeLiveView[], view: RuntimeLiveView) {
  const id = artifactId(view)
  const index = id ? views.findIndex(item => artifactId(item) === id) : -1
  return index >= 0
    ? views.map((item, position) => position === index ? view : item)
    : [...views, view]
}

function remove(views: RuntimeLiveView[], id: string) {
  return id ? views.filter(item => artifactId(item) !== id) : []
}

/** 首屏最多同时激活两个完整视图；其余保留为 deferred，由终态快照展开。 */
export function activeLiveViews(live: RuntimeLiveReply) {
  return live.views.slice(-MAX_LIVE_VIEWS)
}

export function deferredLiveViews(live: RuntimeLiveReply) {
  return live.views.slice(0, Math.max(0, live.views.length - MAX_LIVE_VIEWS))
}

function viewFromVisual(visual: unknown, provisional: boolean): RuntimeLiveView | null {
  if (!visual || typeof visual !== 'object') return null
  const scene = visual as Record<string, unknown>
  const kind = String(scene.kind || '')
  const frames = scene.frames
  const id = scene.artifact_id
  if (!VIEW_KINDS.has(kind) || !Array.isArray(frames) || !frames.length
    || typeof id !== 'string' || !id) return null
  return { kind: kind as RuntimeLiveView['kind'], scene, provisional }
}

function viewFromEvent(event: RuntimeEvent): RuntimeLiveView | null {
  return viewFromVisual(event.data.visual, event.data.provisional === true)
}

function viewsFromEvent(event: RuntimeEvent): RuntimeLiveView[] {
  const provisional = event.data.provisional === true
  if (!Array.isArray(event.data.visuals)) {
    const single = viewFromEvent(event)
    return single ? [single] : []
  }
  return event.data.visuals
    .map(item => viewFromVisual(item, provisional))
    .filter((view): view is RuntimeLiveView => view !== null)
}

function anchorsFromEvent(data: Record<string, unknown>): LessonAnchor[] {
  if (!Array.isArray(data.anchors)) return []
  const anchors: LessonAnchor[] = []
  for (const raw of data.anchors) {
    if (!raw || typeof raw !== 'object') continue
    const row = raw as Record<string, unknown>
    const start = Number.isInteger(row.start) ? row.start as number : null
    const end = Number.isInteger(row.end) ? row.end as number : null
    if (start === null || end === null || start < 0 || end < start
      || typeof row.artifact_id !== 'string' || !row.artifact_id) continue
    const entities = Array.isArray(row.entities)
      ? row.entities.filter((item): item is string => typeof item === 'string').slice(0, 6)
      : []
    anchors.push({
      start, end, artifact_id: row.artifact_id,
      ...(typeof row.frame_id === 'string' && row.frame_id ? { frame_id: row.frame_id } : {}),
      ...(entities.length ? { entities } : {}),
    })
  }
  return anchors.sort((left, right) => left.start - right.start || left.end - right.end)
}

/** 把已就绪视图从安全缓冲放入正式流式气泡；终态快照仍会覆盖。 */
export function flushPendingViews(live: RuntimeLiveReply) {
  if (!live.pendingViews.length) return
  for (const view of live.pendingViews) live.views = upsert(live.views, view)
  live.pendingViews = []
}

export function applyLiveEvent(live: RuntimeLiveReply, event: RuntimeEvent) {
  if (event.type === 'turn_started') {
    live.text = ''
    live.steps = []
    live.views = []
    live.pendingViews = []
    live.anchors = []
    live.notice = undefined
    live.answerBasis = undefined
  } else if (event.type === 'model_started') {
    live.text = typeof event.data.completed_text === 'string' ? event.data.completed_text : ''
  } else if (event.type === 'text_preview' || event.type === 'text_delta') {
    const text = event.data.text
    if (typeof text === 'string') {
      live.text = text
      live.notice = undefined
    }
    // 只有已提交文本到达后才释放 provisional；等待再晚到也不会先显示再撤回。
    if (live.pendingViews.length) flushPendingViews(live)
  } else if (event.type === 'lesson_view_ready') {
    live.notice = undefined
    const views = viewsFromEvent(event)
    if (!views.length) return
    if (event.data.provisional === true) {
      for (const view of views) live.pendingViews = upsert(live.pendingViews, view)
      return
    }
    for (const view of views) {
      const id = artifactId(view)
      live.pendingViews = remove(live.pendingViews, id)
      live.views = upsert(live.views, view)
    }
    if (Array.isArray(event.data.anchors)) live.anchors = anchorsFromEvent(event.data)
  } else if (event.type === 'lesson_view_retracted') {
    const id = typeof event.data.artifact_id === 'string' ? event.data.artifact_id : ''
    if (!id) {
      live.views = []
      live.pendingViews = []
      live.anchors = []
      return
    }
    live.views = remove(live.views, id)
    live.pendingViews = remove(live.pendingViews, id)
    live.anchors = live.anchors.filter(anchor => anchor.artifact_id !== id)
  } else if (event.type === 'answer_basis_selected') {
    const basis = parseAnswerBasis({ mode: event.data.mode, note: event.data.note })
    if (basis) live.answerBasis = basis
  } else if (event.type === 'strategy_selected' && event.data.answer_basis) {
    const basis = parseAnswerBasis(event.data.answer_basis)
    if (basis) live.answerBasis = basis
  } else if (event.type === 'answer_basis_degraded') {
    live.answerBasis = undefined
  } else if (event.type === 'wait' || event.type === 'turn_failed' || event.type === 'turn_cancelled') {
    live.pendingViews = []
    live.views = live.views.filter(view => !view.provisional)
    live.anchors = []
  } else if (event.type === 'turn_finished' || event.type === 'capability_finished') {
    if (live.pendingViews.length) flushPendingViews(live)
  }
  const activity = activityFromEvent(event)
  if (activity) recordActivity(live.steps, activity)
}
