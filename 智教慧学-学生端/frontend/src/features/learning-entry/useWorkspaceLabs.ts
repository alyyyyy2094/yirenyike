import { liveFrame } from '@/features/visual-apps/liveFrames'
import { nextTick, ref } from 'vue'
import request from '@/utils/request'
import type { RuntimeTurnSnapshot, RuntimeVisualGenerationResult } from '@/api/teachingRuntime'
import { base, preferences, workspaceSubmission } from '@/features/visual-apps/api'
import { errorStatus, regressionMessage } from '@/features/visual-apps/versionCenter'
import type { useGeneratedVisual } from './generated/useGeneratedVisual'
import {
  WorkspaceTargetError,
  buildWorkspaceEditRequest,
  candidateToTarget,
  isWorkspaceTarget,
  parseStoredWorkspaceTarget,
  parseWorkspaceCandidate,
  parseWorkspaceCandidatePage,
  resolveModificationTarget,
  serializeWorkspaceTarget,
  validateTargetDetail,
  workspaceTargetErrorMessage,
  workspaceTargetLabel,
  type WorkspaceCandidate,
  type WorkspaceEditRequest,
  type WorkspaceTarget,
} from './workspaceTarget'

type Legacy = Pick<ReturnType<typeof useGeneratedVisual>, 'manual' | 'auto' | 'retry' | 'reset' | 'clearFallback'>
type Selection = { anchor_quote: string; selected_text?: string }
type Trigger = { auto?: boolean; selection?: string; jobId?: string }
type StorageLike = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

export type WorkspaceTargetOptions = {
  targetStorageKey?: () => string | null
  storage?: () => StorageLike | null
  pollMs?: number
  requestId?: () => string
}

export type WorkspaceModificationOutcome =
  | { status: 'submitted' | 'duplicate'; target: WorkspaceTarget; jobId: string }
  | { status: 'queued'; target?: WorkspaceTarget }
  | { status: 'choice'; candidates: WorkspaceCandidate[] }
  | { status: 'none' }
  | { status: 'error'; message: string }

type Operation = {
  instruction: string
  turns: string[]
  target?: WorkspaceTarget
  requestId: string
  preset?: { target: WorkspaceTarget; payload: WorkspaceEditRequest }
  payload?: WorkspaceEditRequest
  jobId?: string
  timer?: ReturnType<typeof setTimeout>
  cancelled: boolean
  epoch: number
  scopeValue: number
  selectionSeq: number
  promise: Promise<WorkspaceModificationOutcome>
  resolve: (outcome: WorkspaceModificationOutcome) => void
  settled: boolean
}

type QueuedModification = {
  instruction: string
  turns: string[]
  target?: WorkspaceTarget
  requestId: string
}

type FailedRequest =
  | {
    kind: 'uncertain'
    instruction: string
    turns: string[]
    target: WorkspaceTarget
    payload: WorkspaceEditRequest
  }
  | {
    kind: 'conflict'
    instruction: string
    turns: string[]
    target: WorkspaceTarget
  }

type FetchTargetResult =
  | { ok: true; target: WorkspaceTarget; detail: WorkspaceCandidate }
  | {
    ok: false
    reason: 'cancelled' | 'permission' | 'invalid' | 'stale' | 'network'
    message: string
    headVersion?: number
  }

const TERMINAL_JOB_STATUSES = new Set(['ready', 'degraded', 'failed', 'cancelled', 'needs_input', 'skipped'])

function missing(error: unknown) {
  return (error as { response?: { status?: number } })?.response?.status === 404
}

function alive(epoch: number, version: number, lifetime: () => number, scope: () => number) {
  return epoch === lifetime() && version === scope()
}

function sameTurnList(left: string[], right: string[]): boolean {
  const a = [...new Set(left)].sort()
  const b = [...new Set(right)].sort()
  return a.length === b.length && a.every((value, index) => value === b[index])
}

function sameTargetScope(left: WorkspaceTarget, right: WorkspaceTarget): boolean {
  return left.sourceTurn === right.sourceTurn && left.appId === right.appId && left.version === right.version
}

function jobFailureMessage(status: string, code: string | undefined, clarification: string): string {
  if (status === 'needs_input') return clarification || '请补充具体修改需求，原版本已保留。'
  if (status === 'skipped') return '本次未生成新版本，原版本已保留。'
  if (status === 'failed') {
    const mapped = code ? regressionMessage('failed', code) : ''
    if (mapped) return mapped
    if (code === 'evidence_changed') return '回答补充了演算依据，请重新生成实验。'
    if (code) return `本次修改未发布（${code}），原版本已保留。`
    return '本次修改未发布，原版本已保留。'
  }
  if (status === 'cancelled') return '修改已取消，原版本已保留。'
  if (status === 'degraded') return '部分修改未通过，原版本已保留。'
  return '本次修改未完成，原版本已保留。'
}

export function useWorkspaceLabs(
  legacy: Legacy,
  scope: () => number,
  enabled: () => boolean,
  options?: WorkspaceTargetOptions,
) {
  const labTriggers = ref<Record<string, Trigger>>({})
  const visualErrors = ref<Record<string, string>>({})
  const workspaceTarget = ref<WorkspaceTarget | null>(null)
  const workspaceCandidates = ref<Record<string, WorkspaceCandidate[]>>({})
  const workspaceLoading = ref<Record<string, boolean>>({})
  const workspaceChoice = ref<{ instruction: string; candidates: WorkspaceCandidate[] } | null>(null)
  const workspaceNotice = ref('')
  const workspaceError = ref('')
  const workspaceBusy = ref(false)
  const workspaceRetryable = ref(false)
  const workspaceQueuedCount = ref(0)

  const retries = new Map<string, () => Promise<void>>()
  const retrying = new Map<string, symbol>()
  const active = new Map<string, symbol>()
  const queued: QueuedModification[] = []
  let lifetime = 0
  let targetSeq = 0
  let storedKey: string | null = null
  let inFlight: Operation | null = null
  let failedRequest: FailedRequest | null = null
  let pendingChoice: { instruction: string; turns: string[]; requestId: string } | null = null
  let restorePromise: Promise<boolean> | null = null

  function currentEpoch() {
    return lifetime
  }

  function resolveStorage(): StorageLike | null {
    try {
      if (options?.storage) return options.storage()
      return typeof sessionStorage === 'undefined' ? null : sessionStorage
    } catch {
      return null
    }
  }

  function storageKey(): string | null {
    try {
      return options?.targetStorageKey ? options.targetStorageKey() : null
    } catch {
      return null
    }
  }

  function persistTarget(target: WorkspaceTarget) {
    const key = storageKey()
    const storage = resolveStorage()
    if (!key || !storage) return
    try {
      storage.setItem(key, serializeWorkspaceTarget(target))
      storedKey = key
    } catch {
      // 本地会话存储不可用时只保留内存中的修改目标。
    }
  }

  function removePersistedTarget() {
    const key = storedKey ?? storageKey()
    const storage = resolveStorage()
    if (key && storage) {
      try {
        storage.removeItem(key)
      } catch {
        // 忽略存储清理失败，内存目标仍会清理。
      }
    }
    if (key === storedKey) storedKey = null
  }

  function newRequestId() {
    if (options?.requestId) return options.requestId()
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return `workspace-edit:${crypto.randomUUID()}`
    }
    return `workspace-edit:${Date.now()}:${Math.random().toString(16).slice(2)}`
  }

  function resetLabs(clearStored = false) {
    lifetime += 1
    targetSeq += 1
    if (inFlight) {
      const op = inFlight
      inFlight = null
      op.cancelled = true
      if (op.timer !== undefined) {
        clearTimeout(op.timer)
        op.timer = undefined
      }
      if (!op.settled) {
        op.settled = true
        op.resolve({ status: 'error', message: '修改已取消。' })
      }
    }
    active.clear()
    retrying.clear()
    retries.clear()
    legacy.reset()
    labTriggers.value = {}
    visualErrors.value = {}
    workspaceTarget.value = null
    workspaceCandidates.value = {}
    workspaceLoading.value = {}
    workspaceChoice.value = null
    workspaceNotice.value = ''
    workspaceError.value = ''
    workspaceBusy.value = false
    workspaceRetryable.value = false
    workspaceQueuedCount.value = 0
    queued.splice(0)
    pendingChoice = null
    failedRequest = null
    restorePromise = null
    if (clearStored) removePersistedTarget()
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
      if (current()) deliver(id, { selection: selection.selected_text || selection.anchor_quote })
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
      if (current() && prefs.trigger !== 'explicit') deliver(id, { auto: true })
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
      if (jobId) deliver(id, { jobId })
      else if (jobId === undefined) {
        active.delete(id)
        await maybeAutoVisual(snapshot)
      } else {
        visualErrors.value[id] = '未能确认互动实验任务，请重试原请求。'
        retries.set(id, () => startEarly(id, submit)(snapshot))
      }
    }
  }

  function clearFailedRequest() {
    failedRequest = null
    workspaceRetryable.value = false
  }

  function setFailedRequest(value: FailedRequest) {
    failedRequest = value
    workspaceRetryable.value = true
  }

  function finishSubmission(op: Operation, outcome: WorkspaceModificationOutcome) {
    if (op.settled) return
    op.settled = true
    op.resolve(outcome)
  }

  function finishOperation(op: Operation) {
    if (op.timer !== undefined) {
      clearTimeout(op.timer)
      op.timer = undefined
    }
    if (inFlight === op) {
      inFlight = null
      workspaceBusy.value = false
    }
  }

  function settleCancelled(op: Operation) {
    if (op.timer !== undefined) {
      clearTimeout(op.timer)
      op.timer = undefined
    }
    if (inFlight === op) {
      inFlight = null
      workspaceBusy.value = false
    }
    finishSubmission(op, { status: 'error', message: '修改已取消。' })
  }

  function cancelRemoteJob(jobId: string) {
    if (!jobId) return
    void request.post(`${base}/jobs/${encodeURIComponent(jobId)}/cancel`, {}).catch(() => {})
  }

  function abandonOperation(op: Operation, cancelJob: boolean) {
    if (op.cancelled) return
    op.cancelled = true
    if (op.timer !== undefined) {
      clearTimeout(op.timer)
      op.timer = undefined
    }
    if (cancelJob && op.jobId) cancelRemoteJob(op.jobId)
    if (inFlight === op) {
      inFlight = null
      workspaceBusy.value = false
    }
    finishSubmission(op, { status: 'error', message: '修改已取消。' })
  }

  function dropTargetState() {
    targetSeq += 1
    workspaceTarget.value = null
    workspaceChoice.value = null
    pendingChoice = null
    queued.splice(0)
    workspaceQueuedCount.value = 0
    clearFailedRequest()
    workspaceBusy.value = false
  }

  function clearTargetForSource(sourceTurn: string, message: string) {
    let cleared = false
    if (workspaceTarget.value?.sourceTurn === sourceTurn) {
      workspaceTarget.value = null
      targetSeq += 1
      removePersistedTarget()
      cleared = true
    }
    if (workspaceChoice.value) {
      const keep = workspaceChoice.value.candidates.filter(candidate => candidate.sourceTurn !== sourceTurn)
      if (!keep.length) {
        workspaceChoice.value = null
        pendingChoice = null
      } else {
        workspaceChoice.value = { ...workspaceChoice.value, candidates: keep }
      }
    }
    let removedQueued = false
    for (let index = queued.length - 1; index >= 0; index -= 1) {
      if (queued[index].target?.sourceTurn === sourceTurn) {
        queued.splice(index, 1)
        removedQueued = true
      }
    }
    if (removedQueued) workspaceQueuedCount.value = queued.length
    if (inFlight?.target?.sourceTurn === sourceTurn) abandonOperation(inFlight, true)
    if (failedRequest?.target.sourceTurn === sourceTurn) clearFailedRequest()
    if (sourceTurn in workspaceCandidates.value) {
      const next = { ...workspaceCandidates.value }
      delete next[sourceTurn]
      workspaceCandidates.value = next
    }
    if (sourceTurn in workspaceLoading.value) {
      const next = { ...workspaceLoading.value }
      delete next[sourceTurn]
      workspaceLoading.value = next
    }
    if (cleared || removedQueued) workspaceNotice.value = ''
    workspaceError.value = message
  }

  async function fetchTarget(baseTarget: WorkspaceTarget, upgradeToHead = false): Promise<FetchTargetResult> {
    const epoch = lifetime
    const version = scope()
    const appId = encodeURIComponent(baseTarget.appId)
    const read = (targetVersion: number) => request.get<unknown>(`${base}/${appId}/versions/${targetVersion}`)
    try {
      let raw = await read(baseTarget.version)
      if (!alive(epoch, version, currentEpoch, scope)) {
        return { ok: false, reason: 'cancelled', message: '' }
      }
      let candidate: WorkspaceCandidate
      try {
        candidate = validateTargetDetail(raw, baseTarget)
      } catch (error) {
        if (error instanceof WorkspaceTargetError && error.code === 'stale_version' && upgradeToHead
          && error.headVersion && error.headVersion > baseTarget.version) {
          raw = await read(error.headVersion)
          if (!alive(epoch, version, currentEpoch, scope)) {
            return { ok: false, reason: 'cancelled', message: '' }
          }
          candidate = validateTargetDetail(raw, { ...baseTarget, version: error.headVersion })
        } else {
          throw error
        }
      }
      return { ok: true, target: candidateToTarget(candidate), detail: candidate }
    } catch (error) {
      if (!alive(epoch, version, currentEpoch, scope)) {
        return { ok: false, reason: 'cancelled', message: '' }
      }
      if (error instanceof WorkspaceTargetError) {
        return {
          ok: false,
          reason: error.code === 'stale_version' ? 'stale' : 'invalid',
          message: workspaceTargetErrorMessage(error),
          ...(error.headVersion !== undefined ? { headVersion: error.headVersion } : {}),
        }
      }
      const status = errorStatus(error)
      if (status === 403 || status === 404) {
        return { ok: false, reason: 'permission', message: '目标实验不可用或无访问权限，已清除修改目标。' }
      }
      return { ok: false, reason: 'network', message: '无法读取目标实验，请检查网络后重试。' }
    }
  }

  async function selectWorkspaceTarget(
    raw: unknown,
    selectOptions?: { persist?: boolean; upgradeToHead?: boolean; clearOnFailure?: boolean },
  ): Promise<boolean> {
    if (!isWorkspaceTarget(raw)) {
      workspaceError.value = '修改目标信息无效，请重新选择本人实验。'
      return false
    }
    if (!enabled()) {
      workspaceError.value = '当前对话暂不能选择修改目标，请先完成等待或恢复对话。'
      return false
    }
    const seq = ++targetSeq
    const epoch = lifetime
    const version = scope()
    workspaceError.value = ''
    workspaceNotice.value = ''
    workspaceChoice.value = null
    pendingChoice = null
    const result = await fetchTarget(raw, selectOptions?.upgradeToHead === true)
    if (!alive(epoch, version, currentEpoch, scope) || seq !== targetSeq || !enabled()) return false
    if (!result.ok) {
      const sameApp = !!workspaceTarget.value
        && workspaceTarget.value.sourceTurn === raw.sourceTurn
        && workspaceTarget.value.appId === raw.appId
      if (result.reason === 'permission' || (selectOptions?.clearOnFailure && result.reason !== 'network')) {
        if (sameApp || selectOptions?.clearOnFailure) {
          workspaceTarget.value = null
          removePersistedTarget()
          if (failedRequest?.target.sourceTurn === raw.sourceTurn) clearFailedRequest()
        }
      }
      workspaceError.value = result.message
      return false
    }
    workspaceTarget.value = result.target
    workspaceError.value = ''
    if (failedRequest && !sameTargetScope(failedRequest.target, result.target)) clearFailedRequest()
    if (selectOptions?.persist !== false) persistTarget(result.target)
    return true
  }

  async function inspectWorkspaceTurn(turnId: string): Promise<WorkspaceCandidate[]> {
    if (!turnId) return []
    const epoch = lifetime
    const version = scope()
    workspaceLoading.value = { ...workspaceLoading.value, [turnId]: true }
    try {
      const raw = await request.get<unknown>(base, {
        params: { kind: 'workspace', source_id: turnId, cursor: 0 },
      })
      if (!alive(epoch, version, currentEpoch, scope)) return []
      const candidates = parseWorkspaceCandidatePage(raw, turnId)
      workspaceCandidates.value = { ...workspaceCandidates.value, [turnId]: candidates }
      workspaceError.value = ''
      return candidates
    } catch (error) {
      if (!alive(epoch, version, currentEpoch, scope)) return []
      const status = errorStatus(error)
      if (status === 403 || status === 404) {
        workspaceCandidates.value = { ...workspaceCandidates.value, [turnId]: [] }
        clearTargetForSource(turnId, '无法读取本回合实验或已失去访问权限，修改目标已清除。')
      } else if (error instanceof WorkspaceTargetError) {
        workspaceError.value = workspaceTargetErrorMessage(error)
      } else {
        workspaceError.value = '无法读取本回合实验，请检查网络后重试。'
      }
      return []
    } finally {
      if (alive(epoch, version, currentEpoch, scope)) {
        const next = { ...workspaceLoading.value }
        delete next[turnId]
        workspaceLoading.value = next
      }
    }
  }

  async function collectTurnCandidates(turns: string[], epoch: number, version: number, cancelled?: () => boolean):
    Promise<{ ok: true; candidates: WorkspaceCandidate[] } | { ok: false; message: string }> {
    const unique = [...new Set(turns.filter(id => typeof id === 'string' && id.trim()).map(id => id.trim()))]
    const all: WorkspaceCandidate[] = []
    for (const turnId of unique) {
      workspaceLoading.value = { ...workspaceLoading.value, [turnId]: true }
      try {
        const raw = await request.get<unknown>(base, {
          params: { kind: 'workspace', source_id: turnId, cursor: 0 },
        })
        if (!alive(epoch, version, currentEpoch, scope) || cancelled?.()) return { ok: false, message: '' }
        const candidates = parseWorkspaceCandidatePage(raw, turnId)
        workspaceCandidates.value = { ...workspaceCandidates.value, [turnId]: candidates }
        all.push(...candidates)
      } catch (error) {
        if (!alive(epoch, version, currentEpoch, scope) || cancelled?.()) return { ok: false, message: '' }
        const status = errorStatus(error)
        if (status === 403 || status === 404) {
          workspaceCandidates.value = { ...workspaceCandidates.value, [turnId]: [] }
          if (workspaceTarget.value?.sourceTurn === turnId) {
            clearTargetForSource(turnId, '实验来源不可用或已失去访问权限，修改目标已清除。')
          }
          return {
            ok: false,
            message: status === 403
              ? '无权读取实验，无法确认修改目标。'
              : '实验服务或来源不可用，无法确认修改目标。',
          }
        }
        if (error instanceof WorkspaceTargetError) {
          return { ok: false, message: workspaceTargetErrorMessage(error) }
        }
        return { ok: false, message: '无法读取当前可用实验，请检查网络后重试。' }
      } finally {
        if (alive(epoch, version, currentEpoch, scope)) {
          const next = { ...workspaceLoading.value }
          delete next[turnId]
          workspaceLoading.value = next
        }
      }
    }
    return { ok: true, candidates: all }
  }

  function sameModification(op: Operation, content: string, turns: string[], captured?: WorkspaceTarget) {
    if (op.instruction !== content) return false
    if (captured && op.target) return sameTargetScope(captured, op.target)
    if (!captured && !op.target) return sameTurnList(op.turns, turns)
    return false
  }

  function sameQueued(entry: QueuedModification, content: string, turns: string[], captured?: WorkspaceTarget) {
    if (entry.instruction !== content) return false
    if (captured && entry.target) return sameTargetScope(captured, entry.target)
    if (!captured && !entry.target) return sameTurnList(entry.turns, turns)
    return false
  }

  function startOperation(
    instruction: string,
    turns: string[],
    target: WorkspaceTarget | undefined,
    requestId: string,
    preset?: { target: WorkspaceTarget; payload: WorkspaceEditRequest },
  ): Promise<WorkspaceModificationOutcome> {
    let resolve!: (outcome: WorkspaceModificationOutcome) => void
    const promise = new Promise<WorkspaceModificationOutcome>(done => {
      resolve = done
    })
    const op: Operation = {
      instruction,
      turns: [...turns],
      ...(target ? { target } : {}),
      requestId,
      ...(preset ? { preset } : {}),
      cancelled: false,
      epoch: lifetime,
      scopeValue: scope(),
      selectionSeq: targetSeq,
      promise,
      resolve,
      settled: false,
    }
    inFlight = op
    workspaceBusy.value = true
    workspaceError.value = ''
    workspaceNotice.value = ''
    workspaceChoice.value = null
    pendingChoice = null
    void runOperation(op)
    return promise
  }

  async function refreshAfterConflict(op: Operation, target: WorkspaceTarget) {
    let message = '实验状态或版本已变化，本次修改未提交，原版本已保留。'
    try {
      const raw = await request.get<unknown>(
        `${base}/${encodeURIComponent(target.appId)}/versions/${target.version}`,
      )
      if (op.cancelled || !alive(op.epoch, op.scopeValue, currentEpoch, scope)) return
      const detail = parseWorkspaceCandidate(raw, target.sourceTurn)
      if (!detail || detail.appId !== target.appId || detail.sourceTurn !== target.sourceTurn
        || detail.version !== target.version) {
        clearTargetForSource(target.sourceTurn, '目标实验来源或版本不匹配，已清除修改目标。')
        return
      }
      const next = candidateToTarget(detail)
      const current = workspaceTarget.value
      if (current && current.sourceTurn === next.sourceTurn && current.appId === next.appId
        && current.version === next.version) {
        workspaceTarget.value = next
        persistTarget(next)
      }
      message = detail.version !== detail.headVersion
        ? `实验已有新版本 v${detail.headVersion}，本次修改未提交，原版本已保留。请重新选择最新版本后再修改。`
        : '实验状态或版本已更新，本次修改未提交。已刷新最新状态，请重试。原版本已保留。'
      workspaceError.value = message
      setFailedRequest({ kind: 'conflict', instruction: op.instruction, turns: [...op.turns], target: next })
    } catch (error) {
      if (op.cancelled || !alive(op.epoch, op.scopeValue, currentEpoch, scope)) return
      const status = errorStatus(error)
      if (status === 403 || status === 404) {
        clearTargetForSource(target.sourceTurn, '目标实验不可用或无访问权限，修改目标已清除。')
        return
      }
      workspaceError.value = '实验状态冲突，暂时无法读取最新版本。原版本已保留，请稍后重试。'
      setFailedRequest({ kind: 'conflict', instruction: op.instruction, turns: [...op.turns], target })
    }
  }

  async function handleSubmitError(
    op: Operation,
    target: WorkspaceTarget,
    payload: WorkspaceEditRequest,
    error: unknown,
  ) {
    const status = errorStatus(error)
    if (status === 403 || status === 404) {
      const message = '目标实验或来源已失效，修改目标已清除。'
      clearTargetForSource(target.sourceTurn, message)
      finishSubmission(op, { status: 'error', message })
      finishOperation(op)
      return
    }
    if (status === 409) {
      await refreshAfterConflict(op, target)
      if (op.cancelled) return
      finishSubmission(op, { status: 'error', message: workspaceError.value || '实验状态冲突，原版本已保留。' })
      finishOperation(op)
      return
    }
    if (status === 429) {
      const message = '当前可并行的实验任务已达上限，请稍后重试。'
      workspaceError.value = message
      setFailedRequest({ kind: 'conflict', instruction: op.instruction, turns: [...op.turns], target })
      finishSubmission(op, { status: 'error', message })
      finishOperation(op)
      return
    }
    const message = '无法确认修改是否已提交，请重试同一请求。'
    workspaceError.value = message
    setFailedRequest({ kind: 'uncertain', instruction: op.instruction, turns: [...op.turns], target, payload })
    finishSubmission(op, { status: 'error', message })
    finishOperation(op)
  }

  async function finishJob(op: Operation, data: Record<string, unknown>, status: string) {
    const target = op.target
    if (!target) {
      finishOperation(op)
      return
    }
    const slots = Array.isArray(data.slots) ? data.slots : []
    let slotVersion = 0
    for (const rawSlot of slots) {
      if (!rawSlot || typeof rawSlot !== 'object' || Array.isArray(rawSlot)) continue
      const slot = rawSlot as Record<string, unknown>
      const appId = typeof slot.app_id === 'string' ? slot.app_id : ''
      const version = typeof slot.version === 'number' && Number.isSafeInteger(slot.version) && slot.version >= 1
        ? slot.version
        : 0
      const slotStatus = typeof slot.status === 'string' ? slot.status : 'ready'
      if (appId === target.appId && version && slotStatus === 'ready' && version >= slotVersion) {
        slotVersion = version
      }
    }
    const code = typeof data.code === 'string' ? data.code : undefined
    if (slotVersion && (status === 'ready' || status === 'degraded')) {
      let nextTarget: WorkspaceTarget = {
        ...target,
        version: slotVersion,
        headVersion: Math.max(target.headVersion ?? target.version, slotVersion),
      }
      try {
        const raw = await request.get<unknown>(
          `${base}/${encodeURIComponent(target.appId)}/versions/${slotVersion}`,
        )
        if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
        const detail = parseWorkspaceCandidate(raw, target.sourceTurn)
        if (!detail || detail.appId !== target.appId || detail.sourceTurn !== target.sourceTurn
          || detail.version !== slotVersion) {
          workspaceError.value = '新版本来源与修改目标不一致，未更新目标。'
          finishOperation(op)
          return
        }
        nextTarget = candidateToTarget(detail)
      } catch (error) {
        if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
        const statusCode = errorStatus(error)
        if (statusCode === 403 || statusCode === 404) {
          clearTargetForSource(target.sourceTurn, '修改结果不可用或已失去权限，修改目标已清除。')
          finishOperation(op)
          return
        }
      }
      const current = workspaceTarget.value
      if (current && current.sourceTurn === nextTarget.sourceTurn && current.appId === nextTarget.appId
        && (current.version === target.version || current.version === nextTarget.version)) {
        workspaceTarget.value = nextTarget
        persistTarget(nextTarget)
      }
      for (const entry of queued) {
        if (entry.target && entry.target.sourceTurn === target.sourceTurn && entry.target.appId === target.appId
          && (entry.target.version === target.version || entry.target.version === nextTarget.version)) {
          entry.target = { ...nextTarget }
        }
      }
      clearFailedRequest()
      workspaceError.value = ''
      workspaceNotice.value = `修改已发布：${workspaceTargetLabel(nextTarget)}`
      finishOperation(op)
      drainQueue()
      return
    }
    if (op.cancelled) {
      finishOperation(op)
      return
    }
    const message = jobFailureMessage(
      status,
      code,
      typeof data.clarification === 'string' ? data.clarification : '',
    )
    workspaceNotice.value = ''
    workspaceError.value = message
    setFailedRequest({ kind: 'conflict', instruction: op.instruction, turns: [...op.turns], target })
    finishOperation(op)
    if (queued.length) {
      workspaceNotice.value = `后续 ${queued.length} 条修改已保留，请处理当前问题后继续提交。`
    }
  }

  async function pollOperation(op: Operation): Promise<void> {
    if (op.cancelled || !alive(op.epoch, op.scopeValue, currentEpoch, scope)) return settleCancelled(op)
    if (!op.jobId) {
      finishOperation(op)
      return
    }
    try {
      const raw = await request.get<Record<string, unknown>>(
        `${base}/jobs/${encodeURIComponent(op.jobId)}`,
      )
      if (op.cancelled || !alive(op.epoch, op.scopeValue, currentEpoch, scope)) return settleCancelled(op)
      const data = raw && typeof raw === 'object' && !Array.isArray(raw)
        ? raw as Record<string, unknown>
        : {}
      const status = typeof data.status === 'string' ? data.status : ''
      if (!TERMINAL_JOB_STATUSES.has(status)) {
        op.timer = setTimeout(() => {
          op.timer = undefined
          void pollOperation(op)
        }, Math.max(1, options?.pollMs ?? 1600))
        return
      }
      await finishJob(op, data, status)
    } catch (error) {
      if (op.cancelled || !alive(op.epoch, op.scopeValue, currentEpoch, scope)) return settleCancelled(op)
      const status = errorStatus(error)
      if (status === 403 || status === 404) {
        if (op.target) clearTargetForSource(op.target.sourceTurn, '修改任务或来源已失效，修改目标已清除。')
        finishOperation(op)
        return
      }
      if (!workspaceError.value) workspaceError.value = '无法读取修改任务进度，将稍后重试。'
      op.timer = setTimeout(() => {
        op.timer = undefined
        void pollOperation(op)
      }, Math.max(1, options?.pollMs ?? 1600))
    }
  }

  async function runOperation(op: Operation): Promise<void> {
    try {
      let target: WorkspaceTarget
      let payload: WorkspaceEditRequest
      if (op.preset) {
        target = op.preset.target
        payload = op.preset.payload
        op.target = target
        op.payload = payload
      } else {
        let intended = op.target
        if (!intended) {
          const collected = await collectTurnCandidates(op.turns, op.epoch, op.scopeValue, () => op.cancelled)
          if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
          if (targetSeq !== op.selectionSeq) {
            const message = '修改目标已改变，请重新提交。'
            workspaceError.value = message
            finishSubmission(op, { status: 'error', message })
            finishOperation(op)
            return
          }
          if (!collected.ok) {
            if (collected.message) workspaceError.value = collected.message
            finishSubmission(op, { status: 'error', message: collected.message })
            finishOperation(op)
            return
          }
          let resolution
          try {
            resolution = resolveModificationTarget({ candidates: collected.candidates, manual: null })
          } catch (error) {
            const message = workspaceTargetErrorMessage(error)
            workspaceError.value = message
            finishSubmission(op, { status: 'error', message })
            finishOperation(op)
            return
          }
          if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
          if (resolution.status === 'none') {
            finishSubmission(op, { status: 'none' })
            finishOperation(op)
            return
          }
          if (resolution.status === 'ambiguous') {
            workspaceChoice.value = { instruction: op.instruction, candidates: resolution.candidates }
            pendingChoice = { instruction: op.instruction, turns: [...op.turns], requestId: op.requestId }
            finishSubmission(op, { status: 'choice', candidates: resolution.candidates })
            finishOperation(op)
            return
          }
          intended = resolution.target
          op.target = intended
          workspaceTarget.value = { ...intended }
          workspaceNotice.value = ''
          persistTarget(intended)
        }
        const frame = liveFrame(intended.appId, intended.version)
        const saved = frame ? await frame.save().catch(() => null) : undefined
        if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
        const loaded = await fetchTarget(intended, false)
        if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
        if (!loaded.ok) {
          if (loaded.reason === 'permission') {
            clearTargetForSource(intended.sourceTurn, loaded.message)
          } else {
            workspaceError.value = loaded.message
          }
          finishSubmission(op, { status: 'error', message: loaded.message })
          finishOperation(op)
          return
        }
        if (frame && (typeof saved !== 'number' || !frame.settled(saved)
          || saved !== loaded.target.stateRevision)) {
          const message = '实验状态未同步或已改变，请确认最新操作后重新提交。'
          workspaceError.value = message
          setFailedRequest({ kind: 'conflict', instruction: op.instruction, turns: [...op.turns], target: loaded.target })
          finishSubmission(op, { status: 'error', message })
          finishOperation(op)
          return
        }
        target = loaded.target
        op.target = target
        const current = workspaceTarget.value
        if (current && current.sourceTurn === target.sourceTurn && current.appId === target.appId
          && current.version === target.version) {
          workspaceTarget.value = target
          persistTarget(target)
        }
        try {
          payload = buildWorkspaceEditRequest({
            target,
            instruction: op.instruction,
            requestId: op.requestId,
            stateRevision: target.stateRevision,
          })
        } catch (error) {
          const message = workspaceTargetErrorMessage(error)
          workspaceError.value = message
          finishSubmission(op, { status: 'error', message })
          finishOperation(op)
          return
        }
        op.payload = payload
      }
      if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
      if (!enabled()) {
        const message = '当前对话正在等待或已归档，未提交修改。'
        workspaceError.value = message
        finishSubmission(op, { status: 'error', message })
        finishOperation(op)
        return
      }
      let response: { job_id?: unknown } | undefined
      try {
        response = await request.post<{ job_id?: unknown }>(base + '/jobs', payload)
      } catch (error) {
        if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
        await handleSubmitError(op, target, payload, error)
        return
      }
      const jobId = response && typeof response.job_id === 'string' ? response.job_id : ''
      if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) {
        if (jobId) cancelRemoteJob(jobId)
        return settleCancelled(op)
      }
      if (!jobId) {
        const message = '未能确认修改任务编号，请重试同一请求。'
        workspaceError.value = message
        setFailedRequest({ kind: 'uncertain', instruction: op.instruction, turns: [...op.turns], target, payload })
        finishSubmission(op, { status: 'error', message })
        finishOperation(op)
        return
      }
      op.jobId = jobId
      op.payload = payload
      clearFailedRequest()
      workspaceError.value = ''
      deliver(target.sourceTurn, { jobId })
      finishSubmission(op, { status: 'submitted', target, jobId })
      void pollOperation(op)
    } catch (error) {
      if (!alive(op.epoch, op.scopeValue, currentEpoch, scope) || op.cancelled) return settleCancelled(op)
      const message = workspaceTargetErrorMessage(error)
      workspaceError.value = message
      finishSubmission(op, { status: 'error', message })
      finishOperation(op)
    }
  }

  function drainQueue() {
    if (inFlight || !queued.length) return
    if (!enabled()) {
      workspaceError.value = '当前对话正在等待或已归档，后续修改暂未提交。'
      return
    }
    const next = queued.shift()
    if (!next) return
    workspaceQueuedCount.value = queued.length
    void startOperation(next.instruction, next.turns, next.target ? { ...next.target } : undefined, next.requestId)
  }

  async function submitWorkspaceModification(
    instruction: string,
    input?: { turns?: string[]; target?: WorkspaceTarget },
  ): Promise<WorkspaceModificationOutcome> {
    const content = typeof instruction === 'string' ? instruction.trim() : ''
    if (!content || content.length > 8000) {
      return { status: 'error', message: '修改内容需为 1～8000 字。' }
    }
    if (!enabled()) {
      return { status: 'error', message: '当前对话暂不能修改实验，请先完成等待或恢复对话。' }
    }
    const turns = [...new Set((input?.turns ?? [])
      .filter((id): id is string => typeof id === 'string' && !!id.trim())
      .map(id => id.trim()))]
    const captured = input?.target ?? (workspaceTarget.value ? { ...workspaceTarget.value } : undefined)
    if (captured !== undefined && !isWorkspaceTarget(captured)) {
      return { status: 'error', message: '修改目标信息无效，请重新选择本人实验。' }
    }
    if (!inFlight && !captured && workspaceChoice.value && pendingChoice?.instruction === content) {
      return { status: 'choice', candidates: workspaceChoice.value.candidates }
    }
    if (!inFlight && failedRequest?.kind === 'uncertain' && failedRequest.instruction === content
      && ((captured && sameTargetScope(failedRequest.target, captured))
        || (!captured && sameTurnList(failedRequest.turns, turns)))) {
      const retry = failedRequest
      clearFailedRequest()
      const preset = { target: retry.target, payload: retry.payload }
      const result = await startOperation(content, turns, retry.target, retry.payload.request_id, preset)
      return result.status === 'submitted'
        ? { status: 'duplicate', target: result.target, jobId: result.jobId }
        : result
    }
    if (inFlight) {
      if (sameModification(inFlight, content, turns, captured)) {
        const result = await inFlight.promise
        return result.status === 'submitted'
          ? { status: 'duplicate', target: result.target, jobId: result.jobId }
          : result
      }
      if (queued.some(entry => sameQueued(entry, content, turns, captured))) {
        return { status: 'queued', target: captured }
      }
      queued.push({
        instruction: content,
        turns,
        ...(captured ? { target: { ...captured } } : {}),
        requestId: newRequestId(),
      })
      workspaceQueuedCount.value = queued.length
      workspaceNotice.value = '已保留另一条修改，当前修改完成后继续提交。'
      return { status: 'queued', target: captured }
    }
    if (queued.length) {
      if (!queued.some(entry => sameQueued(entry, content, turns, captured))) {
        queued.push({
          instruction: content,
          turns,
          ...(captured ? { target: { ...captured } } : {}),
          requestId: newRequestId(),
        })
        workspaceQueuedCount.value = queued.length
      }
      drainQueue()
      return { status: 'queued', target: captured }
    }
    const requestId = newRequestId()
    clearFailedRequest()
    return startOperation(content, turns, captured, requestId)
  }

  async function chooseWorkspaceTarget(raw: WorkspaceCandidate | WorkspaceTarget): Promise<boolean | WorkspaceModificationOutcome> {
    if (!pendingChoice) return selectWorkspaceTarget(raw)
    const pending = pendingChoice
    workspaceChoice.value = null
    pendingChoice = null
    const selected = await selectWorkspaceTarget(raw, { persist: true })
    if (!selected) return false
    return submitWorkspaceModification(pending.instruction, { turns: pending.turns })
  }

  function cancelWorkspaceChoice() {
    workspaceChoice.value = null
    pendingChoice = null
    queued.splice(0)
    workspaceQueuedCount.value = 0
    workspaceError.value = ''
    workspaceNotice.value = '已取消本次修改，原有实验保持不变。'
  }

  function cancelTarget(message: string) {
    if (inFlight) abandonOperation(inFlight, true)
    dropTargetState()
    removePersistedTarget()
    workspaceError.value = ''
    workspaceNotice.value = message
  }

  function clearWorkspaceTarget() {
    cancelTarget('已取消修改目标，原实验保持不变。')
  }

  function cancelWorkspaceModification() {
    cancelTarget('已取消修改目标与当前修改，原实验保持原版本。')
  }

  async function retryWorkspaceModification(): Promise<WorkspaceModificationOutcome> {
    if (inFlight) return { status: 'queued', target: inFlight.target }
    if (!enabled()) {
      return { status: 'error', message: '当前对话暂不能修改实验，请先完成等待或恢复对话。' }
    }
    if (failedRequest) {
      const failed = failedRequest
      clearFailedRequest()
      workspaceError.value = ''
      if (failed.kind === 'uncertain') {
        const preset = { target: failed.target, payload: failed.payload }
        return startOperation(
          failed.instruction,
          failed.turns,
          failed.target,
          failed.payload.request_id,
          preset,
        )
      }
      return startOperation(failed.instruction, failed.turns, failed.target, newRequestId())
    }
    if (queued.length) {
      drainQueue()
      return { status: 'queued' }
    }
    return { status: 'error', message: '没有可重试的修改。' }
  }

  function resumeWorkspaceQueue() {
    if (inFlight || !queued.length) return
    workspaceError.value = ''
    clearFailedRequest()
    drainQueue()
  }

  async function restoreWorkspaceTarget(): Promise<boolean> {
    if (restorePromise) return restorePromise
    if (workspaceTarget.value) return true
    const key = storageKey()
    const storage = resolveStorage()
    if (!key || !storage) return false
    let raw: string | null = null
    try {
      raw = storage.getItem(key)
    } catch {
      return false
    }
    if (!raw) return false
    const stored = parseStoredWorkspaceTarget(raw)
    if (!stored) {
      try {
        storage.removeItem(key)
      } catch {
        // 忽略无效缓存的清理失败。
      }
      return false
    }
    storedKey = key
    const epoch = lifetime
    const version = scope()
    let pending!: Promise<boolean>
    pending = (async () => {
      try {
        const ok = await selectWorkspaceTarget(stored, {
          persist: false,
          upgradeToHead: true,
          clearOnFailure: true,
        })
        if (!alive(epoch, version, currentEpoch, scope)) return false
        if (ok && workspaceTarget.value) {
          persistTarget(workspaceTarget.value)
          workspaceError.value = ''
          workspaceNotice.value = `已恢复修改目标：${workspaceTargetLabel(workspaceTarget.value)}`
        } else {
          removePersistedTarget()
        }
        return ok
      } finally {
        if (restorePromise === pending) restorePromise = null
      }
    })()
    restorePromise = pending
    return pending
  }

  function removeWorkspaceTurn(turnId: string) {
    if (!turnId) return
    if (turnId in workspaceCandidates.value) {
      const next = { ...workspaceCandidates.value }
      delete next[turnId]
      workspaceCandidates.value = next
    }
    if (turnId in workspaceLoading.value) {
      const next = { ...workspaceLoading.value }
      delete next[turnId]
      workspaceLoading.value = next
    }
    clearTargetForSource(turnId, '回合已移除，相关修改目标与排队修改已清除。')
  }

  return {
    labTriggers,
    visualErrors,
    onManualVisual,
    retryManualVisual,
    maybeAutoVisual,
    startEarly,
    resetLabs,
    workspaceTarget,
    workspaceCandidates,
    workspaceLoading,
    workspaceChoice,
    workspaceNotice,
    workspaceError,
    workspaceBusy,
    workspaceRetryable,
    workspaceQueuedCount,
    inspectWorkspaceTurn,
    selectWorkspaceTarget,
    clearWorkspaceTarget,
    cancelWorkspaceChoice,
    chooseWorkspaceTarget,
    submitWorkspaceModification,
    cancelWorkspaceModification,
    retryWorkspaceModification,
    restoreWorkspaceTarget,
    removeWorkspaceTurn,
    resumeWorkspaceQueue,
  }
}
