import { accountStudentId } from '@/utils/accountSession'

const PREFIX = 'runtime-frame'

export function frameStorageKey(studentId: string, turnId: string, artifactId: string) {
  return `${PREFIX}:${turnId}:${artifactId}:student:${studentId}`
}

function storage(): Storage | null {
  try {
    return typeof globalThis.localStorage === 'undefined' ? null : globalThis.localStorage
  } catch {
    return null
  }
}

export function writeFrame(key: string, frameId: string, target: Pick<Storage, 'setItem'> | null = storage()) {
  if (!target || !frameId) return
  try {
    target.setItem(key, frameId)
  } catch {
    // 隐私模式或配额不足时只放弃恢复，不影响当前视图。
  }
}

export function readFrame(key: string, target: Pick<Storage, 'getItem'> | null = storage()) {
  if (!target) return ''
  try {
    return target.getItem(key) || ''
  } catch {
    return ''
  }
}

export function rememberFrame(turnId: string, artifactId: string, frameId: string) {
  const studentId = accountStudentId()
  if (!studentId) return
  writeFrame(frameStorageKey(studentId, turnId, artifactId), frameId)
}

export function recallFrame(turnId: string, artifactId: string) {
  const studentId = accountStudentId()
  return studentId ? readFrame(frameStorageKey(studentId, turnId, artifactId)) : ''
}

export function frameIndex(frames: { id: string }[], frameId: string) {
  return frameId ? frames.findIndex(frame => frame?.id === frameId) : -1
}
