import { validSnapshot } from './runtime'

export type Snapshot = Record<string, unknown>

export type StatePayload = {
  schema: string
  revision: number
  last_seq: number
  snapshot: Snapshot
}

export type SavedState = {
  schema: string
  revision: number
  last_seq: number
  snapshot: Snapshot
}

export type LatestDetail = {
  app_id: string
  version: number
  artifact?: { state_schema?: string }
  state?: {
    schema: string
    revision: number
    last_seq: number
    snapshot: unknown
  } | null
}

export type SyncErrorKind = 'network' | 'conflict' | 'invalid' | 'recovery'

export type FrameSyncOptions = {
  appId: string
  version: number
  schema: string
  base?: string
  state?: {
    schema: string
    revision: number
    last_seq: number
    snapshot: Snapshot
  } | null
  debounceMs?: number
  put: (url: string, payload: StatePayload) => Promise<{ revision: number }>
  loadLatest: () => Promise<LatestDetail>
  isCurrentAccount: () => boolean
  onAck?: (revision: number) => void
  onError?: (message: string, kind: SyncErrorKind) => void
  onRecovered?: (state: SavedState) => void
}

const MESSAGES = {
  network: '状态未同步，请重试或重新打开最新版本。',
  rejected: '状态内容未被接受，请修改后重试或重新打开最新版本。',
  conflict: '状态已在其他操作中更新，本地修改尚未保存。请放弃本地修改并重新读取最新状态。',
  invalid: '异常状态已拒绝保存。',
  recovery: '无法读取最新状态，请检查权限或网络后重试。',
  incompatible: '最新状态与当前版本不兼容，请重新打开该版本。',
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

// 服务端可重排对象键，数组顺序仍属于学习状态。
function snapshotKey(snapshot: Snapshot): string {
  return JSON.stringify(snapshot, (_, value) =>
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]]))
      : value)
}

function statusOf(error: unknown): number | undefined {
  if (!error || typeof error !== 'object') return undefined
  const value = error as { status?: unknown; response?: { status?: unknown } }
  if (typeof value.response?.status === 'number') return value.response.status
  return typeof value.status === 'number' ? value.status : undefined
}

export class FrameSync {
  private readonly appId: string
  private readonly version: number
  private readonly schema: string
  private readonly base: string
  private readonly debounceMs: number
  private readonly options: FrameSyncOptions
  private revisionValue: number
  private lastSeqValue: number
  private restoredKey: string | undefined
  private pendingSnapshot: Snapshot | undefined
  private timer: ReturnType<typeof setTimeout> | undefined
  private draining: Promise<number> | undefined
  private reloading: Promise<SavedState> | undefined
  private conflict = false
  private dead = false

  constructor(options: FrameSyncOptions) {
    this.options = options
    this.appId = options.appId
    this.version = options.version
    this.schema = options.schema
    this.base = options.base ?? '/visual-apps'
    this.debounceMs = options.debounceMs ?? 450
    this.revisionValue = options.state?.revision ?? 0
    this.lastSeqValue = options.state?.last_seq ?? 0
    if (options.state?.schema === this.schema && validSnapshot(options.state.snapshot)) {
      this.restoredKey = snapshotKey(options.state.snapshot)
    }
  }

  get revision(): number {
    return this.revisionValue
  }

  get lastSeq(): number {
    return this.lastSeqValue
  }

  get pending(): Snapshot | undefined {
    return this.pendingSnapshot
  }

  get saving(): boolean {
    return this.draining !== undefined
  }

  get inConflict(): boolean {
    return this.conflict
  }

  get disposed(): boolean {
    return this.dead
  }

  enqueue(snapshot: unknown): boolean {
    if (this.dead || !this.options.isCurrentAccount()) return false
    if (!validSnapshot(snapshot)) {
      this.fail(MESSAGES.invalid, 'invalid')
      return false
    }
    // 恢复时制品可能原样回报已保存快照。存在本地操作时必须保留回退到初值的意图。
    if (this.restoredKey !== undefined && !this.conflict && !this.draining &&
        this.pendingSnapshot === undefined && snapshotKey(snapshot) === this.restoredKey) return true
    this.pendingSnapshot = clone(snapshot)
    if (this.conflict) return true
    this.armTimer()
    return true
  }

  cancelScheduled(): void {
    this.clearTimer()
  }

  flush(): Promise<number> {
    this.clearTimer()
    if (this.dead) return Promise.reject(new Error('实例已卸载'))
    if (!this.options.isCurrentAccount()) return Promise.reject(new Error('账号已切换'))
    if (this.conflict) return Promise.reject(new Error('状态冲突尚未解决'))
    if (this.draining) return this.draining
    if (this.pendingSnapshot === undefined) return Promise.resolve(this.revisionValue)
    const run = this.drain().finally(() => {
      if (this.draining === run) this.draining = undefined
    })
    this.draining = run
    return run
  }

  reload(): Promise<SavedState> {
    if (this.dead) return Promise.reject(new Error('实例已卸载'))
    if (!this.options.isCurrentAccount()) return Promise.reject(new Error('账号已切换'))
    if (!this.conflict) return Promise.reject(new Error('当前没有状态冲突'))
    if (this.reloading) return this.reloading
    const run = this.doReload().finally(() => {
      if (this.reloading === run) this.reloading = undefined
    })
    this.reloading = run
    return run
  }

  dispose(): void {
    this.dead = true
    this.clearTimer()
    this.pendingSnapshot = undefined
  }

  private async drain(): Promise<number> {
    while (true) {
      if (this.dead) throw new Error('实例已卸载')
      if (!this.options.isCurrentAccount()) throw new Error('账号已切换')
      if (this.conflict) throw new Error('状态冲突尚未解决')
      const snapshot = this.pendingSnapshot
      if (snapshot === undefined) return this.revisionValue
      this.pendingSnapshot = undefined
      const revision = this.revisionValue
      const lastSeq = ++this.lastSeqValue
      const payload: StatePayload = { schema: this.schema, revision, last_seq: lastSeq, snapshot }
      let result: { revision: number }
      try {
        result = await this.options.put(this.stateUrl(), payload)
      } catch (error) {
        if (this.dead || !this.options.isCurrentAccount()) throw error
        if (this.pendingSnapshot === undefined) this.pendingSnapshot = snapshot
        const status = statusOf(error)
        if (status === 409) {
          this.conflict = true
          this.clearTimer()
          this.fail(MESSAGES.conflict, 'conflict')
        } else if (status === 422) {
          this.fail(MESSAGES.rejected, 'network')
        } else {
          this.fail(MESSAGES.network, 'network')
        }
        throw error
      }
      if (this.dead || !this.options.isCurrentAccount()) throw new Error('账号已切换或实例已卸载')
      if (!result || !Number.isSafeInteger(result.revision) || result.revision !== revision + 1) {
        if (this.pendingSnapshot === undefined) this.pendingSnapshot = snapshot
        this.fail(MESSAGES.network, 'network')
        throw new Error('状态响应无效')
      }
      this.restoredKey = undefined
      this.revisionValue = result.revision
      this.options.onAck?.(result.revision)
    }
  }

  private async doReload(): Promise<SavedState> {
    const confirmed = this.pendingSnapshot
    let detail: LatestDetail
    try {
      detail = await this.options.loadLatest()
    } catch (error) {
      if (this.dead || !this.options.isCurrentAccount()) throw error
      this.fail(MESSAGES.recovery, 'recovery')
      throw error
    }
    if (this.dead || !this.options.isCurrentAccount()) throw new Error('账号已切换或实例已卸载')
    // 用户只确认放弃点击恢复时的内容，读取期间的新操作必须再次确认。
    if (this.pendingSnapshot !== confirmed) {
      this.fail('读取期间又有新操作，请重新确认是否放弃本地修改。', 'recovery')
      throw new Error('本地状态已变化')
    }
    if (!detail || detail.app_id !== this.appId || detail.version !== this.version) {
      this.fail(MESSAGES.recovery, 'recovery')
      throw new Error('最新状态版本不匹配')
    }
    if (detail.artifact?.state_schema !== this.schema) {
      this.fail(MESSAGES.incompatible, 'recovery')
      throw new Error('最新状态格式不兼容')
    }
    const state = detail.state
    if (
      !state ||
      state.schema !== this.schema ||
      !validSnapshot(state.snapshot) ||
      !Number.isSafeInteger(state.revision) ||
      state.revision <= this.revisionValue ||
      !Number.isSafeInteger(state.last_seq) ||
      state.last_seq < 0
    ) {
      this.fail(MESSAGES.incompatible, 'recovery')
      throw new Error('最新状态内容不合法')
    }
    const recovered: SavedState = {
      schema: state.schema,
      revision: state.revision,
      last_seq: state.last_seq,
      snapshot: clone(state.snapshot),
    }
    this.restoredKey = snapshotKey(recovered.snapshot)
    this.revisionValue = recovered.revision
    this.lastSeqValue = recovered.last_seq
    this.pendingSnapshot = undefined
    this.conflict = false
    this.clearTimer()
    this.options.onRecovered?.(clone(recovered))
    return recovered
  }

  private stateUrl(): string {
    return `${this.base}/${this.appId}/versions/${this.version}/state`
  }

  private clearTimer(): void {
    if (this.timer === undefined) return
    clearTimeout(this.timer)
    this.timer = undefined
  }

  private armTimer(): void {
    this.clearTimer()
    this.timer = setTimeout(() => {
      this.timer = undefined
      if (this.dead) return
      void this.flush().catch(() => {})
    }, this.debounceMs)
  }

  private fail(message: string, kind: SyncErrorKind): void {
    if (this.dead || !this.options.isCurrentAccount()) return
    this.options.onError?.(message, kind)
  }
}
