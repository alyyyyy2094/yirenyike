export const MAX_GOAL_SELECTIONS = 3

/** 复选框多选只用这一处规则：去重、可取消、最多 3 项。 */
export function toggleGoalSelection(current: string[], optionId: string, max = MAX_GOAL_SELECTIONS): string[] {
  if (current.includes(optionId)) return current.filter(id => id !== optionId)
  if (current.length >= max) return current
  return [...current, optionId]
}

/** “全选本节”按候选顺序取前 3 项，不隐式扩大范围。 */
export function selectAllGoalOptions(optionIds: string[], max = MAX_GOAL_SELECTIONS): string[] {
  return optionIds.slice(0, max)
}

export function allGoalOptionsSelected(optionIds: string[], current: string[], max = MAX_GOAL_SELECTIONS): boolean {
  const ids = optionIds.slice(0, max)
  return ids.length > 0 && ids.every(id => current.includes(id))
}
