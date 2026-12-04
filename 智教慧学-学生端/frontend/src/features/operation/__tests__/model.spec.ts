import { describe, expect, it } from 'vitest'
import type { OperationDraft, OperationQuestionItem, OperationState } from '@/api/operation'
import {
  draftSummary, isListQuestion, isTreeQuestion, operationChoices, operationLabel,
  pickedValues, posPool, selectableValues, statusMark, stepProgress,
} from '../model'

function question(overrides: Partial<OperationQuestionItem> = {}): OperationQuestionItem {
  return {
    id: 1,
    course_id: 1,
    structure_type: 'linked_list',
    title: '链表插入',
    description: null,
    initial_state: { type: 'linked_list', slots: ['A', 'B'] },
    expected_ops: [{ op: 'insert_at', value: 'C', pos: 2 }],
    values_pool: ['C', 'D'],
    hint: null,
    difficulty: 2,
    kg_node_name: '链表',
    ...overrides,
  }
}

describe('operation model', () => {
  it('detects tree and list questions', () => {
    expect(isTreeQuestion(question({ structure_type: 'tree_traversal' }))).toBe(true)
    expect(isTreeQuestion(question())).toBe(false)
    expect(isListQuestion(question())).toBe(true)
  })

  it('unions the value pool with current slots for value deletion', () => {
    const state: OperationState = { type: 'linked_list', slots: ['A', 'B'] }
    expect(selectableValues(question(), state)).toEqual(['C', 'D', 'A', 'B'])
    expect(selectableValues(question({ values_pool: ['A'] }), state)).toEqual(['A', 'B'])
  })

  it('builds one-based positions and collected tree picks', () => {
    expect(posPool(3)).toEqual([1, 2, 3, 4])
    expect(pickedValues([
      { action: { op: 'pick', value: 'A' }, ok: true, error: null },
      { action: { op: 'pick', value: 'B' }, ok: false, error: '顺序不对' },
      { action: { op: 'pick', value: 'C' }, ok: true, error: null },
    ])).toEqual(['A', 'C'])
  })

  it('maps structure actions and labels', () => {
    expect(operationChoices('stack')).toEqual(['push', 'pop'])
    expect(operationChoices('queue')).toEqual(['enqueue', 'dequeue'])
    expect(operationChoices('linked_list')).toEqual(['insert_at', 'delete_at', 'delete_value'])
    expect(operationLabel('insert_at')).toBe('插入')
    expect(operationLabel('delete_at')).toBe('按位删除')
    expect(operationLabel('delete_value')).toBe('按值删除')
    expect(operationLabel('pop')).toBe('pop')
    expect(stepProgress(0, 3)).toBe(1)
    expect(stepProgress(2, 3)).toBe(3)
  })

  it('marks right, wrong and untouched questions', () => {
    expect(statusMark({ '1': 'right', '2': 'wrong' }, 1)).toBe('✓')
    expect(statusMark({ '1': 'right', '2': 'wrong' }, 2)).toBe('✗')
    expect(statusMark({}, 3)).toBe('未做')
  })

  it('summarizes linked-list and tree drafts', () => {
    const list: OperationDraft = {
      title: '链表插入', structure_type: 'linked_list',
      initial_state: { type: 'linked_list', slots: ['A', 'B'] },
      expected_ops: [{ op: 'insert_at', value: 'C', pos: 2 }],
    }
    const tree: OperationDraft = {
      title: '中序遍历', structure_type: 'tree_traversal',
      initial_state: { type: 'tree_traversal', traversal: 'inorder', tree: null },
      expected_ops: [{ op: 'pick', value: 'A' }, { op: 'pick', value: 'B' }],
    }
    expect(draftSummary(list)).toBe('2 节点 · 1 步')
    expect(draftSummary(tree)).toBe('中序 · 2 步')
  })
})
