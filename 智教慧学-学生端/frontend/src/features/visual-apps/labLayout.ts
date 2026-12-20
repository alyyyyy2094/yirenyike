export type LabLayoutMode = 'inline' | 'split' | 'fullscreen'
export type FullscreenKind = 'native' | 'fallback'
export type FullscreenReason = 'other-fullscreen' | 'rejected' | 'unavailable' | 'busy'
export type LayoutReleaseKind = 'split' | 'fullscreen-fallback'

export const LAYOUT_MESSAGES = {
  rejected: '浏览器未允许原生全屏，已改用页面内全屏；按 Esc 或再次点击“切换全屏”返回。',
  unavailable: '当前环境不支持原生全屏，已改用页面内全屏；按 Esc 或再次点击“切换全屏”返回。',
  otherFullscreen: '其他功能正在全屏，未退出原有全屏；已改用页面内全屏；按 Esc 或再次点击“切换全屏”返回。',
  busy: '正在切换全屏，请稍候。',
  exitFailed: '退出全屏失败，请按 Esc 或使用浏览器控件退出。',
  displaced: '其他功能已进入全屏，本实验已返回原布局。',
} as const

export type FullscreenSurface = {
  requestFullscreen?: () => Promise<void> | void
}

export type FullscreenDocument = {
  fullscreenElement: FullscreenSurface | null
  fullscreenEnabled?: boolean
  exitFullscreen?: () => Promise<void> | void
  addEventListener: (type: string, listener: () => void) => void
  removeEventListener: (type: string, listener: () => void) => void
}

export type LayoutEntry = {
  root: () => FullscreenSurface | null
  onRelease: (kind: LayoutReleaseKind) => void
  onFullscreenExit: (reason: 'browser' | 'replaced') => void
}

export type FullscreenRequestResult =
  | { status: 'native'; notice: '' }
  | { status: 'fallback'; reason: Exclude<FullscreenReason, 'busy'>; notice: string }
  | { status: 'blocked'; reason: 'busy'; notice: string }
  | { status: 'cancelled'; notice: '' }

export type FullscreenExitResult = {
  status: 'exited' | 'failed' | 'none'
  notice: string
}

export function layoutClasses(mode: LabLayoutMode, expanded: boolean, fullscreen: FullscreenKind | null) {
  const active = expanded && mode !== 'inline'
  return {
    split: active && mode === 'split',
    'fullscreen-fallback': active && mode === 'fullscreen' && fullscreen === 'fallback',
    'fullscreen-native': active && mode === 'fullscreen' && fullscreen === 'native',
  }
}

export type EscapeContext = {
  key: string
  isComposing: boolean
  defaultPrevented: boolean
  expanded: boolean
  mode: LabLayoutMode
  fullscreen: FullscreenKind | null
  owned: boolean
  focusOwned: boolean
}

export function shouldHandleLayoutEscape(context: EscapeContext): boolean {
  if (context.key !== 'Escape' || context.isComposing || context.defaultPrevented) return false
  if (!context.expanded || context.mode === 'inline') return false
  if (context.mode === 'fullscreen' && context.fullscreen === 'native') return false
  return context.owned && context.focusOwned
}

export function escapeReturnMode(
  mode: LabLayoutMode,
  previousMode: Exclude<LabLayoutMode, 'fullscreen'>,
): Exclude<LabLayoutMode, 'fullscreen'> {
  return mode === 'split' ? 'inline' : previousMode
}

/**
 * 实例级布局协调器：同一页面上的多个实验共享分栏/页面内全屏互斥，
 * 但绝不调用 exitFullscreen 退出不属于本实验的全屏（含其他功能与其他实例）。
 */
export class LabLayoutCoordinator {
  private readonly entries = new Map<symbol, LayoutEntry>()
  private activeSplit: symbol | null = null
  private activeFallback: symbol | null = null
  private nativeOwner: symbol | null = null
  private pending: { token: symbol; promise: Promise<FullscreenRequestResult> } | null = null
  private disposed = false
  private readonly onChange = () => this.handleFullscreenChange()

  constructor(private readonly doc: FullscreenDocument) {
    doc.addEventListener('fullscreenchange', this.onChange)
  }

  register(entry: LayoutEntry): symbol {
    const token = Symbol('lab-layout')
    if (!this.disposed) this.entries.set(token, entry)
    return token
  }

  ownsSplit(token: symbol): boolean {
    return this.activeSplit === token
  }

  ownsFallback(token: symbol): boolean {
    return this.activeFallback === token
  }

  isNativeOwner(token: symbol): boolean {
    return this.nativeOwner === token
  }

  claimSplit(token: symbol): boolean {
    if (!this.entries.has(token)) return false
    const previousSplit = this.activeSplit
    const previousFallback = this.activeFallback
    this.activeSplit = token
    if (previousFallback === token) this.activeFallback = null
    if (previousSplit !== null && previousSplit !== token) this.releaseEntry(previousSplit, 'split')
    if (previousFallback !== null && previousFallback !== token) {
      if (this.activeFallback === previousFallback) this.activeFallback = null
      this.releaseEntry(previousFallback, 'fullscreen-fallback')
    }
    return true
  }

  releaseSplit(token: symbol): void {
    if (this.activeSplit === token) this.activeSplit = null
  }

  claimFallback(token: symbol): boolean {
    if (!this.entries.has(token)) return false
    const previousSplit = this.activeSplit
    const previousFallback = this.activeFallback
    this.activeSplit = null
    this.activeFallback = token
    if (previousSplit !== null && previousSplit !== token) this.releaseEntry(previousSplit, 'split')
    if (previousFallback !== null && previousFallback !== token) this.releaseEntry(previousFallback, 'fullscreen-fallback')
    return true
  }

  releaseFallback(token: symbol): void {
    if (this.activeFallback === token) this.activeFallback = null
  }

  requestFullscreen(token: symbol): Promise<FullscreenRequestResult> {
    const entry = this.entries.get(token)
    if (!entry || this.disposed) return Promise.resolve({ status: 'cancelled', notice: '' })
    if (this.pending) {
      if (this.pending.token === token) return this.pending.promise
      return Promise.resolve({ status: 'blocked', reason: 'busy', notice: LAYOUT_MESSAGES.busy })
    }
    const root = entry.root()
    if (!root || typeof root.requestFullscreen !== 'function' || this.doc.fullscreenEnabled === false) {
      this.claimFallback(token)
      return Promise.resolve({ status: 'fallback', reason: 'unavailable', notice: LAYOUT_MESSAGES.unavailable })
    }
    const current = this.doc.fullscreenElement
    if (current) {
      if (current === root) {
        this.claimNative(token)
        return Promise.resolve({ status: 'native', notice: '' })
      }
      this.claimFallback(token)
      return Promise.resolve({ status: 'fallback', reason: 'other-fullscreen', notice: LAYOUT_MESSAGES.otherFullscreen })
    }
    const promise = this.performRequest(token, root)
    this.pending = { token, promise }
    const settle = () => {
      if (this.pending?.promise === promise) this.pending = null
    }
    void promise.then(settle, settle)
    return promise
  }

  async exitFullscreen(token: symbol): Promise<FullscreenExitResult> {
    if (!this.entries.has(token)) return { status: 'none', notice: '' }
    if (this.nativeOwner === token) {
      const entry = this.entries.get(token)!
      const root = entry.root()
      if (root && this.doc.fullscreenElement === root && typeof this.doc.exitFullscreen === 'function') {
        try {
          await this.doc.exitFullscreen()
        } catch {
          return { status: 'failed', notice: LAYOUT_MESSAGES.exitFailed }
        }
      }
      if (this.nativeOwner === token) {
        this.nativeOwner = null
        if (this.entries.has(token)) this.entries.get(token)!.onFullscreenExit('browser')
      }
      return { status: 'exited', notice: '' }
    }
    if (this.activeFallback === token) {
      this.activeFallback = null
      return { status: 'exited', notice: '' }
    }
    return { status: 'none', notice: '' }
  }

  reset(token: symbol): Promise<void> {
    if (this.activeSplit === token) this.activeSplit = null
    if (this.activeFallback === token) this.activeFallback = null
    if (!this.entries.has(token)) return Promise.resolve()
    if (this.nativeOwner !== token) return Promise.resolve()
    const entry = this.entries.get(token)!
    const root = entry.root()
    this.nativeOwner = null
    if (root && this.doc.fullscreenElement === root && typeof this.doc.exitFullscreen === 'function') {
      return this.safeExit()
    }
    return Promise.resolve()
  }

  unregister(token: symbol): void {
    const entry = this.entries.get(token)
    if (!entry) return
    this.entries.delete(token)
    if (this.activeSplit === token) this.activeSplit = null
    if (this.activeFallback === token) this.activeFallback = null
    if (this.nativeOwner === token) {
      this.nativeOwner = null
      const root = entry.root()
      if (root && this.doc.fullscreenElement === root && typeof this.doc.exitFullscreen === 'function') {
        void this.safeExit()
      }
    }
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    this.doc.removeEventListener('fullscreenchange', this.onChange)
    this.entries.clear()
    this.activeSplit = null
    this.activeFallback = null
    this.nativeOwner = null
    this.pending = null
  }

  private async performRequest(token: symbol, root: FullscreenSurface): Promise<FullscreenRequestResult> {
    try {
      await root.requestFullscreen!()
    } catch {
      if (!this.entries.has(token)) return { status: 'cancelled', notice: '' }
      this.claimFallback(token)
      return { status: 'fallback', reason: 'rejected', notice: LAYOUT_MESSAGES.rejected }
    }
    if (!this.entries.has(token)) {
      if (this.doc.fullscreenElement === root && typeof this.doc.exitFullscreen === 'function') {
        await this.safeExit()
      }
      return { status: 'cancelled', notice: '' }
    }
    if (this.doc.fullscreenElement === root) {
      this.claimNative(token)
      return { status: 'native', notice: '' }
    }
    this.claimFallback(token)
    return this.doc.fullscreenElement
      ? { status: 'fallback', reason: 'other-fullscreen', notice: LAYOUT_MESSAGES.otherFullscreen }
      : { status: 'fallback', reason: 'rejected', notice: LAYOUT_MESSAGES.rejected }
  }

  private claimNative(token: symbol): void {
    if (this.activeSplit !== null) {
      const previous = this.activeSplit
      this.activeSplit = null
      if (previous !== token) this.releaseEntry(previous, 'split')
    }
    if (this.activeFallback !== null) {
      const previous = this.activeFallback
      this.activeFallback = null
      if (previous !== token) this.releaseEntry(previous, 'fullscreen-fallback')
    }
    this.nativeOwner = token
  }

  private releaseEntry(token: symbol, kind: LayoutReleaseKind): void {
    this.entries.get(token)?.onRelease(kind)
  }

  private handleFullscreenChange(): void {
    if (this.disposed) return
    const current = this.doc.fullscreenElement
    if (!current) {
      if (this.nativeOwner !== null) {
        const previous = this.nativeOwner
        this.nativeOwner = null
        if (this.entries.has(previous)) this.entries.get(previous)!.onFullscreenExit('browser')
      }
      return
    }
    let matching: symbol | null = null
    for (const [token, entry] of this.entries) {
      if (entry.root() === current) {
        matching = token
        break
      }
    }
    if (this.nativeOwner !== null && this.nativeOwner !== matching) {
      const previous = this.nativeOwner
      this.nativeOwner = null
      if (this.entries.has(previous)) this.entries.get(previous)!.onFullscreenExit('replaced')
    }
    if (matching !== null && this.nativeOwner !== matching) this.nativeOwner = matching
  }

  private async safeExit(): Promise<void> {
    try {
      await this.doc.exitFullscreen?.()
    } catch {
      // 浏览器拒绝退出时保持原状，不扩大为全局操作。
    }
  }
}

let sharedCoordinator: LabLayoutCoordinator | null = null
let sharedDocument: FullscreenDocument | null = null

export function sharedLayoutCoordinator(): LabLayoutCoordinator | null {
  if (typeof document === 'undefined' || typeof document.addEventListener !== 'function') return null
  const doc = document as unknown as FullscreenDocument
  if (!sharedCoordinator || sharedDocument !== doc) {
    sharedCoordinator?.dispose()
    sharedCoordinator = new LabLayoutCoordinator(doc)
    sharedDocument = doc
  }
  return sharedCoordinator
}
