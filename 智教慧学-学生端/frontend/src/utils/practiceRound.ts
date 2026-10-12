/** 本轮题目导航状态；按账号/课程/范围隔离，不是学习账本。 */
export interface PracticeRound { seen: number[]; skipped: number[] }
export const roundKey = (user: number, course: number, names: string[], paper?: number) =>
  `practice-round:${JSON.stringify([user, course, [...names].sort(), paper ?? null])}`
export function parseRound(raw: string | null): PracticeRound {
  try {
    const value = JSON.parse(raw ?? '{}')
    const clean = (ids: unknown): number[] => Array.isArray(ids)
      ? [...new Set(ids.filter(id => Number.isSafeInteger(id) && id > 0))].slice(0, 1000) : []
    const seen = clean(value.seen)
    return { seen, skipped: clean(value.skipped).filter(id => seen.includes(id)) }
  } catch { return { seen: [], skipped: [] } }
}
export function rememberQuestion(round: PracticeRound, id: number, skipped = false): PracticeRound {
  return { seen: [...new Set([...round.seen, id])],
    skipped: skipped ? [...new Set([...round.skipped, id])] : round.skipped }
}
