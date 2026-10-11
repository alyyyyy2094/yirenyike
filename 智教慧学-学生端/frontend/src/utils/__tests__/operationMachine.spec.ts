/**
 * 结构操作状态机 vitest 回归——与 backend/tests/test_operation_machine.py 共用
 * operationFixtures.json（前后端共享夹具），错误文案逐字锚定，防两端逻辑漂移。
 */
import { describe, expect, it } from 'vitest'
import {
  applyStep,
  coercePos,
  deriveValuesPool,
  normalizeAction,
  placeTree,
  replay,
  stepCheck,
  treeEdges,
  type OperationState,
} from '../operationMachine'
import fixtures from '../operationFixtures.json'

const STACK_EMPTY: OperationState = { type: 'stack', slots: [null, null], top: -1 }
const QUEUE_EMPTY: OperationState = { type: 'queue', slots: [null, null], front: 0, rear: 0 }
const LIST_ABC: OperationState = { type: 'linked_list', slots: ['A', 'B', 'C'] }
const TREE_INORDER: OperationState = {
  type: 'tree_traversal', traversal: 'inorder',
  tree: { value: 'B', left: { value: 'A', left: null, right: null }, right: { value: 'C', left: null, right: null } },
}

describe('applyStep 单步转移', () => {
  it('栈 push/pop 推进槽位与 top', () => {
    const a = applyStep(STACK_EMPTY, { op: 'push', value: 'A' })
    expect(a.error).toBeNull()
    expect(a.state).toEqual({ type: 'stack', slots: ['A', null], top: 0 })
    const b = applyStep(a.state!, { op: 'pop' })
    expect(b.error).toBeNull()
    expect(b.state).toEqual({ type: 'stack', slots: [null, null], top: -1 })
  })

  it('栈错误：空栈 pop / 栈满 push / 未支持操作', () => {
    expect(applyStep(STACK_EMPTY, { op: 'pop' }).error).toBe('对空栈执行 pop')
    expect(applyStep({ type: 'stack', slots: ['A', 'B'], top: 1 }, { op: 'push', value: 'C' }).error)
      .toBe('栈满，无法再 push')
    expect(applyStep(STACK_EMPTY, { op: 'delete' }).error).toBe('栈不支持操作「delete」')
  })

  it('队列 enqueue/dequeue 推进槽位与 front/rear', () => {
    const a = applyStep(QUEUE_EMPTY, { op: 'enqueue', value: 'A' })
    expect(a.error).toBeNull()
    expect(a.state).toEqual({ type: 'queue', slots: ['A', null], front: 0, rear: 1 })
    const b = applyStep(a.state!, { op: 'dequeue' })
    expect(b.error).toBeNull()
    expect(b.state).toEqual({ type: 'queue', slots: [null, null], front: 1, rear: 1 })
  })

  it('队列错误：空队 dequeue / 队满 enqueue / 未支持操作', () => {
    expect(applyStep(QUEUE_EMPTY, { op: 'dequeue' }).error).toBe('对空队执行 dequeue')
    expect(applyStep({ type: 'queue', slots: ['A', 'B'], front: 0, rear: 2 }, { op: 'enqueue', value: 'C' }).error)
      .toBe('队满，无法再 enqueue')
    expect(applyStep(QUEUE_EMPTY, { op: 'delete' }).error).toBe('队列不支持操作「delete」')
  })

  it('链表 insert_at / delete_at / delete_value 推进序列', () => {
    const a = applyStep(LIST_ABC, { op: 'insert_at', pos: 2, value: 'X' })
    expect(a.error).toBeNull()
    expect(a.state!.slots).toEqual(['A', 'X', 'B', 'C']) // 插入后位号后移
    const b = applyStep(a.state!, { op: 'delete_at', pos: 4 })
    expect(b.state!.slots).toEqual(['A', 'X', 'B'])
    const c = applyStep(b.state!, { op: 'delete_value', value: 'X' })
    expect(c.state!.slots).toEqual(['A', 'B'])
  })

  it('链表错误：越界 / 值不存在 / 未支持操作', () => {
    expect(applyStep(LIST_ABC, { op: 'insert_at', pos: 9, value: 'X' }).error)
      .toBe('插入位置非法（当前长度 3，有效 1~4）')
    expect(applyStep(LIST_ABC, { op: 'delete_at', pos: 0 }).error)
      .toBe('删除位置非法（当前长度 3，有效 1~3）')
    expect(applyStep(LIST_ABC, { op: 'delete_value', value: 'Z' }).error)
      .toBe('链表中不存在值为「Z」的节点')
    expect(applyStep(LIST_ABC, { op: 'push', value: 'A' }).error).toBe('链表不支持操作「push」')
  })

  it('树遍历 pick 无状态转移', () => {
    const r = applyStep(TREE_INORDER, { op: 'pick', value: 'A' })
    expect(r.error).toBeNull()
    expect(r.state).toEqual(TREE_INORDER)
    expect(applyStep(TREE_INORDER, { op: 'push', value: 'A' }).error).toBe('遍历不支持操作「push」')
  })

  it('coercePos 归一：整数收下 / 数字字符串转 int / bool 与小数非法', () => {
    expect(coercePos(2)).toBe(2)
    expect(coercePos('3')).toBe(3)
    expect(coercePos(true)).toBeNull()
    expect(coercePos(1.5)).toBeNull()
  })

  it('纯函数：不改入参状态', () => {
    const snapshot = JSON.parse(JSON.stringify(LIST_ABC))
    applyStep(LIST_ABC, { op: 'delete_at', pos: 1 })
    expect(LIST_ABC).toEqual(snapshot)
  })

  it('normalizeAction 归一', () => {
    expect(normalizeAction({ op: ' push ', value: 3 })).toEqual({ op: 'push', value: '3', pos: null })
    expect(normalizeAction({ op: '  ' })).toBeNull()
    expect(normalizeAction('push')).toBeNull()
  })

  it('树布局：中序位为横坐标、深度为纵坐标；边集合父→子', () => {
    const place = placeTree(TREE_INORDER.tree!)
    expect(place.map((p) => `${p.value}@${p.col},${p.depth}`)).toEqual(['A@0,1', 'B@1,0', 'C@2,1'])
    const edges = treeEdges(TREE_INORDER.tree!)
    expect(edges.length).toBe(2)
    expect(edges.every((e) => e.from.depth === e.to.depth - 1)).toBe(true)
  })
})

describe('共享夹具回归（与 backend pytest 同源）', () => {
  const data = fixtures as {
    cases: {
      name: string
      initial_state: OperationState
      expected_ops: { op: string; value?: string; pos?: number }[]
      runs: {
        actions: { op: string; value?: string; pos?: number }[]
        is_correct: boolean
        first_wrong_idx: number | null
        attempts: number[]
        errors: (string | null)[]
        overflow_actions?: string[]
        final_slots?: (string | null)[]
        final_top?: number
        final_front?: number
        final_rear?: number
      }[]
    }[]
  }

  it('夹具至少覆盖 16 组用例', () => {
    expect(data.cases.length).toBeGreaterThanOrEqual(16)
  })

  it.each(data.cases.map((c) => [c.name, c] as const))('%s', (_name, CASE) => {
    for (const run of CASE.runs) {
      const result = replay(CASE.initial_state, CASE.expected_ops, run.actions)
      expect(result.is_correct).toBe(run.is_correct)
      expect(result.first_wrong_idx).toBe(run.first_wrong_idx)
      expect(result.steps.map((s) => s.attempts)).toEqual(run.attempts)
      expect(result.steps.map((s) => s.error)).toEqual(run.errors)
      expect(result.overflow_actions).toEqual(run.overflow_actions ?? [])
      if (run.final_slots) {
        expect(result.final_state.slots).toEqual(run.final_slots)
        if (run.final_top !== undefined) expect(result.final_state.top).toBe(run.final_top)
        if (run.final_front !== undefined) expect(result.final_state.front).toBe(run.final_front)
        if (run.final_rear !== undefined) expect(result.final_state.rear).toBe(run.final_rear)
      } else {
        // 树遍历无状态转移：终态深等于初始态
        expect(result.final_state).toEqual(CASE.initial_state)
      }
      if (result.is_correct) expect(result.steps.every((s) => s.ok)).toBe(true)
    }
  })
})

describe('练习式语义与辅助函数', () => {
  it('一次通过为 perfect，错步重试不算', () => {
    const clean = replay(STACK_EMPTY, [{ op: 'push', value: 'A' }], [{ op: 'push', value: 'A' }])
    expect(clean.is_correct).toBe(true)
    expect(clean.first_wrong_idx).toBeNull()
    const retried = replay(STACK_EMPTY, [{ op: 'push', value: 'A' }], [{ op: 'pop' }, { op: 'push', value: 'A' }])
    expect(retried.is_correct).toBe(true)
    expect(retried.first_wrong_idx).toBe(0)
  })

  it('stepCheck：匹配与错因文案（与复算同款）', () => {
    const ok = stepCheck(STACK_EMPTY, { op: 'push', value: 'A' }, { op: 'push', value: 'A' })
    expect(ok.matches).toBe(true)
    const bad = stepCheck(STACK_EMPTY, { op: 'push', value: 'A' }, { op: 'pop' })
    expect(bad.matches).toBe(false)
    expect(bad.error).toBe('第 1 步应执行 push「A」，但此刻对空栈执行 pop')
  })

  it('deriveValuesPool 从期望序列推导入值池', () => {
    expect(deriveValuesPool([{ op: 'push', value: 'A' }, { op: 'pop' }, { op: 'push', value: 'A' }]))
      .toEqual(['A'])
  })
})
