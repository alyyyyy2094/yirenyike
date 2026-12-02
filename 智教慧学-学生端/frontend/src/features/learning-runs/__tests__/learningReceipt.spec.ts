import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  effectLabel, effectStateLabel, forgetPendingReceipt, newReceiptRequestId, pendingReceiptId,
  receiptNeedsAttention, receiptReason, receiptTitle, rememberPendingReceipt, reuseOrCreateReceiptId,
} from '../learningReceipt'
import type { LearningWriteReceipt } from '@/api/learningReliability'

vi.mock('@/utils/accountSession', () => ({
  accountStorageKey: (prefix: string) => `test:${prefix}`,
}))

const store = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => store.get(key) ?? null,
  setItem: (key: string, value: string) => { store.set(key, value) },
  removeItem: (key: string) => { store.delete(key) },
  clear: () => store.clear(),
})

const receipt = (patch: Partial<LearningWriteReceipt> = {}): LearningWriteReceipt => ({
  request_id: 'req-12345678',
  kind: 'practice',
  status: 'pending',
  effects: { answer_saved: 'success', mastery: 'pending', review: 'pending' },
  ...patch,
})

describe('学习回执前端辅助', () => {
  beforeEach(() => store.clear())

  it('只有非 synced 回执需要恢复提示', () => {
    expect(receiptNeedsAttention(receipt())).toBe(true)
    expect(receiptNeedsAttention(receipt({ status: 'blocked' }))).toBe(true)
    expect(receiptNeedsAttention(receipt({ status: 'synced' }))).toBe(false)
    expect(receiptNeedsAttention(null)).toBe(false)
  })

  it('区分待同步与题源变化文案', () => {
    expect(receiptTitle(receipt())).toContain('待同步')
    expect(receiptTitle(receipt({ status: 'blocked', reason: 'source_changed' }))).toContain('题源')
    expect(receiptReason(receipt({ status: 'blocked', reason: 'source_changed' }))).toContain('不会写到其他题目')
    expect(receiptReason(receipt())).toContain('不会重新判分')
  })

  it('效果名称与状态使用稳定中文口径', () => {
    expect(effectLabel('mastery')).toBe('掌握度')
    expect(effectStateLabel('success')).toBe('已同步')
    expect(effectStateLabel('pending')).toBe('待同步')
    expect(effectStateLabel('blocked')).toBe('题源变化')
    expect(effectStateLabel('not_applicable')).toBe('不适用')
  })

  it('同一范围重试复用请求号，新范围生成新号', () => {
    const first = reuseOrCreateReceiptId('practice', 101)
    rememberPendingReceipt('practice', 101, first)
    expect(pendingReceiptId('practice', 101)).toBe(first)
    expect(reuseOrCreateReceiptId('practice', 101)).toBe(first)
    expect(reuseOrCreateReceiptId('practice', 102)).not.toBe(first)
  })

  it('恢复成功后清除本机请求号，不跨范围串用', () => {
    rememberPendingReceipt('review_grade', '9:good', 'req-review-1')
    expect(pendingReceiptId('review_grade', '9:good')).toBe('req-review-1')
    expect(pendingReceiptId('review_grade', '9:hard')).toBeNull()
    forgetPendingReceipt('review_grade', '9:good')
    expect(pendingReceiptId('review_grade', '9:good')).toBeNull()
  })

  it('请求号长度满足后端最小长度约束', () => {
    const id = newReceiptRequestId()
    expect(id.length).toBeGreaterThanOrEqual(8)
    expect(newReceiptRequestId()).not.toBe(id)
  })
})
