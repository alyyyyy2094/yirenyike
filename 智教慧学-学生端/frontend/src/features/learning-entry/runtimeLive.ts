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
  view?: RuntimeLiveView
  notice?: string
}

const VIEW_KINDS = new Set(['partition', 'traversal', 'path', 'quicksort'])

export function createLiveReply(): RuntimeLiveReply {
  return { text: '', steps: [] }
}

export function applyLiveEvent(live: RuntimeLiveReply, event: RuntimeEvent) {
  if (event.type === 'turn_started') {
    live.text = ''
    live.steps = []
    live.view = undefined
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
    const visual = event.data.visual
    if (!visual || typeof visual !== 'object') return
    const kind = String((visual as Record<string, unknown>).kind || '')
    const frames = (visual as Record<string, unknown>).frames
    const artifactId = (visual as Record<string, unknown>).artifact_id
    if (!VIEW_KINDS.has(kind) || !Array.isArray(frames) || !frames.length
      || typeof artifactId !== 'string' || !artifactId) return
    live.view = {
      kind: kind as RuntimeLiveView['kind'], scene: visual as Record<string, unknown>,
      provisional: event.data.provisional === true,
    }
  } else if (event.type === 'lesson_view_retracted') {
    const artifactId = typeof event.data.artifact_id === 'string' ? event.data.artifact_id : ''
    if (!artifactId || !live.view || live.view.scene.artifact_id === artifactId) live.view = undefined
  }
  const activity = activityFromEvent(event)
  if (activity) recordActivity(live.steps, activity)
}
