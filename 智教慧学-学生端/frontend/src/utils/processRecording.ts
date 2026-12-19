/**
 * 过程记录偏好（EP-1）：默认开启；设置页保存、启动与切号时同步。
 * 不依赖 Vue，便于计时器与请求工具在测试环境复用。
 */
let enabled = true
let ready = true
let currentToken: string | null = null
const listeners = new Set<(value: boolean) => void>()
const readyWaiters: Array<() => void> = []

function readToken(): string | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem('token')
  } catch {
    return null
  }
}

function notify(next: boolean) {
  for (const listener of [...listeners]) {
    try {
      listener(next)
    } catch {
      /* 订阅者异常不影响主流程 */
    }
  }
}

function drainReady() {
  if (!ready) return
  while (readyWaiters.length) {
    const callback = readyWaiters.shift()
    try {
      callback?.()
    } catch {
      /* 安静丢弃 */
    }
  }
}

export function isProcessRecordingEnabled(): boolean {
  return enabled
}

export function isProcessRecordingReady(): boolean {
  return ready
}

export function subscribeProcessRecording(listener: (value: boolean) => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

export function setProcessRecordingEnabled(value: boolean | null | undefined) {
  const next = value !== false
  const changed = enabled !== next
  enabled = next
  ready = true
  currentToken = readToken()
  if (changed) notify(next)
  drainReady()
}

/** 仅用于测试重置模块状态。 */
export function resetProcessRecordingPreference() {
  enabled = true
  ready = true
  currentToken = null
  readyWaiters.length = 0
  listeners.clear()
}

/** 偏好读取完成后再执行（登录/切号时避免用旧默认值误上报）。 */
export function whenProcessRecordingReady(callback: () => void) {
  if (ready) {
    callback()
    return
  }
  readyWaiters.push(callback)
}

/** 启动/登录/切号时读取本人偏好；失败安静保持默认开启，不阻断学习主流程。 */
export async function loadProcessRecordingPreference(tokenOverride?: string | null): Promise<boolean> {
  const token = tokenOverride !== undefined ? tokenOverride : readToken()
  if (!token) {
    const changed = enabled !== true || !ready
    currentToken = null
    enabled = true
    ready = true
    if (changed) notify(true)
    drainReady()
    return enabled
  }
  const switched = token !== currentToken
  if (switched) {
    currentToken = token
    enabled = true
    ready = false
  }
  try {
    const response = await fetch('/api/preferences', {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    })
    if (currentToken !== token) return enabled
    if (response?.ok) {
      const data = await response.json()
      if (currentToken !== token) return enabled
      if (data && typeof data === 'object' && 'process_recording_enabled' in data) {
        const next = data.process_recording_enabled !== false
        const changed = enabled !== next
        enabled = next
        if (changed) notify(next)
      }
    }
    ready = true
  } catch {
    /* 读取失败按默认开启继续 */
    if (currentToken === token) ready = true
  }
  if (currentToken === token) drainReady()
  return enabled
}
