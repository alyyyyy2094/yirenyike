import type { RuntimeEvent } from '@/api/teachingRuntime'
import { activityFromEvent, recordActivity, type RuntimeActivity } from './runtimeActivity'

export interface RuntimeLiveView {
  kind: 'partition' | 'traversal' | 'path' | 'quicksort'
  scene: Record<string, unknown>
  provisional?: boolean
}

export interface RuntimeLiveReply {
  text: string
  steps: RuntimeActivity[]
  views: RuntimeLiveView[]
  pendingViews: RuntimeLiveView[]
  notice?: string
}

export const MAX_LIVE_VIEWS = 2
const VIEW_KINDS = new Set(['partition', 'traversal', 'path', 'quicksort'])

export function createLiveReply(): RuntimeLiveReply {
  return { text: '', steps: [], views: [], pendingViews: [] }
}

function artifactId(view: RuntimeLiveView) {
  return typeof view.scene.artifact_id === 'string' ? view.scene.artifact_id : ''
}

function upsert(views: RuntimeLiveView[], view: RuntimeLiveView) {
  const id = artifactId(view)
  const index = id ? views.findIndex(item => artifactId(item) === id) : -1
  const next = index >= 0
    ? views.map((item, position) => position === index ? view : item)
    : [...views, view]
  return next.slice(-MAX_LIVE_VIEWS)
}

function remove(views: RuntimeLiveView[], id: string) {
  return id ? views.filter(item => artifactId(item) !== id) : []
}

function viewFromEvent(event: RuntimeEvent): RuntimeLiveView | null {
  const visual = event.data.visual
  if (!visual || typeof visual !== 'object') return null
  const kind = String((visual as Record<string, unknown>).kind || '')
  const frames = (visual as Record<string, unknown>).frames
  const id = (visual as Record<string, unknown>).artifact_id
  if (!VIEW_KINDS.has(kind) || !Array.isArray(frames) || !frames.length
    || typeof id !== 'string' || !id) return null
  return {
    kind: kind as RuntimeLiveView['kind'], scene: visual as Record<string, unknown>,
    provisional: event.data.provisional === true,
  }
}

/** 把已就绪视图从安全缓冲放入正式流式气泡；最多同屏两个。 */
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
    live.notice = undefined
  } else if (event.type === 'model_started') {
    live.text = typeof event.data.completed_text === 'string' ? event.data.completed_text : ''
  } else if (event.type === 'text_preview' || event.type === 'text_delta') {
    const text = event.data.text
    if (typeof text === 'string') {
      live.text = text
      live.notice = undefined
    }
  } else if (event.type === 'lesson_view_ready') {
    live.notice = undefined
    const view = viewFromEvent(event)
    if (!view) return
    if (view.provisional) {
      live.pendingViews = upsert(live.pendingViews, view)
      return
    }
    const id = artifactId(view)
    live.pendingViews = remove(live.pendingViews, id)
    live.views = upsert(live.views, view)
  } else if (event.type === 'lesson_view_retracted') {
    const id = typeof event.data.artifact_id === 'string' ? event.data.artifact_id : ''
    if (!id) {
      live.views = []
      live.pendingViews = []
      return
    }
    live.views = remove(live.views, id)
    live.pendingViews = remove(live.pendingViews, id)
  }
  const activity = activityFromEvent(event)
  if (activity) recordActivity(live.steps, activity)
}
