import type { Kind } from '@/features/visual-apps/api'

export type WorkspaceSourceRef = { kind: Kind; id: string }

export type WorkspaceTarget = {
  sourceTurn: string
  appId: string
  version: number
  headVersion?: number
  title?: string
  stateRevision?: number
}

export type WorkspaceCandidate = WorkspaceTarget & {
  headVersion: number
  title: string
  stateRevision: number
}

export type WorkspaceEditRequest = {
  request_id: string
  source: { kind: 'workspace'; id: string }
  mode: 'edit'
  instruction: string
  app_id: string
  base_version: number
  state_revision: number
  force_new: false
}

export type WorkspaceTargetErrorCode =
  | 'invalid_target'
  | 'cross_source'
  | 'stale_version'
  | 'invalid_instruction'
  | 'invalid_request'
  | 'invalid_revision'
  | 'invalid_list'

export class WorkspaceTargetError extends Error {
  readonly code: WorkspaceTargetErrorCode
  readonly headVersion?: number

  constructor(code: WorkspaceTargetErrorCode, headVersion?: number) {
    super(code)
    this.name = 'WorkspaceTargetError'
    this.code = code
    this.headVersion = headVersion
  }
}

export function workspaceTargetErrorMessage(error: unknown): string {
  if (!(error instanceof WorkspaceTargetError)) return '无法确认修改目标，请重新选择本人实验。'
  switch (error.code) {
    case 'cross_source':
      return '该实验不属于所选来源回合，已拒绝跨来源修改。'
    case 'stale_version':
      return error.headVersion
        ? `该实验已有新版本 v${error.headVersion}，请选择最新版本后再修改。`
        : '该实验已有新版本，请选择最新版本后再修改。'
    case 'invalid_instruction':
      return '修改内容需为 1～8000 字。'
    case 'invalid_request':
      return '无法生成有效的修改请求编号，请重试。'
    case 'invalid_revision':
      return '无法确认实验已保存的状态版本，请先处理状态同步后再修改。'
    case 'invalid_list':
      return '实验列表响应格式异常，请重试。'
    default:
      return '修改目标信息无效，请重新选择本人实验。'
  }
}

function record(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : undefined
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function positiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 1
}

function nonNegativeInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

export function isWorkspaceTarget(value: unknown): value is WorkspaceTarget {
  const item = record(value)
  if (!item) return false
  for (const key of ['sourceTurn', 'appId'] as const) {
    const id = item[key]
    if (typeof id !== 'string' || !id.trim() || id !== id.trim()) return false
  }
  if (!positiveInt(item.version)) return false
  if (item.headVersion !== undefined && !positiveInt(item.headVersion)) return false
  if (item.stateRevision !== undefined && !nonNegativeInt(item.stateRevision)) return false
  if (item.title !== undefined && typeof item.title !== 'string') return false
  return true
}

export function targetSource(target: WorkspaceTarget): WorkspaceSourceRef {
  return { kind: 'workspace', id: target.sourceTurn }
}

export function sourceMatchesTarget(target: WorkspaceTarget, source: WorkspaceSourceRef): boolean {
  return source.kind === 'workspace' && !!source.id && source.id === target.sourceTurn
}

export function assertTargetSource(target: WorkspaceTarget, source: WorkspaceSourceRef): void {
  if (!isWorkspaceTarget(target) || !sourceMatchesTarget(target, source)) {
    throw new WorkspaceTargetError('cross_source')
  }
}

export function parseWorkspaceCandidate(raw: unknown, expectedTurn?: string): WorkspaceCandidate | null {
  const item = record(raw)
  if (!item) return null
  const source = record(item.source)
  if (!source || source.kind !== 'workspace') return null
  const sourceTurn = typeof source.id === 'string' ? source.id : ''
  if (!sourceTurn.trim() || sourceTurn !== sourceTurn.trim() || sourceTurn.length > 128) return null
  if (expectedTurn !== undefined && sourceTurn !== expectedTurn) return null
  const rawAppId = typeof item.app_id === 'string' ? item.app_id : ''
  if (!rawAppId.trim() || rawAppId !== rawAppId.trim()) return null
  const appId = rawAppId
  if (!positiveInt(item.version)) return null
  const version = item.version
  if (item.head_version !== undefined && !positiveInt(item.head_version)) return null
  const headVersion = item.head_version === undefined ? version : item.head_version
  if (headVersion < version) return null
  if (item.title !== undefined && typeof item.title !== 'string') return null
  let stateRevision = 0
  if (item.state !== undefined && item.state !== null) {
    const state = record(item.state)
    if (!state || !nonNegativeInt(state.revision)) return null
    stateRevision = state.revision
  }
  return {
    sourceTurn,
    appId,
    version,
    headVersion,
    title: text(item.title) || appId,
    stateRevision,
  }
}

export function parseWorkspaceCandidatePage(raw: unknown, expectedTurn: string): WorkspaceCandidate[] {
  const page = record(raw)
  if (!page || !Array.isArray(page.items)) throw new WorkspaceTargetError('invalid_list')
  const byApp = new Map<string, WorkspaceCandidate>()
  for (const item of page.items) {
    const candidate = parseWorkspaceCandidate(item, expectedTurn)
    if (!candidate) continue
    const key = `${candidate.sourceTurn}\u0000${candidate.appId}`
    const previous = byApp.get(key)
    if (!previous || candidate.headVersion > previous.headVersion
      || (candidate.headVersion === previous.headVersion && candidate.version > previous.version)) {
      byApp.set(key, candidate)
    }
  }
  return [...byApp.values()]
}

export function validateTargetDetail(raw: unknown, target: WorkspaceTarget): WorkspaceCandidate {
  const item = record(raw)
  const source = record(item?.source)
  if (!item || !source || source.kind !== 'workspace' || typeof source.id !== 'string'
    || source.id !== target.sourceTurn) {
    throw new WorkspaceTargetError('cross_source')
  }
  const appId = typeof item.app_id === 'string' ? item.app_id : ''
  if (!appId.trim() || appId !== appId.trim() || appId !== target.appId
    || !positiveInt(item.version) || item.version !== target.version) {
    throw new WorkspaceTargetError('invalid_target')
  }
  if (item.head_version !== undefined && !positiveInt(item.head_version)) {
    throw new WorkspaceTargetError('invalid_target')
  }
  const headVersion = item.head_version === undefined ? item.version : item.head_version
  if (headVersion > item.version) throw new WorkspaceTargetError('stale_version', headVersion)
  let stateRevision = 0
  if (item.state !== undefined && item.state !== null) {
    const state = record(item.state)
    if (!state || !nonNegativeInt(state.revision)) throw new WorkspaceTargetError('invalid_revision')
    stateRevision = state.revision
  }
  if (item.title !== undefined && typeof item.title !== 'string') {
    throw new WorkspaceTargetError('invalid_target')
  }
  return {
    sourceTurn: target.sourceTurn,
    appId,
    version: item.version,
    headVersion,
    title: text(item.title) || appId,
    stateRevision,
  }
}

export function candidateToTarget(candidate: WorkspaceCandidate): WorkspaceTarget {
  return {
    sourceTurn: candidate.sourceTurn,
    appId: candidate.appId,
    version: candidate.version,
    headVersion: candidate.headVersion,
    title: candidate.title,
    stateRevision: candidate.stateRevision,
  }
}

function isUsableCandidate(value: WorkspaceCandidate): boolean {
  const item = record(value)
  if (!item) return false
  if (!text(item.sourceTurn) || !text(item.appId) || !positiveInt(item.version)) return false
  if (!positiveInt(item.headVersion) || item.headVersion < item.version) return false
  if (!nonNegativeInt(item.stateRevision)) return false
  if (typeof item.title !== 'string') return false
  return true
}

export type TargetResolution =
  | { status: 'target'; target: WorkspaceTarget }
  | { status: 'ambiguous'; candidates: WorkspaceCandidate[] }
  | { status: 'none' }

export function resolveModificationTarget(input: {
  candidates: WorkspaceCandidate[]
  manual?: WorkspaceTarget | null
}): TargetResolution {
  if (input.manual) {
    if (!isWorkspaceTarget(input.manual)) throw new WorkspaceTargetError('invalid_target')
    return { status: 'target', target: { ...input.manual } }
  }
  const byApp = new Map<string, WorkspaceCandidate>()
  for (const candidate of input.candidates) {
    if (!isUsableCandidate(candidate)) continue
    const key = `${candidate.sourceTurn}\u0000${candidate.appId}`
    const previous = byApp.get(key)
    if (!previous || candidate.version > previous.version
      || (candidate.version === previous.version && candidate.headVersion > previous.headVersion)) {
      byApp.set(key, candidate)
    }
  }
  const available = [...byApp.values()]
  if (!available.length) return { status: 'none' }
  if (available.length === 1) return { status: 'target', target: candidateToTarget(available[0]) }
  return { status: 'ambiguous', candidates: available }
}

export function buildWorkspaceEditRequest(input: {
  target: WorkspaceTarget
  instruction: string
  requestId: string
  stateRevision?: number
}): WorkspaceEditRequest {
  const target = input.target
  if (!isWorkspaceTarget(target)) throw new WorkspaceTargetError('invalid_target')
  const instruction = typeof input.instruction === 'string' ? input.instruction.trim() : ''
  if (!instruction || instruction.length > 8000) throw new WorkspaceTargetError('invalid_instruction')
  const requestId = typeof input.requestId === 'string' ? input.requestId.trim() : ''
  if (!requestId || requestId.length > 128) throw new WorkspaceTargetError('invalid_request')
  const stateRevision = input.stateRevision ?? target.stateRevision
  if (!nonNegativeInt(stateRevision)) throw new WorkspaceTargetError('invalid_revision')
  return {
    request_id: requestId,
    source: { kind: 'workspace', id: target.sourceTurn },
    mode: 'edit',
    instruction,
    app_id: target.appId,
    base_version: target.version,
    state_revision: stateRevision,
    force_new: false,
  }
}

export function workspaceRequestKey(payload: WorkspaceEditRequest): string {
  return JSON.stringify([
    payload.source.kind,
    payload.source.id,
    payload.mode,
    payload.app_id,
    payload.base_version,
    payload.state_revision,
    payload.instruction,
    payload.force_new,
  ])
}

export function sameWorkspaceRequest(left: WorkspaceEditRequest, right: WorkspaceEditRequest): boolean {
  return workspaceRequestKey(left) === workspaceRequestKey(right)
}

export function serializeWorkspaceTarget(target: WorkspaceTarget): string {
  if (!isWorkspaceTarget(target)) throw new WorkspaceTargetError('invalid_target')
  return JSON.stringify({
    sourceTurn: target.sourceTurn,
    appId: target.appId,
    version: target.version,
  })
}

export function parseStoredWorkspaceTarget(raw: string | null | undefined): WorkspaceTarget | null {
  if (typeof raw !== 'string' || !raw.trim()) return null
  let value: unknown
  try {
    value = JSON.parse(raw)
  } catch {
    return null
  }
  const item = record(value)
  if (!item) return null
  const keys = Object.keys(item)
  if (keys.length !== 3 || !keys.includes('sourceTurn') || !keys.includes('appId') || !keys.includes('version')) {
    return null
  }
  const sourceTurn = text(item.sourceTurn)
  const appId = text(item.appId)
  if (!sourceTurn || !appId || !positiveInt(item.version)) return null
  return { sourceTurn, appId, version: item.version }
}

export function workspaceTargetLabel(target: WorkspaceTarget): string {
  const title = text(target.title) || target.appId
  return `${title} · v${target.version}（回合 ${target.sourceTurn}）`
}

export function workspaceCandidateLabel(candidate: WorkspaceCandidate): string {
  const title = text(candidate.title) || candidate.appId
  return `${title} · v${candidate.version}（回合 ${candidate.sourceTurn}）`
}

const CREATE_INTENT = /(?:给我|帮我|我要|想要|来个|来一个|做|生成|设计|画|演示|展示).{0,18}(?:流程图|互动图|交互式|可视化|动画演示|模拟器|实验|示意图)/
const EDIT_OVERRIDE = /(?:把|将).{0,16}(?:改成|改为|换成|换为|调整|调成|增加|减少|删除|去掉)/
const MODIFY_INTENT = /(?:改成|改为|换成|换为|变为|变成|增加到|增大到|增大到|减少到|降低到|扩大到|缩小到|缩到|降到|升到|调成|调整为|调整成|修改|改动|增加|加上|添加|补齐|补充|删除|删掉|去掉|移除|支持|实现|加入|启用|禁用|重命名|改名)/
const QUESTION_INTENT = /^(?:为什么|为何|怎么|如何|是什么|什么是|是否|能不能|可不可以|能否|请问|哪个|哪些|多少)|[?？]\s*$/

export function looksLikeWorkspaceModification(value: string): boolean {
  const content = typeof value === 'string' ? value.trim() : ''
  if (!content || content.length > 8000) return false
  if (QUESTION_INTENT.test(content)) return false
  if (CREATE_INTENT.test(content) && !EDIT_OVERRIDE.test(content)) return false
  return MODIFY_INTENT.test(content)
}
