/**
 * shader 高光时刻的触发判据（纯函数，vitest 覆盖）。
 *
 * 设计纪律：动效只给里程碑——平时答题只有文本横幅，连对/破档/核销才触发一次性微光。
 * 全部判据可复算、无副作用；存储读写由调用方（localStorage）承担。
 */

/** 掌握度"已掌握"档位线（与图谱染色绿档同线 0.7，不发明第二套口径） */
export const MASTERED_LINE = 0.7

/** 连对里程碑间隔：每连对 5 题触发一次 */
export const STREAK_STEP = 5

/** 连对计数：答对 +1，答错/部分分清零（部分分不算连对） */
export function bumpStreak(prev: number, isCorrect: boolean): number {
  return isCorrect ? prev + 1 : 0
}

/** 是否命中连对里程碑（5/10/…，每满 STREAK_STEP 触发一次） */
export function isStreakMilestone(streak: number): boolean {
  return streak > 0 && streak % STREAK_STEP === 0
}

/**
 * 掌握度是否跨越"已掌握"档位线（向上跨越才算高光）。
 * before 为 null（提交前无记录/查询失败）不触发——没有对照就不算"突破"。
 */
export function crossedMasteryLine(
  before: number | null,
  after: number | null,
): boolean {
  if (before === null || after === null) return false
  return before < MASTERED_LINE && after >= MASTERED_LINE
}

/**
 * 计划项"新核销"对比：返回本次新变为 done 的条目 id（上限 2，防一次闪一片）。
 * prevDoneIds === null 表示首次见到该计划（无上次快照）——只初始化不触发，
 * 避免换新计划时把既有 done 项全部闪一遍。
 */
export function pickFreshlyDone(
  prevDoneIds: number[] | null,
  items: Array<{ id: number; status: string }>,
): number[] {
  if (prevDoneIds === null) return []
  const prev = new Set(prevDoneIds)
  return items
    .filter((it) => it.status === 'done' && !prev.has(it.id))
    .map((it) => it.id)
    .slice(0, 2)
}

/** localStorage 键名（按计划 id 隔离，计划替换后旧键自然失效） */
export function planSeenKey(planId: number): string {
  return `chuma_plan_done_ids:${planId}`
}

/** 读取某计划上次见到的 done id 快照；无记录返回 null（=首次见到） */
export function readSeenDoneIds(planId: number): number[] | null {
  try {
    const raw = localStorage.getItem(planSeenKey(planId))
    if (raw === null) return null
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === 'number') : null
  } catch {
    return null
  }
}

/** 写回某计划的 done id 快照；失败安静丢弃（装饰性状态，不阻塞主链路） */
export function writeSeenDoneIds(planId: number, ids: number[]): void {
  try {
    localStorage.setItem(planSeenKey(planId), JSON.stringify(ids))
  } catch {
    /* 隐私模式等场景写入失败可接受 */
  }
}
