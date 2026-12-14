import { describe, expect, it } from 'vitest'
import {
  frameIndex, frameStorageKey, readFrame, writeFrame,
} from '../runtimeFrameFocus'

function memoryStorage() {
  const values = new Map<string, string>()
  return {
    setItem: (key: string, value: string) => { values.set(key, value) },
    getItem: (key: string) => values.get(key) ?? null,
  }
}

describe('教学视图帧位恢复', () => {
  it('按账号、回合和产物分区保存', () => {
    expect(frameStorageKey('101', 'turn-1', 'artifact-1'))
      .toBe('runtime-frame:turn-1:artifact-1:student:101')
  })

  it('保存后可按稳定 frame_id 读回，非法帧返回 -1', () => {
    const storage = memoryStorage()
    const key = frameStorageKey('101', 'turn-1', 'artifact-1')
    writeFrame(key, 'p3', storage)
    expect(readFrame(key, storage)).toBe('p3')
    expect(frameIndex([{ id: 'p0' }, { id: 'p3' }], 'p3')).toBe(1)
    expect(frameIndex([{ id: 'p0' }], 'p9')).toBe(-1)
    expect(frameIndex([{ id: 'p0' }], '')).toBe(-1)
  })
})
