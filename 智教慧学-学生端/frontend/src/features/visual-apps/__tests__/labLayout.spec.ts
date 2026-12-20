import { describe, expect, it } from 'vitest'
import {
  LabLayoutCoordinator,
  LAYOUT_MESSAGES,
  escapeReturnMode,
  layoutClasses,
  shouldHandleLayoutEscape,
  type FullscreenDocument,
  type FullscreenSurface,
  type LayoutEntry,
} from '../labLayout'

type Deferred<T> = {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (reason?: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

class FakeSurface implements FullscreenSurface {
  requestCalls = 0
  implementation: () => Promise<void> | void

  constructor(implementation?: () => Promise<void> | void) {
    this.implementation = implementation ?? (() => {})
  }

  requestFullscreen(): Promise<void> | void {
    this.requestCalls += 1
    return this.implementation()
  }
}

class FakeDocument implements FullscreenDocument {
  fullscreenElement: FullscreenSurface | null = null
  fullscreenEnabled = true
  exitCalls = 0
  private readonly listeners = new Set<() => void>()
  exitImplementation: () => Promise<void> | void = () => {
    this.fullscreenElement = null
    this.emit()
  }

  addEventListener(type: string, listener: () => void): void {
    if (type === 'fullscreenchange') this.listeners.add(listener)
  }

  removeEventListener(type: string, listener: () => void): void {
    if (type === 'fullscreenchange') this.listeners.delete(listener)
  }

  exitFullscreen(): Promise<void> | void {
    this.exitCalls += 1
    return this.exitImplementation()
  }

  emit(): void {
    for (const listener of [...this.listeners]) listener()
  }

  setElement(element: FullscreenSurface | null): void {
    this.fullscreenElement = element
    this.emit()
  }
}

function entryFor(root: FullscreenSurface | null, events: string[]): LayoutEntry {
  return {
    root: () => root,
    onRelease: kind => events.push(`release:${kind}`),
    onFullscreenExit: reason => events.push(`exit:${reason}`),
  }
}

function fixture() {
  const doc = new FakeDocument()
  const coordinator = new LabLayoutCoordinator(doc)
  const rootA = new FakeSurface()
  const rootB = new FakeSurface()
  const eventsA: string[] = []
  const eventsB: string[] = []
  const a = coordinator.register(entryFor(rootA, eventsA))
  const b = coordinator.register(entryFor(rootB, eventsB))
  return { doc, coordinator, rootA, rootB, eventsA, eventsB, a, b }
}

describe('实验宿主布局纯规则', () => {
  it('内嵌、分栏、全屏降级与原生全屏的样式互斥', () => {
    expect(layoutClasses('inline', true, null)).toEqual({
      split: false,
      'fullscreen-fallback': false,
      'fullscreen-native': false,
    })
    expect(layoutClasses('split', true, null)).toEqual({
      split: true,
      'fullscreen-fallback': false,
      'fullscreen-native': false,
    })
    expect(layoutClasses('split', false, null).split).toBe(false)
    expect(layoutClasses('fullscreen', true, 'fallback')).toEqual({
      split: false,
      'fullscreen-fallback': true,
      'fullscreen-native': false,
    })
    expect(layoutClasses('fullscreen', true, 'native')).toEqual({
      split: false,
      'fullscreen-fallback': false,
      'fullscreen-native': true,
    })
  })

  it('Esc 只接管本实例拥有的分栏或页面内全屏，原生全屏交给浏览器', () => {
    const base = {
      key: 'Escape',
      isComposing: false,
      defaultPrevented: false,
      expanded: true,
      mode: 'split' as const,
      fullscreen: null,
      owned: true,
      focusOwned: true,
    }
    expect(shouldHandleLayoutEscape(base)).toBe(true)
    expect(shouldHandleLayoutEscape({ ...base, mode: 'fullscreen', fullscreen: 'fallback' })).toBe(true)
    expect(shouldHandleLayoutEscape({ ...base, mode: 'fullscreen', fullscreen: 'native' })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, expanded: false })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, mode: 'inline' })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, owned: false })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, focusOwned: false })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, key: 'Enter' })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, isComposing: true })).toBe(false)
    expect(shouldHandleLayoutEscape({ ...base, defaultPrevented: true })).toBe(false)
    expect(escapeReturnMode('split', 'split')).toBe('inline')
    expect(escapeReturnMode('fullscreen', 'inline')).toBe('inline')
    expect(escapeReturnMode('fullscreen', 'split')).toBe('split')
  })
})

describe('LabLayoutCoordinator 实例级互斥与全屏生命周期', () => {
  it('分栏与页面内全屏跨实例互斥，旧实例清理不会清掉新持有者', () => {
    const { coordinator, eventsA, eventsB, a, b } = fixture()
    expect(coordinator.claimSplit(a)).toBe(true)
    expect(coordinator.ownsSplit(a)).toBe(true)
    expect(coordinator.claimSplit(b)).toBe(true)
    expect(eventsA).toEqual(['release:split'])
    expect(coordinator.ownsSplit(b)).toBe(true)
    coordinator.releaseSplit(a)
    expect(coordinator.ownsSplit(b)).toBe(true)

    expect(coordinator.claimFallback(a)).toBe(true)
    expect(eventsB).toEqual(['release:split'])
    expect(coordinator.ownsFallback(a)).toBe(true)
    expect(coordinator.ownsSplit(b)).toBe(false)

    expect(coordinator.claimSplit(b)).toBe(true)
    expect(eventsA).toEqual(['release:split', 'release:fullscreen-fallback'])
    expect(coordinator.ownsSplit(b)).toBe(true)
    expect(coordinator.ownsFallback(a)).toBe(false)
    expect(coordinator.releaseFallback(a)).toBeUndefined()
    expect(coordinator.ownsSplit(b)).toBe(true)
  })

  it('其他功能或其他实例已全屏时不请求也不退出，改用页面内全屏并提示', async () => {
    const { doc, coordinator, rootA, a } = fixture()
    const foreign = new FakeSurface()
    doc.fullscreenElement = foreign
    const result = await coordinator.requestFullscreen(a)
    expect(result).toEqual({
      status: 'fallback',
      reason: 'other-fullscreen',
      notice: LAYOUT_MESSAGES.otherFullscreen,
    })
    expect(rootA.requestCalls).toBe(0)
    expect(doc.exitCalls).toBe(0)
    expect(doc.fullscreenElement).toBe(foreign)
    expect(coordinator.ownsFallback(a)).toBe(true)
  })

  it('环境不支持或申请被拒时明确降级，重复点击合并为一次请求，其他实例请求忙', async () => {
    const env = fixture()
    env.doc.fullscreenEnabled = false
    expect(await env.coordinator.requestFullscreen(env.a)).toEqual({
      status: 'fallback',
      reason: 'unavailable',
      notice: LAYOUT_MESSAGES.unavailable,
    })
    expect(env.rootA.requestCalls).toBe(0)
    expect(env.coordinator.ownsFallback(env.a)).toBe(true)

    const gate = deferred<void>()
    const rejected = fixture()
    rejected.rootA.implementation = () => gate.promise
    const first = rejected.coordinator.requestFullscreen(rejected.a)
    const repeated = rejected.coordinator.requestFullscreen(rejected.a)
    expect(repeated).toBe(first)
    expect(rejected.rootA.requestCalls).toBe(1)
    expect(await rejected.coordinator.requestFullscreen(rejected.b)).toEqual({
      status: 'blocked',
      reason: 'busy',
      notice: LAYOUT_MESSAGES.busy,
    })
    expect(rejected.rootB.requestCalls).toBe(0)
    gate.reject(new DOMException('denied', 'NotAllowedError'))
    await expect(first).resolves.toEqual({
      status: 'fallback',
      reason: 'rejected',
      notice: LAYOUT_MESSAGES.rejected,
    })
    expect(rejected.rootA.requestCalls).toBe(1)
    expect(rejected.coordinator.ownsFallback(rejected.a)).toBe(true)
    expect(rejected.doc.exitCalls).toBe(0)
  })

  it('原生全屏成功后登记持有者，退出或被他处全屏取代只恢复本实例状态且不退出他处', async () => {
    const { doc, coordinator, rootA, eventsA, a } = fixture()
    rootA.implementation = () => {
      doc.fullscreenElement = rootA
    }
    let settled = false
    doc.addEventListener('fullscreenchange', () => { settled = true })
    expect(await coordinator.requestFullscreen(a)).toEqual({ status: 'native', notice: '' })
    expect(coordinator.isNativeOwner(a)).toBe(true)
    expect(doc.exitCalls).toBe(0)

    const foreign = new FakeSurface()
    doc.setElement(foreign)
    expect(coordinator.isNativeOwner(a)).toBe(false)
    expect(eventsA).toEqual(['exit:replaced'])
    expect(doc.exitCalls).toBe(0)
    expect(doc.fullscreenElement).toBe(foreign)
    expect(settled).toBe(true)
  })

  it('fullscreenchange 退出本实例原生全屏时通知一次，外部退出失败保持原状', async () => {
    const { doc, coordinator, rootA, eventsA, a } = fixture()
    rootA.implementation = () => {
      doc.fullscreenElement = rootA
    }
    await coordinator.requestFullscreen(a)
    const exited = await coordinator.exitFullscreen(a)
    expect(exited).toEqual({ status: 'exited', notice: '' })
    expect(doc.exitCalls).toBe(1)
    expect(doc.fullscreenElement).toBeNull()
    expect(eventsA).toEqual(['exit:browser'])
    expect(coordinator.isNativeOwner(a)).toBe(false)

    const failing = fixture()
    failing.rootA.implementation = () => {
      failing.doc.fullscreenElement = failing.rootA
    }
    await failing.coordinator.requestFullscreen(failing.a)
    failing.doc.exitImplementation = () => Promise.reject(new Error('blocked'))
    expect(await failing.coordinator.exitFullscreen(failing.a)).toEqual({
      status: 'failed',
      notice: LAYOUT_MESSAGES.exitFailed,
    })
    expect(failing.doc.exitCalls).toBe(1)
    expect(failing.coordinator.isNativeOwner(failing.a)).toBe(true)
    expect(failing.doc.fullscreenElement).toBe(failing.rootA)
    expect(failing.eventsA).toEqual([])
  })

  it('页面内全屏退出只清自身，不触碰文档全屏；非持有者退出返回 none', async () => {
    const { doc, coordinator, a, b } = fixture()
    expect(await coordinator.requestFullscreen(a)).toMatchObject({ status: 'fallback' })
    expect(await coordinator.exitFullscreen(a)).toEqual({ status: 'exited', notice: '' })
    expect(coordinator.ownsFallback(a)).toBe(false)
    expect(doc.exitCalls).toBe(0)

    const foreign = new FakeSurface()
    doc.fullscreenElement = foreign
    expect(await coordinator.exitFullscreen(b)).toEqual({ status: 'none', notice: '' })
    expect(doc.exitCalls).toBe(0)
    expect(doc.fullscreenElement).toBe(foreign)
  })

  it('卸载时只有自己持有原生全屏才退出，其他全屏与页面内状态不受影响', async () => {
    const { doc, coordinator, rootA, rootB, a, b } = fixture()
    rootA.implementation = () => {
      doc.fullscreenElement = rootA
    }
    await coordinator.requestFullscreen(a)
    expect(coordinator.claimSplit(b)).toBe(true)
    coordinator.unregister(b)
    expect(coordinator.ownsSplit(b)).toBe(false)
    expect(doc.exitCalls).toBe(0)

    coordinator.unregister(a)
    expect(doc.exitCalls).toBe(1)
    expect(doc.fullscreenElement).toBeNull()
    expect(coordinator.isNativeOwner(a)).toBe(false)
    expect(coordinator.ownsSplit(a)).toBe(false)

    const foreignFixture = fixture()
    const foreign = new FakeSurface()
    foreignFixture.doc.fullscreenElement = foreign
    await foreignFixture.coordinator.requestFullscreen(foreignFixture.a)
    foreignFixture.coordinator.unregister(foreignFixture.a)
    expect(foreignFixture.doc.exitCalls).toBe(0)
    expect(foreignFixture.doc.fullscreenElement).toBe(foreign)
    expect(rootB.requestCalls).toBe(0)
  })

  it('重置释放本实例样式与全屏但不触发回调，且跳过非本实例全屏', async () => {
    const { doc, coordinator, rootA, eventsA, a } = fixture()
    rootA.implementation = () => {
      doc.fullscreenElement = rootA
    }
    await coordinator.requestFullscreen(a)
    await coordinator.reset(a)
    expect(doc.exitCalls).toBe(1)
    expect(doc.fullscreenElement).toBeNull()
    expect(eventsA).toEqual([])
    expect(coordinator.isNativeOwner(a)).toBe(false)

    const other = fixture()
    const foreign = new FakeSurface()
    other.doc.fullscreenElement = foreign
    other.coordinator.claimSplit(other.a)
    await other.coordinator.reset(other.a)
    expect(other.coordinator.ownsSplit(other.a)).toBe(false)
    expect(other.doc.exitCalls).toBe(0)
    expect(other.doc.fullscreenElement).toBe(foreign)
  })

  it('销毁协调器移除监听，之后注册的实例请求直接取消', async () => {
    const { doc, coordinator, eventsA, a } = fixture()
    coordinator.dispose()
    doc.setElement(null)
    expect(eventsA).toEqual([])
    expect(await coordinator.requestFullscreen(a)).toEqual({ status: 'cancelled', notice: '' })
  })
})
