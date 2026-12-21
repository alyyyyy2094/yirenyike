type LiveFrame = {
  flush: () => Promise<number>
  settled: () => boolean
}

const frames = new Map<string, Set<LiveFrame>>()

export function registerFrame(appId: string, version: number, frame: LiveFrame) {
  const key = JSON.stringify([appId, version])
  const group = frames.get(key) ?? new Set<LiveFrame>()
  frames.set(key, group)
  group.add(frame)
  return () => {
    group.delete(frame)
    if (!group.size) frames.delete(key)
  }
}

// 仅对当前挂载的目标版本等待保存，读取详情后再次核对期间有无新操作。
export function liveFrame(appId: string, version: number) {
  const group = frames.get(JSON.stringify([appId, version]))
  if (!group?.size) return
  const mounted = [...group]
  return {
    async save() {
      const revisions = await Promise.all(mounted.map(frame => frame.flush()))
      return revisions.every(value => value === revisions[0]) ? revisions[0] : null
    },
    settled: () => group.size === mounted.length &&
      mounted.every(frame => group.has(frame) && frame.settled()),
  }
}
