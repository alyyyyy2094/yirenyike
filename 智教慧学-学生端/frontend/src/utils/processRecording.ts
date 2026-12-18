/**
 * 过程记录偏好（EP-1）：默认开启；设置页保存或启动读取后同步。
 * 不依赖 Vue，便于计时器与请求工具在测试环境复用。
 */
let enabled = true

export function isProcessRecordingEnabled(): boolean {
  return enabled
}

export function setProcessRecordingEnabled(value: boolean | null | undefined) {
  enabled = value !== false
}

/** 仅用于测试重置模块状态。 */
export function resetProcessRecordingPreference() {
  enabled = true
}

/** 启动时读取本人偏好；失败安静保持默认开启，不阻断学习主流程。 */
export async function loadProcessRecordingPreference(): Promise<boolean> {
  try {
    const token = typeof localStorage === 'undefined' ? null : localStorage.getItem('token')
    if (!token) return enabled
    const response = await fetch('/api/preferences', {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    })
    if (!response?.ok) return enabled
    const data = await response.json()
    if (data && typeof data === 'object' && 'process_recording_enabled' in data) {
      enabled = data.process_recording_enabled !== false
    }
  } catch {
    /* 读取失败保留当前值（默认开启） */
  }
  return enabled
}
