import { ref } from 'vue'
import {
  runtimeHttpError,
  type RuntimeTurnSnapshot,
  type RuntimeVisualFallback,
  type RuntimeVisualGenerationRequest,
  type RuntimeVisualGenerationResult,
} from '@/api/teachingRuntime'
import { useRuntimeTransport } from '../runtimeTransport'

interface GeneratedVisualOptions {
  scopeVersion: () => number
  refreshTurn: (snapshot: RuntimeTurnSnapshot) => void
}

function requestId(prefix: string, turnId: string) {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}:${turnId}:${crypto.randomUUID()}`
  }
  return `${prefix}:${turnId}:${Date.now()}:${Math.random().toString(16).slice(2)}`
}

export function useGeneratedVisual(options: GeneratedVisualOptions) {
  const { api } = useRuntimeTransport()
  const pending = ref<Record<string, boolean>>({})
  const fallbacks = ref<Record<string, RuntimeVisualFallback>>({})
  const unsupported = ref(false)
  const lastPayloads: Record<string, RuntimeVisualGenerationRequest> = {}

  function clearFallback(turnId: string) {
    if (!(turnId in fallbacks.value)) return
    const next = { ...fallbacks.value }
    delete next[turnId]
    fallbacks.value = next
  }

  async function request(
    turnId: string,
    payload: RuntimeVisualGenerationRequest,
    manual = false,
  ): Promise<RuntimeVisualGenerationResult | null> {
    if (unsupported.value) return { status: 'skipped', reason: 'unsupported' }
    const expectedScope = options.scopeVersion()
    lastPayloads[turnId] = payload
    pending.value = { ...pending.value, [turnId]: true }
    try {
      const result = await api.generateVisual(turnId, payload)
      if (expectedScope !== options.scopeVersion()) return null
      if (result.status === 'generated' && result.snapshot) {
        clearFallback(turnId)
        options.refreshTurn(result.snapshot)
      } else if (result.status === 'failed' && result.fallback) {
        fallbacks.value = { ...fallbacks.value, [turnId]: result.fallback }
      }
      return result
    } catch (exc) {
      const error = runtimeHttpError(exc)
      if (error?.status === 404) {
        unsupported.value = true
        return { status: 'skipped', reason: 'unsupported' }
      }
      if (manual) return { status: 'failed', reason: error?.message || '互动图生成失败，请重试' }
      return null
    } finally {
      const next = { ...pending.value }
      delete next[turnId]
      pending.value = next
    }
  }

  async function retry(turnId: string) {
    const payload = lastPayloads[turnId]
    if (!payload) return null
    return request(turnId, { ...payload }, payload.mode === 'manual')
  }

  async function auto(snapshot: RuntimeTurnSnapshot) {
    const hints = snapshot.result?.render_hints
    if (!hints || typeof hints !== 'object') return null
    const flags = hints as Record<string, unknown>
    if (snapshot.status !== 'finished' || flags.generated_visual_enabled !== true
      || flags.generated_visual_auto_enabled === false) return null
    return request(snapshot.turn_id, {
      mode: 'auto',
      request_id: `auto:${snapshot.turn_id}`,
    })
  }

  async function manual(
    turnId: string,
    payload: { anchor_quote: string; selected_text?: string },
  ) {
    return request(turnId, {
      mode: 'manual',
      request_id: requestId('manual', turnId),
      ...payload,
    }, true)
  }

  return { pending, fallbacks, unsupported, auto, manual, retry }
}
