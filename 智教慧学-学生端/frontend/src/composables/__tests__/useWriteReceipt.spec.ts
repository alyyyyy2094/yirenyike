import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { LearningWriteReceipt } from '@/api/learningReliability'
import { useWriteReceipt } from '../useWriteReceipt'

const mocks = vi.hoisted(() => ({
  readReceipt: vi.fn(),
  recoverReceipt: vi.fn(),
  forgetReceipt: vi.fn(),
}))

vi.mock('@/api/learningReliability', () => ({
  readLearningReceipt: mocks.readReceipt,
  recoverLearningReceipt: mocks.recoverReceipt,
}))
vi.mock('@/features/learning-runs/learningReceipt', () => ({
  receiptNeedsAttention: (receipt?: LearningWriteReceipt | null) => Boolean(receipt && receipt.status !== 'synced'),
  forgetPendingReceipt: mocks.forgetReceipt,
}))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
}))

function receipt(overrides: Partial<LearningWriteReceipt> = {}): LearningWriteReceipt {
  return {
    request_id: 'req-1',
    kind: 'review_grade',
    status: 'pending',
    effects: { review: 'pending' },
    ...overrides,
  }
}

describe('useWriteReceipt', () => {
  beforeEach(() => {
    mocks.readReceipt.mockReset()
    mocks.recoverReceipt.mockReset()
    mocks.forgetReceipt.mockReset()
  })

  it('tracks pending receipts and clears local ids after sync', () => {
    const state = useWriteReceipt<{ ok: boolean }>({ kind: 'review_grade', successMessage: '' })
    state.track(receipt(), '9:good')
    expect(state.receipt.value?.status).toBe('pending')
    expect(state.scope.value).toBe('9:good')

    state.track(receipt({ status: 'synced' }), '9:good')
    expect(state.receipt.value).toBeNull()
    expect(mocks.forgetReceipt).toHaveBeenCalledWith('review_grade', '9:good')
  })

  it('restores a saved result and applies it to the page', async () => {
    const state = useWriteReceipt<{ value: number }>({ kind: 'review_grade' })
    const apply = vi.fn()
    mocks.readReceipt.mockResolvedValue({ receipt: receipt(), result: { value: 7 } })

    await expect(state.restore('req-1', apply, 9)).resolves.toBe(true)
    expect(apply).toHaveBeenCalledWith({ value: 7 })
    expect(state.receipt.value?.status).toBe('pending')
  })

  it('keeps a pending receipt and applies a synced one on recover', async () => {
    const state = useWriteReceipt<{ value: number }>({ kind: 'review_grade', successMessage: '' })
    state.track(receipt(), 9)
    mocks.recoverReceipt.mockResolvedValueOnce({ receipt: receipt(), result: { value: 1 } })
    const apply = vi.fn()
    await expect(state.recover(apply)).resolves.toBe(false)
    expect(state.receipt.value?.status).toBe('pending')
    expect(apply).not.toHaveBeenCalled()

    mocks.recoverReceipt.mockResolvedValueOnce({ receipt: receipt({ status: 'synced' }), result: { value: 2 } })
    await expect(state.recover(apply)).resolves.toBe(true)
    expect(state.receipt.value).toBeNull()
    expect(apply).toHaveBeenCalledWith({ value: 2 })
    expect(mocks.forgetReceipt).toHaveBeenCalledWith('review_grade', 9)
  })

  it('returns synced/pending status for per-row recovery', async () => {
    const state = useWriteReceipt<unknown>({ kind: 'practice', errorMessage: '' })
    mocks.recoverReceipt.mockResolvedValueOnce({ receipt: receipt({ status: 'synced' }), result: null })
    await expect(state.recoverById('req-1', () => undefined)).resolves.toBe(true)

    mocks.recoverReceipt.mockResolvedValueOnce({ receipt: receipt(), result: null })
    await expect(state.recoverById('req-2', () => undefined)).resolves.toBe(false)
    expect(state.lastPending.value).toBe(true)
  })
})
