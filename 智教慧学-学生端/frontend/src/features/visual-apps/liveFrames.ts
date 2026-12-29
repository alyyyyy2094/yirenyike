type LiveFrame = {
  flush: () => Promise<number>
  settled: () => boolean
  hasUnsaved?: () => boolean
  revision?: () => number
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

export function hasUnsavedExperiment(): boolean {
  for (const group of frames.values()) {
    for (const frame of group) if (frame.hasUnsaved?.()) return true
  }
  return false
}

function revisionsOf(list: LiveFrame[]): number[] | null {
  if (!list.every(frame => typeof frame.revision === 'function')) return null
  return list.map(frame => frame.revision!())
}

function sameRevision(list: LiveFrame[], expected?: number): boolean {
  const revisions = revisionsOf(list)
  if (!revisions) return true
  return expected === undefined
    ? revisions.every(value => value === revisions[0])
    : revisions.every(value => value === expected)
}

// 仅对当前挂载的目标版本等待保存，读取详情后再次核对期间有无新操作。
export function liveFrame(appId: string, version: number) {
  const group = frames.get(JSON.stringify([appId, version]))
  if (!group?.size) return
  const mounted = [...group]
  let lastRevision: number | null | undefined
  const unchanged = () => group.size === mounted.length && mounted.every(frame => group.has(frame))
  return {
    async save() {
      lastRevision = undefined
      if (!sameRevision(mounted)) {
        lastRevision = null
        return null
      }
      const revisions = await Promise.all(mounted.map(frame => frame.flush()))
      if (!unchanged()) {
        lastRevision = null
        return null
      }
      const common = revisions.every(value => value === revisions[0]) ? revisions[0] : null
      if (common === null || !sameRevision(mounted, common)) {
        lastRevision = null
        return null
      }
      lastRevision = common
      return common
    },
    settled(expected?: number) {
      if (!unchanged()) return false
      if (!mounted.every(frame => frame.settled())) return false
      if (lastRevision === null && expected === undefined) return false
      const target = expected !== undefined
        ? expected
        : typeof lastRevision === 'number' ? lastRevision : undefined
      return sameRevision(mounted, target)
    },
  }
}
