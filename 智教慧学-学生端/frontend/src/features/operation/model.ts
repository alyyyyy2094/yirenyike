/** 结构操作题的纯展示规则：结构/遍历标签、可选值池、位号池、已访问值和草稿摘要。 */
import type {
  OpAction, OperationDraft, OperationQuestionItem, OperationState, OperationStatus,
} from '@/api/operation'

export const STRUCT_LABEL: Record<string, string> = {
  stack: '栈',
  queue: '队列',
  linked_list: '链表',
  tree_traversal: '树遍历',
}

export const TRAVERSAL_LABEL: Record<string, string> = {
  preorder: '前序',
  inorder: '中序',
  postorder: '后序',
}

export const INSERT_OPS = ['push', 'enqueue', 'insert_at']

export type OperationLogEntry = { action: OpAction; ok: boolean; error: string | null }

export function isTreeQuestion(question: OperationQuestionItem | null): boolean {
  return question?.structure_type === 'tree_traversal'
}

export function isListQuestion(question: OperationQuestionItem | null): boolean {
  return question?.structure_type === 'linked_list'
}

/** 链表可选值 = 值池 ∪ 画布现有节点值（按值删除的目标可能不在插入值池里）。 */
export function selectableValues(
  question: OperationQuestionItem | null,
  state: OperationState | null,
): string[] {
  const pool = [...(question?.values_pool ?? [])]
  for (const value of state?.slots ?? []) {
    if (value && !pool.includes(value)) pool.push(value)
  }
  return pool
}

/** 链表位号池：插入 1~长度+1，删除 1~长度——取并集，越界由状态机明牌报错。 */
export function posPool(listLength: number): number[] {
  return Array.from({ length: listLength + 1 }, (_, index) => index + 1)
}

/** 树已成功访问的节点值（画布序号徽标 + 防重）。 */
export function pickedValues(log: OperationLogEntry[]): string[] {
  return log
    .filter(entry => entry.ok && entry.action.op === 'pick')
    .map(entry => entry.action.value ?? '')
}

export function operationChoices(structureType: string | undefined): string[] {
  if (structureType === 'stack') return ['push', 'pop']
  if (structureType === 'queue') return ['enqueue', 'dequeue']
  return ['insert_at', 'delete_at', 'delete_value']
}

export function operationLabel(op: string): string {
  if (op === 'insert_at') return '插入'
  if (op === 'delete_at') return '按位删除'
  if (op === 'delete_value') return '按值删除'
  return op
}

export function stepProgress(index: number, total: number): number {
  return Math.min(index + 1, total)
}

/** 题目选择器里的三态标记（与模块卡同口径：每题最新判分）。 */
export function statusMark(statusMap: OperationStatus['per_question'], id: number): string {
  const status = statusMap[String(id)]
  return status === 'right' ? '✓' : status === 'wrong' ? '✗' : '未做'
}

export function draftSummary(draft: OperationDraft): string {
  if (draft.structure_type === 'tree_traversal') {
    const state = draft.initial_state
    return `${TRAVERSAL_LABEL[state.traversal ?? ''] ?? state.traversal} · ${draft.expected_ops.length} 步`
  }
  const length = (draft.initial_state.slots ?? []).length
  return `${length} 节点 · ${draft.expected_ops.length} 步`
}
