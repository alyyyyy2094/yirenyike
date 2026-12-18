export const MIN_STEPS_PER_PAGE = 3
export const MAX_STEPS_PER_PAGE = 8
export const STEP_CARD_GAP = 8

export interface StepPage {
  start: number
  end: number
}

function pageHeight(heights: number[], start: number, end: number, gap: number) {
  let total = 0
  for (let index = start; index < end; index += 1) total += Math.max(0, heights[index] || 0)
  return total + Math.max(0, end - start - 1) * gap
}

export function paginateSteps(heights: number[], budget: number, gap = STEP_CARD_GAP): StepPage[] {
  const count = heights.length
  if (!count) return []
  const limit = Number.isFinite(budget) && budget > 0 ? budget : Number.POSITIVE_INFINITY
  const maxPerPage = Math.min(MAX_STEPS_PER_PAGE, count)
  const minRequired = count >= MIN_STEPS_PER_PAGE ? MIN_STEPS_PER_PAGE : 1
  const memo = new Map<number, StepPage[] | null>()

  function solve(start: number): StepPage[] | null {
    if (start >= count) return []
    if (memo.has(start)) return memo.get(start) ?? null
    const remaining = count - start
    const maxK = Math.min(maxPerPage, remaining)
    const minK = remaining >= minRequired ? minRequired : remaining
    for (let size = maxK; size >= minK; size -= 1) {
      const rest = remaining - size
      if (rest > 0 && rest < minRequired) continue
      if (pageHeight(heights, start, start + size, gap) > limit) continue
      const tail = solve(start + size)
      if (tail) {
        const pages = [{ start, end: start + size }, ...tail]
        memo.set(start, pages)
        return pages
      }
    }
    memo.set(start, null)
    return null
  }

  const solved = solve(0)
  if (solved) return solved
  const fallback: StepPage[] = []
  let index = 0
  while (index < count) {
    let size = 1
    while (index + size < count && size < MAX_STEPS_PER_PAGE
      && pageHeight(heights, index, index + size + 1, gap) <= limit) {
      size += 1
    }
    fallback.push({ start: index, end: index + size })
    index += size
  }
  return fallback
}

export function pageIndexForStep(pages: StepPage[], stepIndex: number): number {
  const found = pages.findIndex(page => stepIndex >= page.start && stepIndex < page.end)
  return found >= 0 ? found : 0
}
