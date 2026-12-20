import { nextTick, ref } from 'vue'
import type { RuntimeTurnSnapshot, RuntimeVisualGenerationResult } from '@/api/teachingRuntime'
import { preferences, workspaceSubmission } from '@/features/visual-apps/api'
import type { useGeneratedVisual } from './generated/useGeneratedVisual'

type Legacy = Pick<ReturnType<typeof useGeneratedVisual>, 'manual' | 'auto' | 'retry' | 'reset' | 'clearFallback'>
type Selection = { anchor_quote: string; selected_text?: string }
type Trigger = { auto?: boolean; selection?: string; jobId?: string }

function missing(error: unknown) {
  return (error as {response?: {status?: number}})?.response?.status === 404
}

export function useWorkspaceLabs(legacy: Legacy, scope: () => number, enabled: () => boolean) {
  const labTriggers = ref<Record<string, Trigger>>({})
  const visualErrors = ref<Record<string, string>>({})
  const retries = new Map<string, () => Promise<void>>()
  const retrying = new Map<string, symbol>()
  const active = new Map<string, symbol>()

  function resetLabs() {
    active.clear()
    retrying.clear()
    retries.clear()
    legacy.reset()
    labTriggers.value = {}
    visualErrors.value = {}
  }

  function begin(id: string) {
    const token = Symbol()
    const version = scope()
    active.set(id, token)
    retries.delete(id)
    delete visualErrors.value[id]
    return () => scope() === version && active.get(id) === token && enabled()
  }

  function deliver(id: string, trigger: Trigger) {
    legacy.clearFallback(id)
    labTriggers.value[id] = trigger
    const sent = labTriggers.value[id]
    // 宿主已经接收或排队，历史消息再次挂载时不能重放划词请求。
    void nextTick(() => {
      if (labTriggers.value[id] === sent) delete labTriggers.value[id]
    })
  }

  function showLegacyError(id: string, result: RuntimeVisualGenerationResult | null) {
    if (result?.status === 'failed' && !result.fallback) {
      visualErrors.value[id] = result.reason || '互动图生成失败，请重试'
    } else if (result?.status === 'skipped' && result.reason === 'unsupported') {
      visualErrors.value[id] = '当前环境暂不支持互动图示'
    }
  }

  async function onManualVisual(id: string, payload: Selection) {
    if (!id || !enabled()) return
    const current = begin(id)
    const selection = { ...payload }
    try {
      await preferences()
      if (current()) deliver(id, {selection: selection.selected_text || selection.anchor_quote})
    } catch (error) {
      if (!current()) return
      if (!missing(error)) {
        retries.set(id, () => onManualVisual(id, selection))
        visualErrors.value[id] = '无法连接互动实验服务，请重试原选区。'
        return
      }
      const result = await legacy.manual(id, selection)
      if (current()) showLegacyError(id, result)
    }
  }

  async function retryManualVisual(id: string) {
    if (!id || !enabled() || retrying.has(id)) return
    const token = Symbol()
    retrying.set(id, token)
    try {
      const retry = retries.get(id)
      if (retry) return await retry()
      const current = begin(id)
      const result = await legacy.retry(id)
      if (current()) showLegacyError(id, result)
    } finally {
      if (retrying.get(id) === token) retrying.delete(id)
    }
  }

  async function maybeAutoVisual(snapshot: RuntimeTurnSnapshot) {
    const flags = snapshot.result?.render_hints as Record<string, unknown> | undefined
    if (snapshot.status !== 'finished' || !enabled() || flags?.generated_visual_auto_enabled === false
      || flags?.generated_visual_enabled !== true || active.has(snapshot.turn_id)) return
    const id = snapshot.turn_id
    const current = begin(id)
    try {
      const prefs = await preferences()
      if (current() && prefs.trigger !== 'explicit') deliver(id, {auto: true})
    } catch (error) {
      if (current() && missing(error)) await legacy.auto(snapshot)
    }
  }

  function startEarly(id: string, submit = workspaceSubmission(id)) {
    const current = begin(id)
    const job = submit(current)
    return async (snapshot: RuntimeTurnSnapshot) => {
      const jobId = await job
      if (!current() || snapshot.turn_id !== id || snapshot.status !== 'finished') return
      if (jobId) deliver(id, {jobId})
      else if (jobId === undefined) {
        active.delete(id)
        await maybeAutoVisual(snapshot)
      } else {
        visualErrors.value[id] = '未能确认互动实验任务，请重试原请求。'
        retries.set(id, () => startEarly(id, submit)(snapshot))
      }
    }
  }

  return { labTriggers, visualErrors, onManualVisual, retryManualVisual, maybeAutoVisual, startEarly, resetLabs }
}
